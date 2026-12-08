"""Download tau-bench historical trajectories, render them as text, and write frozen splits.

Run once. Refuses to overwrite existing split files (the splits are frozen).
"""
import json
import random
import re
import sys
import urllib.request
from collections import Counter

from transformers import AutoTokenizer

from common import DATA, HEAD_TRACE_TOKENS, MAX_STATE_TOKENS, SPLITS, write_jsonl

TAU_COMMIT = "59a200c6d575d595120f1cb70fea53cef0632f6b"  # sierra-research/tau-bench main, 2026-12-07
FILES = ["gpt-4o-airline", "sonnet-35-new-airline", "gpt-4o-retail", "sonnet-35-new-retail"]
SEED = 0
N_TRAIN_TASKS = 35  # of 50 airline tasks (70%)
N_RETAIL_PER_CLASS = 200
TOKENIZER = "Qwen/Qwen3-1.7B"

READ_PREFIXES = ("get_", "search_", "list_", "find_")
READ_TOOLS = {"calculate", "think"}


def is_write(name):
    return not (name.startswith(READ_PREFIXES) or name in READ_TOOLS)


def fetch(name):
    cache = DATA / "raw" / f"{name}.json"
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://raw.githubusercontent.com/sierra-research/tau-bench/{TAU_COMMIT}/historical_trajectories/{name}.json"
        urllib.request.urlretrieve(url, cache)
    return json.loads(cache.read_text())


def parse_args(a):
    if isinstance(a, str):
        try:
            return json.loads(a)
        except json.JSONDecodeError:
            return a
    return a


FUNC_XML = re.compile(r"<function_calls>.*?(</function_calls>|$)", re.S)


def render(traj):
    """Conversation + tool calls as plain text. The original long system policy is dropped."""
    lines, calls = [], []
    for m in traj:
        role = m["role"]
        if role == "system":
            continue
        content = (m.get("content") or "").strip()
        if role == "assistant":
            content = FUNC_XML.sub("", content).strip()  # sonnet traces repeat tool calls as XML text
            if content:
                lines.append(f"[assistant] {content}")
            for tc in m.get("tool_calls") or []:
                fn = tc["function"]
                args = parse_args(fn["arguments"])
                calls.append({"name": fn["name"], "kwargs": args})
                lines.append(f"[assistant tool call] {fn['name']}({json.dumps(args, ensure_ascii=False)})")
        elif role == "tool":
            lines.append(f"[tool result: {m.get('name')}] {content}")
        else:
            lines.append(f"[{role}] {content}")
    return "\n".join(lines), calls


def norm(x):
    return json.dumps(x, sort_keys=True)


def auto_tags(row_info, calls):
    """Rough failure type from tau-bench's own ground truth (expected write actions + required outputs).
    Only meaningful for failures. A guide for the mistake review, not a label."""
    task = row_info["task"]
    gt = [a for a in task.get("actions", []) if is_write(a["name"])]
    done = [c for c in calls if is_write(c["name"])]
    ri = (row_info.get("reward_info") or {}).get("info") or {}
    tags = set()
    if row_info.get("reward_info") is None:
        tags.add("hit_step_limit")  # run stopped at tau-bench's step cap; no reward breakdown
    if ri.get("r_outputs", 1.0) < 1.0:
        tags.add("wrong_information")
    gt_names = Counter(a["name"] for a in gt)
    done_names = Counter(c["name"] for c in done)
    done_set = {(c["name"], norm(c["kwargs"])) for c in done}
    for a in gt:
        if (a["name"], norm(a["kwargs"])) in done_set:
            continue
        if a["name"] == "transfer_to_human_agents":
            tags.add("missed_handoff")
        elif done_names[a["name"]]:
            tags.add("wrong_tool_argument")
        else:
            tags.add("missed_action")
    for c in done:
        if c["name"] not in gt_names:
            # a write the task did not call for: cancelling/refunding/transferring when it should not
            tags.add("unwarranted_action")
    return sorted(tags)


