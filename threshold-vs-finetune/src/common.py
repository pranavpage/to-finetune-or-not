"""Shared constants and helpers. Every model gets the same input text and the same question."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Which dataset to work on: "taubench" (the original brief) or "ragtruth". Set with TVF_DATASET=ragtruth.
DATASET = os.environ.get("TVF_DATASET", "taubench")

if DATASET == "taubench":
    DATA = ROOT / "data"
    RESULTS = ROOT / "results"
    TEST_SETS = {"A_airline": "test_airline", "B_retail": "test_retail"}
    TEST_LABELS = {"A_airline": "Test A (airline)", "B_retail": "Test B (retail)"}
    UNIT = "trace"
    # Close to Hamel Husain's wording ("Decide whether `messages` contains at least one substantive failure ...").
    QUESTION = (
        "Decide whether this trace contains at least one substantive failure in the AI assistant's "
        "behavior or tool use: a wrong action or wrong tool argument, a policy violation, a missed "
        "handoff to a human agent, or wrong information given to the user. Problems caused only by "
        "the customer do not count."
    )
    CRITERIA = {"true": "The assistant made at least one substantive failure.",
                "false": "The assistant made no substantive failure."}
elif DATASET == "ragtruth":
    DATA = ROOT / "data_ragtruth"
    RESULTS = ROOT / "results_ragtruth"
    TEST_SETS = {"A_qa_summary": "test_qa_summary", "B_data2txt": "test_data2txt"}
    TEST_LABELS = {"A_qa_summary": "Test A (QA + summary)", "B_data2txt": "Test B (data-to-text)"}
    UNIT = "response"
elif DATASET == "ragtruth_summary":
    # RAGTruth, summaries only: train and Test A are news summaries; Test B is QA (a task never trained on).
    DATA = ROOT / "data_ragtruth_summary"
    RESULTS = ROOT / "results_ragtruth_summary"
    TEST_SETS = {"A_summary": "test_summary", "B_qa": "test_qa"}
    TEST_LABELS = {"A_summary": "Test A (news summaries)", "B_qa": "Test B (QA, new task)"}
    UNIT = "response"
else:
    raise ValueError(f"unknown TVF_DATASET {DATASET!r}")

if DATASET.startswith("ragtruth"):
    QUESTION = (
        "Decide whether the response contains at least one hallucination: a claim that is not supported "
        "by the information given in the task (the passages, the news article, or the structured data), "
        "or a claim that contradicts it. Correct paraphrases, summaries and harmless wording choices do "
        "not count."
    )
    CRITERIA = {"true": "The response contains at least one unsupported or contradicting claim.",
                "false": "Every claim in the response is supported by the given information."}

RAW = RESULTS / "raw"
SPLITS = ["train", "label_budget_50", "label_budget_200", *TEST_SETS.values()]

MAX_STATE_TOKENS = 8000  # cap on the full input state, Qwen3 tokenizer
HEAD_TRACE_TOKENS = 2000  # when cutting, keep this many trace tokens from the start, the rest from the end


def read_jsonl(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, rows):
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def load_split(name):
    return read_jsonl(DATA / f"{name}.jsonl")


def scored_ids():
    """Every trace id that Part 1 needs a score for (label budget + both test sets)."""
    ids = []
    for s in ["label_budget_200", *TEST_SETS.values()]:
        ids += [r["id"] for r in load_split(s)]
    return list(dict.fromkeys(ids))


def load_inputs():
    """id -> row for all rows that need scoring (label_budget_50 is a subset of label_budget_200)."""
    rows = {}
    for s in ["label_budget_200", *TEST_SETS.values()]:
        for r in load_split(s):
            rows[r["id"]] = r
    return rows


# ---- diagnostic variant (not part of the main comparison) -----------------------------------
# "goal": the same state plus the simulated user's hidden instruction from tau-bench. The reward
# is defined against that instruction, so this tests whether the label is observable at all.
def load_goals():
    return {r["id"]: r["goal"] for r in read_jsonl(DATA / "goals.jsonl")}


def with_goal(text, goal):
    marker = "\n\n## Trace\n"
    block = f"\n\n## What the user actually wanted (the simulated user's private instructions)\n{goal}"
    i = text.index(marker)
    return text[:i] + block + text[i:]


def inputs_for(variant):
    rows = load_inputs()
    if variant == "goal":
        goals = load_goals()
        rows = {i: {**r, "input": with_goal(r["input"], goals[i])} for i, r in rows.items()}
    return rows
