"""Metrics for every model x test set x setting. Writes results/metrics.csv and results/gap.json.

Bootstrap CIs resample whole tasks (not single traces): the same task appears many times
(trials x agent models), so traces inside a task are not independent.
"""
import csv
import json
from collections import defaultdict

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score

from common import RAW, RESULTS, TEST_SETS, load_inputs, load_split

MODELS = [  # (id, cache name, label)
    ("Q", "qwen3-1.7b", "Qwen3-1.7B (base)"),
    ("Q4", "qwen3-4b", "Qwen3-4B (base)"),
    ("T", "tiny-jev-1.7b", "Tiny-Jev-1.7B"),
    ("J", "jev-1.14", "Jev 1.14"),
    ("O", "gpt-6-luna-decisions", "GPT-6 Luna Decisions"),
]
# Diagnostic only (not the main comparison): same models, with the simulated user's hidden goal added to the input.
DIAG = [
    ("Q+goal", "qwen3-1.7b+goal", "Qwen3-1.7B + user goal (diagnostic)"),
    ("J+goal", "jev-1.14+goal", "Jev 1.14 + user goal (diagnostic)"),
]
HOSTED = {"J", "O"}
N_BOOT = 2000
EPS = 1e-6


def load_scores(name):
    """id -> record (last successful one). Missing ids are reported, never silently dropped."""
    p = RAW / f"{name}.jsonl"
    if not p.exists():
        return None
    out = {}
    for line in open(p):
        r = json.loads(line)
        if r.get("score") is not None:
            out[r["id"]] = r
    return out


def logit_of(rec):
    if "logp_yes" in rec:  # Qwen: exact log-odds, avoids float saturation near 1
        return rec["logp_yes"] - rec["logp_no"]
    p = min(max(rec["score"], EPS), 1 - EPS)
    return float(np.log(p / (1 - p)))


def prf(y, pred):
    tp = int(((pred == 1) & (y == 1)).sum())
    fp = int(((pred == 1) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


class Platt:
    def fit(self, z, y):
        self.lr = LogisticRegression(C=1e6, max_iter=1000).fit(z.reshape(-1, 1), y)
        return self

    def __call__(self, z):
        return self.lr.predict_proba(z.reshape(-1, 1))[:, 1]


def pick_threshold(p, y, min_pr=0.8):
    """Max F1 subject to precision >= 0.8 and recall >= 0.8 where possible; otherwise plain max F1.
    Candidate thresholds are midpoints between sorted unique scores (predict 1 if score >= t)."""
    u = np.unique(p)
    cands = np.concatenate([[u[0] - 1e-9], (u[:-1] + u[1:]) / 2, [u[-1] + 1e-9]]) if len(u) > 1 else u
    best, best_ok = None, None
    for t in cands:
        pr, rc, f = prf(y, (p >= t).astype(int))
        if best is None or f > best[1]:
            best = (t, f)
        if pr >= min_pr and rc >= min_pr and (best_ok is None or f > best_ok[1]):
            best_ok = (t, f)
    return (best_ok[0], True) if best_ok else (best[0], False)


def tune(name, scores, n):
    """Fit Platt + threshold on the label budget of size n. Returns (platt, threshold_on_calibrated, feasible)."""
    rows = [r for r in load_split(f"label_budget_{n}") if r["id"] in scores]
    z = np.array([logit_of(scores[r["id"]]) for r in rows])
    y = np.array([r["label"] for r in rows])
    platt = Platt().fit(z, y)
    t, ok = pick_threshold(platt(z), y)
    return platt, t, ok, len(rows)


def task_groups(rows):
    g = defaultdict(list)
    for i, r in enumerate(rows):
        g[(r["domain"], r["task_id"])].append(i)
    return list(g.values())


def boot_idx(groups, rng):
    pick = rng.integers(0, len(groups), len(groups))
    return np.concatenate([groups[k] for k in pick])


def ci(vals):
    v = np.array([x for x in vals if x is not None and not np.isnan(x)])
    return float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))


