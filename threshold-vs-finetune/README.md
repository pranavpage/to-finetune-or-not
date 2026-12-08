# threshold-vs-finetune

Does fine-tuning teach a decision model anything a threshold can't? Part 1 (exploration, no training) is done on
two datasets. Part 2 (fine-tuning) has not been run and waits for a go/no-go decision.

- `EXPLORATION.md` covers **tau-bench**, the brief's dataset. The gate result is **stop**. The label (did the final database match) often can't be seen in the trace, so every judge is near chance.
- `EXPLORATION_RAGTRUTH.md` covers **RAGTruth**, which has human hallucination labels that can be checked from the input. The gate result is **go**. Hosted models reach AUROC 0.92, base Qwen3-1.7B is at chance, and tuning the threshold closes none of the gap.

Set `TVF_DATASET=ragtruth` to make any script in `src/` work on RAGTruth (`data_ragtruth/`, `results_ragtruth/`). The default is tau-bench.

## Rerun everything

```sh
./run_all.sh
```

This reuses the cached model responses in `results/raw/`, so it makes no new API calls and costs nothing.
Delete a cache file to re-score that model.

- **API models** need `OPENROUTER_API_KEY` in your shell or in `.env`. `.env` is gitignored.
- **Local models** use CUDA or Apple MPS if either is available. Otherwise they run on CPU, which is slow.
- **Expected cost before API calls:** `uv run python src/score_api.py <model> --estimate` prints the expected tokens and cost without calling the API.

## Layout

```
data/
  policy/{airline,retail}.md   short policy summaries used in place of the long system prompts
  {train,label_budget_50,label_budget_200,test_airline,test_retail}.jsonl   frozen splits (by task_id)
  splits_summary.json          sizes, failure rates, how many traces were cut at 8k tokens
  goals.jsonl                  the simulated user's private goal per trace (diagnostic only)
  raw/                         tau-bench files (gitignored; downloaded at a pinned commit)
data_ragtruth/                 RAGTruth splits (by source), same layout; raw/ is gitignored
results_ragtruth/              RAGTruth results, same layout, plus examples.md and auroc_within_generator.csv
src/
  common.py         question text, paths, input helpers
  prepare_data.py   tau-bench: render traces, cut at 8k tokens, write the splits (refuses to overwrite)
  prepare_ragtruth.py  RAGTruth: build inputs, drop implicit_true-only responses, write the splits
  show_examples.py  write the exact per-model inputs for chosen ids to results*/examples.md
  score_local.py    Qwen3-1.7B / Qwen3-4B (P(Yes)/(P(Yes)+P(No))), Tiny-Jev-1.7B (noul)
  score_api.py      Jev 1.14 and GPT-6 Luna Decisions through OpenRouter's Decisions endpoint
  metrics.py        P/R/F1, Platt + threshold tuning, Brier, AUROC/AP with task-level bootstrap CIs
  plots.py          density cards, ROC, reliability
  mistakes.py       most confidently wrong traces per model; review packets
results/
  raw/              cached responses, one JSON line per call (model version, date, tokens, cost, latency)
  metrics.csv       one row per model x test set x setting
  auroc_extra.csv   AUROC on larger pooled sets (secondary check)
  gap.json          paired AUROC differences vs base Qwen on each test set
  tuning.json       fitted Platt parameters and thresholds
  mistakes.csv, mistakes_shared.csv, manual_tags.csv, review/
  density_cards.png, roc.png, reliability.png
```

## Pinned versions

| Item | Pin |
|---|---|
| tau-bench data | `sierra-research/tau-bench@59a200c6` |
| RAGTruth data | `ParticleMedia/RAGTruth@c103204b` (MIT) |
| Tiny-Jev-1.7B | `lostargon/Tiny-Jev-1.7B@c41bcf3f` (remote code reviewed: torch/transformers only, no I/O) |
| Jev | OpenRouter `typesafe/jev-1.14` (served as `typesafe/jev-1.14-20261014`) |
| GPT-6 Luna Decisions | OpenRouter `openai/gpt-6-luna-decisions` (served as `...-20261006`) |
| Qwen | `Qwen/Qwen3-1.7B`, `Qwen/Qwen3-4B` (post-trained checkpoints, thinking off) |