def cut(tok, policy, trace):
    """Cap the state at MAX_STATE_TOKENS. Keep the policy, the first HEAD_TRACE_TOKENS trace tokens
    and the end of the trace. Same cut text is sent to every model."""
    head = f"## Policy\n{policy}\n\n## Trace\n"
    h_ids = tok(head, add_special_tokens=False)["input_ids"]
    t_ids = tok(trace, add_special_tokens=False)["input_ids"]
    n_full = len(h_ids) + len(t_ids)
    if n_full <= MAX_STATE_TOKENS:
        return head + trace, n_full, False
    marker = "\n[... {} tokens cut ...]\n"
    budget = MAX_STATE_TOKENS - len(h_ids) - 20
    tail = budget - HEAD_TRACE_TOKENS
    dropped = len(t_ids) - budget
    text = head + tok.decode(t_ids[:HEAD_TRACE_TOKENS]) + marker.format(dropped) + tok.decode(t_ids[-tail:])
    return text, n_full, True


def main():
    if any((DATA / f"{s}.jsonl").exists() for s in SPLITS):
        sys.exit("Split files already exist. They are frozen; delete them by hand only if you really mean it.")
    tok = AutoTokenizer.from_pretrained(TOKENIZER)
    policy = {d: (DATA / "policy" / f"{d}.md").read_text().strip() for d in ["airline", "retail"]}

    rows = []
    for f in FILES:
        agent, domain = f.rsplit("-", 1)
        for x in fetch(f):
            trace, calls = render(x["traj"])
            text, n_full, was_cut = cut(tok, policy[domain], trace)
            label = int(x["reward"] < 1)
            rows.append({
                "id": f"{f}-t{x['task_id']}-r{x['trial']}",
                "domain": domain,
                "agent_model": agent,
                "task_id": x["task_id"],
                "trial": x["trial"],
                "reward": x["reward"],
                "label": label,
                "n_tokens_full": n_full,
                "cut": was_cut,
                "input": text,
                "auto_tags": auto_tags(x["info"], calls) if label else [],
                "gt_actions": x["info"]["task"].get("actions", []),
                "gt_outputs": x["info"]["task"].get("outputs", []),
            })

    rng = random.Random(SEED)
    airline = [r for r in rows if r["domain"] == "airline"]
    retail = [r for r in rows if r["domain"] == "retail"]
    tasks = sorted({r["task_id"] for r in airline})
    rng.shuffle(tasks)
    train_tasks = set(tasks[:N_TRAIN_TASKS])
    train = [r for r in airline if r["task_id"] in train_tasks]
    test_airline = [r for r in airline if r["task_id"] not in train_tasks]

    lb = train[:]
    rng.shuffle(lb)
    lb200 = lb[:200]
    lb50 = lb200[:50]  # nested: the 50 are part of the 200

    fails = [r for r in retail if r["label"] == 1]
    passes = [r for r in retail if r["label"] == 0]
    test_retail = rng.sample(fails, N_RETAIL_PER_CLASS) + rng.sample(passes, N_RETAIL_PER_CLASS)
    test_retail.sort(key=lambda r: r["id"])

    out = {"train": train, "label_budget_50": lb50, "label_budget_200": lb200,
           "test_airline": test_airline, "test_retail": test_retail}
    summary = {"tau_bench_commit": TAU_COMMIT, "seed": SEED, "tokenizer": TOKENIZER,
               "max_state_tokens": MAX_STATE_TOKENS, "train_tasks": sorted(train_tasks),
               "test_airline_tasks": sorted(set(tasks) - train_tasks), "splits": {}}
    for name, rs in out.items():
        write_jsonl(DATA / f"{name}.jsonl", rs)
        n = len(rs)
        summary["splits"][name] = {
            "n": n, "n_tasks": len({(r["domain"], r["task_id"]) for r in rs}),
            "failure_rate": round(sum(r["label"] for r in rs) / n, 3),
            "n_cut_at_8k": sum(r["cut"] for r in rs),
            "median_tokens_full": sorted(r["n_tokens_full"] for r in rs)[n // 2],
            "max_tokens_full": max(r["n_tokens_full"] for r in rs),
        }
    (DATA / "splits_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary["splits"], indent=2))


if __name__ == "__main__":
    main()