def safe(fn, y, s):
    return fn(y, s) if 0 < y.sum() < len(y) else np.nan


def main():
    scores = {mid: load_scores(name) for mid, name, _ in MODELS + DIAG}
    scores = {k: v for k, v in scores.items() if v and len(v) >= len(load_inputs())}
    tests = {ts: load_split(split) for ts, split in TEST_SETS.items()}
    tuned = {(mid, n): tune(mid, scores[mid], n) for mid in scores for n in (50, 200)}

    out, gap = [], {}
    for ts, rows_all in tests.items():
        for mid, name, label in MODELS + DIAG:
            if mid not in scores:
                continue
            sc = scores[mid]
            rows = [r for r in rows_all if r["id"] in sc]
            missing = len(rows_all) - len(rows)
            y = np.array([r["label"] for r in rows])
            s = np.array([sc[r["id"]]["score"] for r in rows])
            z = np.array([logit_of(sc[r["id"]]) for r in rows])
            # rank by logit (identical order to score, but no ties from float saturation for Qwen)
            auroc, ap = roc_auc_score(y, z), average_precision_score(y, z)
            rng = np.random.default_rng(0)
            groups = task_groups(rows)
            bs = [boot_idx(groups, rng) for _ in range(N_BOOT)]
            au_ci = ci([safe(roc_auc_score, y[b], z[b]) for b in bs])
            ap_ci = ci([safe(average_precision_score, y[b], z[b]) for b in bs])
            costs = [sc[r["id"]].get("cost_usd") or 0.0 for r in rows]
            lats = [sc[r["id"]]["latency_s"] for r in rows if sc[r["id"]].get("latency_s") is not None]
            trunc = sum(1 for r in rows if sc[r["id"]].get("truncated_by_model"))
            base = {"model_id": mid, "model": label, "test_set": ts, "n": len(rows), "n_missing": missing,
                    "failure_rate": round(float(y.mean()), 3),
                    "auroc": auroc, "auroc_lo": au_ci[0], "auroc_hi": au_ci[1],
                    "ap": ap, "ap_lo": ap_ci[0], "ap_hi": ap_ci[1],
                    "cost_per_100_usd": 100 * float(np.mean(costs)), "mean_latency_s": float(np.mean(lats)) if lats else None,
                    "device": sc[rows[0]["id"]].get("device") or "api", "n_truncated_by_model": trunc}
            p, r_, f = prf(y, (s >= 0.5).astype(int))
            out.append({**base, "setting": "raw@0.50", "threshold": 0.5, "precision": p, "recall": r_, "f1": f,
                        "brier": float(np.mean((s - y) ** 2)), "tune_feasible": None, "n_label": 0})
            for n in (50, 200):
                platt, t, ok, nl = tuned[(mid, n)]
                c = platt(z)
                p, r_, f = prf(y, (c >= t).astype(int))
                out.append({**base, "setting": f"tuned_N{n}", "threshold": float(t), "precision": p, "recall": r_, "f1": f,
                            "brier": float(np.mean((c - y) ** 2)), "tune_feasible": ok, "n_label": nl})

        # paired gap: hosted model minus base Qwen, same traces, same task resamples
        if "Q" in scores:
            for h in [m for m in scores if m != "Q"]:
                ids = [r for r in rows_all if r["id"] in scores["Q"] and r["id"] in scores[h]]
                y = np.array([r["label"] for r in ids])
                zq = np.array([logit_of(scores["Q"][r["id"]]) for r in ids])
                zh = np.array([logit_of(scores[h][r["id"]]) for r in ids])
                rng = np.random.default_rng(1)
                groups = task_groups(ids)
                d = []
                for _ in range(N_BOOT):
                    b = boot_idx(groups, rng)
                    if 0 < y[b].sum() < len(b):
                        d.append(roc_auc_score(y[b], zh[b]) - roc_auc_score(y[b], zq[b]))
                gap[f"{ts}:{h}-Q"] = {"n": len(ids), "diff": roc_auc_score(y, zh) - roc_auc_score(y, zq),
                                      "lo": float(np.percentile(d, 2.5)), "hi": float(np.percentile(d, 97.5))}

    RESULTS.mkdir(exist_ok=True)
    with open(RESULTS / "metrics.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        for r in out:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
    (RESULTS / "gap.json").write_text(json.dumps(gap, indent=2))
    tun = {f"{m}:N{n}": {"threshold_on_calibrated": float(v[1]), "feasible_80_80": v[2], "n": v[3],
                         "platt_coef": float(v[0].lr.coef_[0][0]), "platt_intercept": float(v[0].lr.intercept_[0])}
           for (m, n), v in tuned.items()}
    (RESULTS / "tuning.json").write_text(json.dumps(tun, indent=2))
    for r in out:
        print(f"{r['test_set']:9s} {r['model_id']:3s} {r['setting']:9s} n={r['n']:3d} miss={r['n_missing']} "
              f"AUROC={r['auroc']:.3f} [{r['auroc_lo']:.3f},{r['auroc_hi']:.3f}] AP={r['ap']:.3f} "
              f"t={r['threshold']:.3f} P={r['precision']:.2f} R={r['recall']:.2f} F1={r['f1']:.2f} Brier={r['brier']:.3f}")
    print(json.dumps(gap, indent=1))




def extra_auroc():
    """Secondary check: raw-score AUROC on more traces. No model was trained on anything in Part 1, so the
    label-budget traces (35 train tasks) are unseen too. AUROC uses raw scores only, so the Platt/threshold fit
    on the label budget does not touch it. Writes results/auroc_extra.csv."""
    scores = {mid: load_scores(name) for mid, name, _ in MODELS + DIAG}
    scores = {k: v for k, v in scores.items() if v and len(v) >= len(load_inputs())}
    lb = load_split("label_budget_200")
    a, b = [load_split(v) for v in TEST_SETS.values()]
    sets = {"L_label_budget_200": lb, "A+L": lb + a, "ALL": lb + a + b}
    out = []
    for sname, rows in sets.items():
        y = np.array([r["label"] for r in rows])
        groups = task_groups(rows)
        rng = np.random.default_rng(2)
        bs = [boot_idx(groups, rng) for _ in range(N_BOOT)]
        zs = {m: np.array([logit_of(scores[m][r["id"]]) for r in rows]) for m in scores}
        for m, z in zs.items():
            lo, hi = ci([safe(roc_auc_score, y[b], z[b]) for b in bs])
            row = {"set": sname, "model_id": m, "n": len(rows), "n_tasks": len(groups), "auroc": roc_auc_score(y, z),
                   "auroc_lo": lo, "auroc_hi": hi}
            if m != "Q" and "Q" in zs:
                d = [roc_auc_score(y[b], z[b]) - roc_auc_score(y[b], zs["Q"][b]) for b in bs if 0 < y[b].sum() < len(b)]
                row.update({"gap_vs_Q": roc_auc_score(y, z) - roc_auc_score(y, zs["Q"]),
                            "gap_lo": float(np.percentile(d, 2.5)), "gap_hi": float(np.percentile(d, 97.5))})
            out.append(row)
    with open(RESULTS / "auroc_extra.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["set", "model_id", "n", "n_tasks", "auroc", "auroc_lo", "auroc_hi", "gap_vs_Q", "gap_lo", "gap_hi"])
        w.writeheader()
        for r in out:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
    for r in out:
        g = f"  gap vs Q {r['gap_vs_Q']:+.3f} [{r['gap_lo']:+.3f},{r['gap_hi']:+.3f}]" if "gap_vs_Q" in r else ""
        print(f"{r['set']:42s} {r['model_id']:7s} n={r['n']} tasks={r['n_tasks']} AUROC={r['auroc']:.3f} [{r['auroc_lo']:.3f},{r['auroc_hi']:.3f}]{g}")


if __name__ == "__main__":
    main()
    extra_auroc()
