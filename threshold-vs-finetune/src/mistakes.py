"""The 10 most confidently wrong traces per model and direction, over Test A + Test B.

FN = a failure scored as a pass (lowest scores among failures).
FP = a pass scored as a failure (highest scores among passes).
Writes results/mistakes.csv, results/mistakes_shared.csv and one review packet per trace in results/review/.
Manual tags (results/manual_tags.csv, written after reading the packets) are merged in if present.
"""
import csv
import json
import re
from collections import Counter, defaultdict

import numpy as np
from transformers import AutoTokenizer

from common import DATASET, RESULTS, TEST_SETS, load_goals, load_split
from metrics import MODELS, load_scores, logit_of, tune

K = 10
WRITE_CALL = re.compile(r"\[assistant tool call\] (?!get_|search_|list_|find_|calculate|think)(\w+)\(")


def main():
    scores = {mid: load_scores(name) for mid, name, _ in MODELS}
    scores = {k: v for k, v in scores.items() if v}
    rows = [r for split in TEST_SETS.values() for r in load_split(split)]
    by_id = {r["id"]: r for r in rows}
    ts_of = {r["id"]: ts for ts, split in TEST_SETS.items() for r in load_split(split)}
    goals = load_goals() if DATASET == "taubench" else {}
    tok = AutoTokenizer.from_pretrained("Qwen/Qwen3-1.7B")

    # wrong at the tuned (N=200) threshold, per model
    wrong = defaultdict(dict)
    for mid, sc in scores.items():
        platt, t, _, _ = tune(mid, sc, 200)
        for r in rows:
            c = platt(np.array([logit_of(sc[r["id"]])]))[0]
            wrong[r["id"]][mid] = int(c >= t) != r["label"]

    out = []
    for mid, sc in scores.items():
        for direction, label, sign in [("FN", 1, 1), ("FP", 0, -1)]:
            cand = [r for r in rows if r["label"] == label]
            cand.sort(key=lambda r: (sign * logit_of(sc[r["id"]]), r["id"]))
            kth = logit_of(sc[cand[K - 1]["id"]])
            ties = sum(1 for r in cand if logit_of(sc[r["id"]]) == kth)
            for rank, r in enumerate(cand[:K], 1):
                rec = sc[r["id"]]
                o = {"model_id": mid, "direction": direction, "rank": rank, "id": r["id"], "test_set": ts_of[r["id"]],
                     "score": round(rec["score"], 6), "logit": round(logit_of(rec), 3), "ties_at_cutoff": ties,
                     "auto_tags": ";".join(r["auto_tags"]),
                     "n_models_wrong_tuned": sum(wrong[r["id"]].values()), "n_models": len(scores)}
                if mid == "T" and DATASET == "taubench":
                    o["tinyjev_truncated"] = bool(rec.get("truncated_by_model"))
                    o["write_calls_in_dropped_part"] = ""
                    if rec.get("truncated_by_model"):
                        lo, hi = rec["state_dropped"]
                        text = r["input"]
                        hits = []
                        for m in WRITE_CALL.finditer(text):
                            pos = len(tok(text[: m.start()], add_special_tokens=False)["input_ids"])
                            hits.append(f"{m.group(1)}@{'dropped' if lo <= pos < hi else 'kept'}")
                        o["write_calls_in_dropped_part"] = " ".join(hits)
                out.append(o)

    manual = {}
    mt = RESULTS / "manual_tags.csv"
    if mt.exists():
        with open(mt) as f:
            manual = {r["id"]: r for r in csv.DictReader(f)}
    for o in out:
        m = manual.get(o["id"], {})
        o["manual_tag"] = m.get("tag", "")
        o["label_looks_wrong"] = m.get("label_looks_wrong", "")
        o["note"] = m.get("note", "")

    fields = sorted({k for o in out for k in o}, key=lambda k: list(out[0]).index(k) if k in out[0] else 99)
    with open(RESULTS / "mistakes.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out)

    # mistakes every model makes: the trace sits in the worst quarter of its class for every model
    # (failures: lowest-scored 25% of failures; passes: highest-scored 25% of passes), ranked per model.
    worst = defaultdict(dict)
    for mid, sc in scores.items():
        for label, sign in [(1, 1), (0, -1)]:
            cls = sorted([r for r in rows if r["label"] == label], key=lambda r: sign * logit_of(sc[r["id"]]))
            cut = int(len(cls) * 0.25)
            for k, r in enumerate(cls):
                worst[r["id"]][mid] = k < cut
    shared = [{"id": i, "test_set": ts_of[i], "label": by_id[i]["label"], "auto_tags": ";".join(by_id[i]["auto_tags"]),
               "direction": "FN" if by_id[i]["label"] else "FP", "in_top10_lists": sum(o["id"] == i for o in out)}
              for i, w_ in worst.items() if all(w_.values()) and len(w_) == len(scores)]
    expected = len(rows) * 0.25 ** len(scores)
    with open(RESULTS / "mistakes_shared.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "test_set", "label", "direction", "auto_tags", "in_top10_lists"])
        w.writeheader()
        w.writerows(shared)
    print(f"shared worst-quarter traces: {len(shared)} (if models were independent: ~{expected:.1f})")
    # also: overlap of the top-10 lists
    cnt = Counter(o["id"] for o in out)
    print("traces in >=3 models' top-10 lists:", sorted([i for i, c in cnt.items() if c >= 3]))

    # review packets for every trace in the top-10 lists
    rv = RESULTS / "review"
    rv.mkdir(exist_ok=True)
    for i in sorted({o["id"] for o in out}):
        r = by_id[i]
        flagged = sorted({f"{o['model_id']}:{o['direction']}" for o in out if o["id"] == i})
        if DATASET == "taubench":
            text = (f"# {i}\n\nlabel: {'FAILURE' if r['label'] else 'PASS'} (tau-bench reward {r['reward']})\n"
                    f"listed as confident mistake by: {', '.join(flagged)}\n"
                    f"auto tags from ground truth: {r['auto_tags']}\n\n"
                    f"## Simulated user's private goal\n{goals[i]}\n\n"
                    f"## Ground-truth actions (tau-bench)\n{json.dumps(r['gt_actions'], indent=1)}\n\n"
                    f"## Required outputs\n{r['gt_outputs']}\n\n"
                    f"## Input the judges saw\n{r['input']}\n")
        else:
            spans = "\n".join(f"- ({sp['type']}) \"{sp['text']}\" -- annotator: {sp['note'].strip()}" for sp in r["spans"]) or "(none)"
            text = (f"# {i}\n\nlabel: {'HALLUCINATED' if r['label'] else 'CLEAN'} (RAGTruth human annotation)\n"
                    f"task: {r['domain']}; generator: {r['generator']}; quality flag: {r['quality']}\n"
                    f"listed as confident mistake by: {', '.join(flagged)}\n\n"
                    f"## Annotated hallucination spans\n{spans}\n\n"
                    f"## Input the judges saw\n{r['input']}\n")
        (rv / f"{i}.md").write_text(text)

    print(f"{len(out)} rows, {len({o['id'] for o in out})} unique traces, {len(shared)} traces every model gets wrong")
    for mid in scores:
        for d in ("FN", "FP"):
            sel = [o for o in out if o["model_id"] == mid and o["direction"] == d]
            tags = defaultdict(int)
            for o in sel:
                for t in (o["manual_tag"] or o["auto_tags"] or "none").split(";"):
                    tags[t] += 1
            print(mid, d, "ties at cutoff:", sel[-1]["ties_at_cutoff"], dict(tags),
                  "| also wrong for all models:", sum(o["n_models_wrong_tuned"] == o["n_models"] for o in sel))


if __name__ == "__main__":
    main()
