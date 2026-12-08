#!/bin/sh
# Re-run everything for Part 1. Cached responses in results/raw/ are reused, so this makes no new
# API calls unless a cache file is missing. Splits in data/ are frozen and are not rebuilt if present.
set -e
cd "$(dirname "$0")"
uv sync -q
[ -f data/test_airline.jsonl ] || uv run python src/prepare_data.py
for m in qwen3-1.7b tiny-jev-1.7b qwen3-4b; do uv run python src/score_local.py "$m"; done
uv run python src/score_local.py qwen3-1.7b goal          # diagnostic
for m in jev-1.14 gpt-6-luna-decisions; do uv run python src/score_api.py "$m"; done
uv run python src/score_api.py jev-1.14 --variant goal    # diagnostic
uv run python src/metrics.py
uv run python src/plots.py
uv run python src/mistakes.py

# ---- RAGTruth (second dataset; see EXPLORATION_RAGTRUTH.md) ----
export TVF_DATASET=ragtruth
[ -f data_ragtruth/test_qa_summary.jsonl ] || uv run python src/prepare_ragtruth.py
for m in qwen3-1.7b tiny-jev-1.7b qwen3-4b; do uv run python src/score_local.py "$m"; done
for m in jev-1.14 gpt-6-luna-decisions; do uv run python src/score_api.py "$m"; done
uv run python src/metrics.py
uv run python src/plots.py
uv run python src/mistakes.py
uv run python src/show_examples.py rt14131 rt2249
