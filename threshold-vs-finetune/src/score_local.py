"""Score traces with local models (Apple MPS / CUDA / CPU). Responses are cached in results/raw/<id>.jsonl.

  uv run python src/score_local.py qwen3-1.7b
  uv run python src/score_local.py tiny-jev-1.7b
  uv run python src/score_local.py qwen3-4b
"""
import datetime
import json
import os
import sys
import time

import torch
from transformers import AutoModel, AutoModelForCausalLM, AutoTokenizer

from common import QUESTION, RAW, inputs_for

MODELS = {
    "qwen3-1.7b": {"kind": "qwen", "repo": "Qwen/Qwen3-1.7B"},
    "qwen3-4b": {"kind": "qwen", "repo": "Qwen/Qwen3-4B"},
    # Remote code reviewed (modeling_tiny_jev.py: only torch/transformers, no I/O). Pinned commit.
    "tiny-jev-1.7b": {"kind": "tinyjev", "repo": "lostargon/Tiny-Jev-1.7B",
                      "revision": "c41bcf3f191407c779bd2ebce1b992dd1469437f"},
}
QWEN_SUFFIX = "\n\nAnswer Yes if it does, or No if it does not. Answer with one word: Yes or No."
TINYJEV_MAX = 4096


def device():
    if torch.cuda.is_available():
        return "cuda"
    return "mps" if torch.backends.mps.is_available() else "cpu"


def sync(dev):
    if dev == "mps":
        torch.mps.synchronize()
    elif dev == "cuda":
        torch.cuda.synchronize()


def qwen_prompt(tok, state):
    msgs = [{"role": "user", "content": f"{state}\n\n## Question\n{QUESTION}{QWEN_SUFFIX}"}]
    return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)


class Qwen:
    def __init__(self, repo, dev):
        self.tok = AutoTokenizer.from_pretrained(repo)
        self.model = AutoModelForCausalLM.from_pretrained(repo, dtype=torch.bfloat16).to(dev).eval()
        self.dev = dev
        self.yes = self.tok.encode("Yes", add_special_tokens=False)
        self.no = self.tok.encode("No", add_special_tokens=False)
        assert len(self.yes) == 1 and len(self.no) == 1
        self.revision = getattr(self.model.config, "_commit_hash", None)

    @torch.no_grad()
    def score(self, state):
        ids = self.tok(qwen_prompt(self.tok, state), return_tensors="pt", add_special_tokens=False)["input_ids"].to(self.dev)
        logits = self.model(input_ids=ids, logits_to_keep=1).logits[0, -1].float()
        lp = torch.log_softmax(logits, -1)
        ly, ln = lp[self.yes[0]].item(), lp[self.no[0]].item()
        p = torch.softmax(torch.tensor([ly, ln]), 0)[0].item()  # P(Yes) / (P(Yes) + P(No))
        return {"score": p, "logp_yes": ly, "logp_no": ln, "mass_yes_no": float(torch.exp(torch.tensor(ly)) + torch.exp(torch.tensor(ln))),
                "n_input_tokens": ids.shape[1]}


class TinyJev:
    def __init__(self, repo, revision, dev):
        self.tok = AutoTokenizer.from_pretrained(repo, revision=revision, trust_remote_code=True)
        self.model = AutoModel.from_pretrained(repo, revision=revision, trust_remote_code=True, dtype=torch.bfloat16).to(dev).eval()
        self.revision = revision

    def score(self, state):
        base = len(self.model.encode(self.tok, "", QUESTION, ["no", "yes"], max_len=TINYJEV_MAX)[0])
        budget = TINYJEV_MAX - base  # state tokens that fit next to the question and options
        n_state = len(self.tok(state, add_special_tokens=False)["input_ids"])
        p = self.model.noul(self.tok, state, QUESTION)
        out = {"score": p, "n_input_tokens": base + min(n_state, budget), "n_state_tokens": n_state,
               "truncated_by_model": n_state > budget}
        if n_state > budget:
            # same rule as modeling_tiny_jev.encode: 70% of the budget from the head, the rest from the tail
            head = int(budget * 0.7)
            out["state_dropped"] = [head, n_state - (budget - head)]  # token range of the state it never sees
        return out


def main(name, variant="main"):
    cfg = MODELS[name]
    dev = device()
    out_path = RAW / (f"{name}.jsonl" if variant == "main" else f"{name}+{variant}.jsonl")
    if os.environ.get("CACHE_SUFFIX"):
        out_path = out_path.with_name(out_path.stem + os.environ["CACHE_SUFFIX"] + ".jsonl")
    done = set()
    if out_path.exists():
        done = {json.loads(l)["id"] for l in open(out_path)}
    rows = inputs_for(variant)
    todo = [r for i, r in rows.items() if i not in done]
    if os.environ.get("REVERSE"):  # lets a second machine work from the other end; caches are merged by id
        todo = todo[::-1]
    print(f"{name}: {len(done)} cached, {len(todo)} to score on {dev}. Local model, API cost $0.", flush=True)
    if not todo:
        return
    m = Qwen(cfg["repo"], dev) if cfg["kind"] == "qwen" else TinyJev(cfg["repo"], cfg["revision"], dev)
    with open(out_path, "a") as f:
        for k, r in enumerate(todo):
            for attempt in range(3):
                try:
                    sync(dev)
                    t0 = time.perf_counter()
                    res = m.score(r["input"])
                    sync(dev)
                    res["latency_s"] = time.perf_counter() - t0
                    res["error"] = None
                    break
                except Exception as e:  # noqa: BLE001 — record, retry twice, then mark missing
                    res = {"score": None, "error": repr(e)}
                    if dev == "mps":
                        torch.mps.empty_cache()
            rec = {"id": r["id"], "model": name, "repo": cfg["repo"], "revision": m.revision, "device": dev,
                   "date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                   "cost_usd": 0.0, **res}
            f.write(json.dumps(rec) + "\n")
            f.flush()
            if k % 25 == 0:
                print(f"  {k}/{len(todo)} score={res.get('score')} lat={res.get('latency_s', 0):.2f}s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "main")
