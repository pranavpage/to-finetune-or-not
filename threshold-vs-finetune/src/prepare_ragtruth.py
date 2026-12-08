"""Download RAGTruth, build one judge input per response, and write frozen splits.

  TVF_DATASET=ragtruth uv run python src/prepare_ragtruth.py

Label: failure = 1 if annotators marked at least one hallucination span. Responses whose only marked spans
are `implicit_true` (true, but not stated in the given information) are dropped: a judge that only sees the
given information cannot check them.

Splits follow RAGTruth's own train/test split, which is by source (no source is in both):
  train, label budgets: official train, QA + Summary
  test_qa_summary:      official test, QA + Summary   (Test A, in-domain)
  test_data2txt:        official test, Data2txt       (Test B, new task type; never used for training)
Refuses to overwrite existing split files.
"""
import json
import os
import random
import sys
import urllib.request
from collections import Counter

assert os.environ.get("TVF_DATASET") == "ragtruth", "run with TVF_DATASET=ragtruth"

from transformers import AutoTokenizer  # noqa: E402

from common import DATA, MAX_STATE_TOKENS, SPLITS, write_jsonl  # noqa: E402

COMMIT = "c103204b9ce28d6bbad859304bf30de72b8ed8fe"  # ParticleMedia/RAGTruth main, 2026-12-07
SEED = 0
IN_DOMAIN = {"QA", "Summary"}


def fetch(name):
    cache = DATA / "raw" / name
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(f"https://raw.githubusercontent.com/ParticleMedia/RAGTruth/{COMMIT}/dataset/{name}", cache)
    return [json.loads(l) for l in open(cache) if l.strip()]


def render(prompt, response):
    return f"## Task given to the model\n{prompt.strip()}\n\n## Model's response\n{response.strip()}"


def main():
    if any((DATA / f"{s}.jsonl").exists() for s in SPLITS):
        sys.exit("Split files already exist. They are frozen; delete them by hand only if you really mean it.")
    tok = AutoTokenizer.from_pretrained("Qwen/Qwen3-1.7B")
    src = {s["source_id"]: s for s in fetch("source_info.jsonl")}
    rows, dropped = [], Counter()
    for r in fetch("response.jsonl"):
        spans = r["labels"]
        real = [l for l in spans if not l.get("implicit_true")]
        if spans and not real:
            dropped["implicit_true_only"] += 1
            continue
        s = src[r["source_id"]]
        text = render(s["prompt"], r["response"])
        n = len(tok(text, add_special_tokens=False)["input_ids"])
        if n > MAX_STATE_TOKENS:
            dropped["over_8k_tokens"] += 1
            continue
        rows.append({
            "id": f"rt{r['id']}",
            "domain": s["task_type"],
            "task_id": r["source_id"],          # group for splits and the bootstrap
            "generator": r["model"],
            "official_split": r["split"],
            "quality": r["quality"],
            "label": int(bool(real)),
            "n_tokens_full": n,
            "cut": False,
            "input": text,
            "auto_tags": sorted({l["label_type"] for l in real}),
            "spans": [{"text": l["text"], "type": l["label_type"], "note": l.get("meta", "")} for l in real],
        })

    rng = random.Random(SEED)
    train = [r for r in rows if r["official_split"] == "train" and r["domain"] in IN_DOMAIN]
    test_a = [r for r in rows if r["official_split"] == "test" and r["domain"] in IN_DOMAIN]
    test_b = [r for r in rows if r["official_split"] == "test" and r["domain"] == "Data2txt"]
    lb = train[:]
    rng.shuffle(lb)
    out = {"train": train, "label_budget_50": lb[:200][:50], "label_budget_200": lb[:200],
           "test_qa_summary": test_a, "test_data2txt": test_b}
    summary = {"ragtruth_commit": COMMIT, "seed": SEED, "dropped": dict(dropped), "splits": {}}
    for name, rs in out.items():
        write_jsonl(DATA / f"{name}.jsonl", rs)
        n = len(rs)
        summary["splits"][name] = {
            "n": n, "n_sources": len({r["task_id"] for r in rs}),
            "failure_rate": round(sum(r["label"] for r in rs) / n, 3),
            "by_task": dict(Counter(r["domain"] for r in rs)),
            "median_tokens": sorted(r["n_tokens_full"] for r in rs)[n // 2],
            "max_tokens": max(r["n_tokens_full"] for r in rs),
        }
    (DATA / "splits_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
