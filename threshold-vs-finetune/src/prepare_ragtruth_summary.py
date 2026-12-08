"""Summaries-only RAGTruth splits, built from the frozen RAGTruth rows (data_ragtruth/).

  TVF_DATASET=ragtruth_summary uv run python src/prepare_ragtruth_summary.py

train / label budgets: official-train news summaries. Test A: official-test summaries. Test B: official-test QA
(a task never trained on). Same labels as data_ragtruth/ (implicit_true-only responses already dropped).
Also copies already-cached model responses for these ids from results_ragtruth/raw/ so they are not paid twice.
"""
import json
import os
import random
import sys

assert os.environ.get("TVF_DATASET") == "ragtruth_summary", "run with TVF_DATASET=ragtruth_summary"

from common import DATA, RAW, ROOT, SPLITS, read_jsonl, write_jsonl  # noqa: E402

SEED = 0
SRC = ROOT / "data_ragtruth"


def main():
    if any((DATA / f"{s}.jsonl").exists() for s in SPLITS):
        sys.exit("Split files already exist. They are frozen; delete them by hand only if you really mean it.")
    DATA.mkdir(exist_ok=True)
    train = [r for r in read_jsonl(SRC / "train.jsonl") if r["domain"] == "Summary"]
    test = read_jsonl(SRC / "test_qa_summary.jsonl")
    lb = train[:]
    random.Random(SEED).shuffle(lb)
    out = {"train": train, "label_budget_50": lb[:200][:50], "label_budget_200": lb[:200],
           "test_summary": [r for r in test if r["domain"] == "Summary"],
           "test_qa": [r for r in test if r["domain"] == "QA"]}
    summary = {"built_from": "data_ragtruth (RAGTruth@c103204b)", "seed": SEED, "splits": {}}
    for name, rs in out.items():
        write_jsonl(DATA / f"{name}.jsonl", rs)
        summary["splits"][name] = {"n": len(rs), "n_sources": len({r["task_id"] for r in rs}),
                                   "failure_rate": round(sum(r["label"] for r in rs) / len(rs), 3)}
    (DATA / "splits_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))

    # reuse cached responses (same question text, same inputs) for the ids we need
    need = {r["id"] for s in ["label_budget_200", "test_summary", "test_qa"] for r in out[s]}
    RAW.mkdir(parents=True, exist_ok=True)
    for f in sorted((ROOT / "results_ragtruth" / "raw").glob("*.jsonl")):
        keep = [l for l in open(f) if json.loads(l)["id"] in need]
        (RAW / f.name).write_text("".join(keep))
        print(f"{f.name}: reused {len(keep)} of {len(need)} needed")


if __name__ == "__main__":
    main()
