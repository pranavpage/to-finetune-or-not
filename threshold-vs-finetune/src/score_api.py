"""Score traces with hosted decision models through OpenRouter's Decisions endpoint (alpha).

  uv run python src/score_api.py jev-1.14 --estimate     # print expected tokens and cost, no calls
  uv run python src/score_api.py jev-1.14
  uv run python src/score_api.py gpt-6-luna-decisions

Needs OPENROUTER_API_KEY in the environment or in .env. Every response is cached in results/raw/<name>.jsonl;
re-running only calls for ids that are not cached yet (failed ids are retried).
"""
import argparse
import datetime
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from dotenv import load_dotenv

from common import CRITERIA, QUESTION, RAW, ROOT, inputs_for

URL = "https://openrouter.ai/api/alpha/decisions"
MODELS = {
    "jev-1.14": {"slug": "typesafe/jev-1.14", "usd_per_m_input": 0.042, "overhead_tokens": 300},
    "gpt-6-luna-decisions": {"slug": "openai/gpt-6-luna-decisions", "usd_per_m_input": 0.10, "overhead_tokens": 150},
}
SPEND_STOP_USD = 1.80  # hard stop for all Part 1 API spend, both datasets together (brief budget: $2)


def body(slug, state):
    return {"model": slug, "state": state,
            "questions": {"has_failure": {"type": "noul", "instructions": QUESTION, "criteria": CRITERIA}}}


def cached(path):
    ok = {}
    if path.exists():
        for line in open(path):
            r = json.loads(line)
            if r.get("score") is not None:
                ok[r["id"]] = r
    return ok


def spent_so_far():
    """Total API spend across every dataset and variant. Calls are counted once by generation id, because
    cached responses are copied between dataset folders (e.g. ragtruth -> ragtruth_summary)."""
    seen = {}
    for name in MODELS:
        for p in ROOT.glob(f"results*/raw/{name}*.jsonl"):
            for l in open(p):
                r = json.loads(l)
                key = r.get("generation_id") or (str(p), r["id"], r.get("date"))
                seen[key] = r.get("cost_usd") or 0
    return sum(seen.values())


def estimate(name, todo):
    cfg = MODELS[name]
    toks = sum(min(r["n_tokens_full"], 8000) + 80 + cfg["overhead_tokens"] for r in todo)
    usd = toks / 1e6 * cfg["usd_per_m_input"]
    print(f"{name}: {len(todo)} calls, ~{toks/1e6:.2f}M input tokens, expected cost ~${usd:.3f} "
          f"(spent so far on all API models: ${spent_so_far():.3f})", flush=True)
    return usd


def call(session, key, slug, row):
    last_err = None
    for attempt in range(3):  # first try + 2 retries
        t0 = time.perf_counter()
        try:
            resp = session.post(URL, json=body(slug, row["input"]), timeout=180,
                                headers={"Authorization": f"Bearer {key}", "X-Title": "threshold-vs-finetune"})
            lat = time.perf_counter() - t0
            if resp.status_code == 200:
                j = resp.json()
                ans = j["answers"]["has_failure"]
                u = j.get("usage", {})
                return {"score": float(ans["noul"]), "latency_s": lat, "model_version": j.get("model"),
                        "provider": j.get("provider"), "generation_id": j.get("id"),
                        "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
                        "cost_usd": u.get("cost"), "attempts": attempt + 1, "error": None, "raw": j}
            last_err = f"HTTP {resp.status_code}: {resp.text[:300]}"
            if resp.status_code in (400, 401, 402, 403, 413):
                break  # will not succeed on retry
        except requests.RequestException as e:
            last_err = repr(e)
        time.sleep(2 * (attempt + 1))
    return {"score": None, "error": last_err, "attempts": attempt + 1, "cost_usd": 0.0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name", choices=list(MODELS))
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--variant", default="main", choices=["main", "goal"])
    a = ap.parse_args()

    load_dotenv(ROOT / ".env")
    cfg = MODELS[a.name]
    path = RAW / (f"{a.name}.jsonl" if a.variant == "main" else f"{a.name}+{a.variant}.jsonl")
    done = cached(path)
    todo = [r for i, r in inputs_for(a.variant).items() if i not in done]
    est = estimate(a.name, todo)
    if a.estimate or not todo:
        return
    if spent_so_far() + est > SPEND_STOP_USD:
        raise SystemExit(f"Stopping: expected spend would pass ${SPEND_STOP_USD}. Ask before going on.")
    key = os.environ["OPENROUTER_API_KEY"]

    lock, spent, n_err = threading.Lock(), spent_so_far(), 0
    session = requests.Session()
    with open(path, "a") as f, ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(call, session, key, cfg["slug"], r): r for r in todo}
        for k, fut in enumerate(as_completed(futs)):
            r = futs[fut]
            res = fut.result()
            rec = {"id": r["id"], "model": a.name, "slug": cfg["slug"],
                   "date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), **res}
            with lock:
                f.write(json.dumps(rec) + "\n")
                f.flush()
                spent += res.get("cost_usd") or 0
                n_err += res["score"] is None
            if k % 50 == 0 or res["score"] is None:
                print(f"  {k+1}/{len(todo)} spent=${spent:.4f} errors={n_err} last={res.get('score')} {res.get('error') or ''}", flush=True)
            if spent > SPEND_STOP_USD:
                ex.shutdown(cancel_futures=True)
                raise SystemExit(f"Spend passed ${SPEND_STOP_USD}; stopped.")
    print(f"done. total API spend so far: ${spent_so_far():.4f}; missing after retries: {n_err}")


if __name__ == "__main__":
    main()
