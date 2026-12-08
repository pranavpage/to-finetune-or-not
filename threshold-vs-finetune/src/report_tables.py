"""Print the markdown tables used in EXPLORATION.md, straight from the CSVs (no hand-copied numbers)."""
import csv
import json
from collections import Counter, defaultdict

from common import RESULTS, TEST_SETS, load_split

KA, KB = list(TEST_SETS)

NAMES = {"Q": "Qwen3-1.7B (base)", "Q4": "Qwen3-4B (base)", "T": "Tiny-Jev-1.7B", "J": "Jev 1.14",
         "O": "GPT-6 Luna Decisions", "Q+goal": "Qwen3-1.7B + user goal*", "J+goal": "Jev 1.14 + user goal*"}
ORDER = ["Q", "Q4", "T", "J", "O", "Q+goal", "J+goal"]


def rd(p):
    with open(p) as f:
        return list(csv.DictReader(f))


def f2(x, n=2):
    return "–" if x in ("", None) else f"{float(x):.{n}f}"


def auroc_table(m):
    print("| Model | Test A AUROC [95% CI] | Test A AP | Test B AUROC [95% CI] | Test B AP | Cost / 100 traces | Mean latency |")
    print("|---|---|---|---|---|---|---|")
    for mid in ORDER:
        r = {x["test_set"]: x for x in m if x["model_id"] == mid and x["setting"] == "raw@0.50"}
        if not r:
            continue
        a, b = r[KA], r[KB]
        na, nb = int(a["n"]), int(b["n"])
        cost = (float(a["cost_per_100_usd"]) * na + float(b["cost_per_100_usd"]) * nb) / (na + nb)
        dev = a["device"]
        cost_s = f"${cost:.3f}" if dev == "api" else "$0 (local)"
        lat = f"{float(a['mean_latency_s']):.2f} s" + ("" if dev == "api" else f" ({dev})")
        print(f"| {NAMES[mid]} | {f2(a['auroc'])} [{f2(a['auroc_lo'])}, {f2(a['auroc_hi'])}] | {f2(a['ap'])} | "
              f"{f2(b['auroc'])} [{f2(b['auroc_lo'])}, {f2(b['auroc_hi'])}] | {f2(b['ap'])} | {cost_s} | {lat} |")


def prf_table(m, mids):
    print("| Model | Setting | Test A: t | P | R | F1 | Brier | Test B: t | P | R | F1 | Brier |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for mid in mids:
        for s in ["raw@0.50", "tuned_N50", "tuned_N200"]:
            r = {x["test_set"]: x for x in m if x["model_id"] == mid and x["setting"] == s}
            if not r:
                continue
            a, b = r[KA], r[KB]
            lab = {"raw@0.50": "raw, t=0.50", "tuned_N50": "Platt + t, N=50", "tuned_N200": "Platt + t, N=200"}[s]
            print(f"| {NAMES[mid]} | {lab} | {f2(a['threshold'])} | {f2(a['precision'])} | {f2(a['recall'])} | "
                  f"{f2(a['f1'])} | {f2(a['brier'], 3)} | {f2(b['threshold'])} | {f2(b['precision'])} | {f2(b['recall'])} | "
                  f"{f2(b['f1'])} | {f2(b['brier'], 3)} |")


def extra_table(e):
    sets = {}
    for key, lab in [("L_label_budget_200", "Label budget"), ("A+L", "Label budget + Test A"), ("ALL", "Everything scored")]:
        r0 = next(x for x in e if x["set"] == key)
        sets[key] = f"{lab} ({r0['n']} items, {r0['n_tasks']} groups)"
    print("| Set | " + " | ".join(NAMES[m] for m in ORDER if any(r["model_id"] == m for r in e)) + " |")
    print("|---|" + "---|" * len([m for m in ORDER if any(r["model_id"] == m for r in e)]))
    for s, lab in sets.items():
        cells = []
        for mid in ORDER:
            r = [x for x in e if x["set"] == s and x["model_id"] == mid]
            if not any(x["model_id"] == mid for x in e):
                continue
            r = r[0]
            c = f"{f2(r['auroc'])} [{f2(r['auroc_lo'])}, {f2(r['auroc_hi'])}]"
            cells.append(c)
        print(f"| {lab} | " + " | ".join(cells) + " |")
    print()
    print("Paired AUROC gap vs base Qwen3-1.7B (same traces, task-level bootstrap):")
    print()
    print("| Set | " + " | ".join(NAMES[m] for m in ORDER if m != "Q" and any(r["model_id"] == m for r in e)) + " |")
    print("|---|" + "---|" * len([m for m in ORDER if m != "Q" and any(r["model_id"] == m for r in e)]))
    for s, lab in sets.items():
        cells = []
        for mid in ORDER:
            if mid == "Q" or not any(x["model_id"] == mid for x in e):
                continue
            r = [x for x in e if x["set"] == s and x["model_id"] == mid][0]
            cells.append(f"{float(r['gap_vs_Q']):+.2f} [{float(r['gap_lo']):+.2f}, {float(r['gap_hi']):+.2f}]")
        print(f"| {lab} | " + " | ".join(cells) + " |")


def gap_table():
    g = json.loads((RESULTS / "gap.json").read_text())
    print("| Test set | Comparison | AUROC gap | 95% CI |")
    print("|---|---|---|---|")
    for k, v in g.items():
        ts, pair = k.split(":")
        h = pair.split("-Q")[0]
        print(f"| {ts} | {NAMES[h]} minus Qwen3-1.7B | {v['diff']:+.3f} | [{v['lo']:+.3f}, {v['hi']:+.3f}] |")


def mistakes():
    mk = rd(RESULTS / "mistakes.csv")
    tags = {r["id"]: r for r in rd(RESULTS / "manual_tags.csv")}
    print("| Model | Direction | Ties at cut-off | Manual failure type (count) | Label looks wrong | Visible without goal (yes/partly/no) |")
    print("|---|---|---|---|---|---|")
    for mid in ORDER:
        for d in ("FN", "FP"):
            sel = [r for r in mk if r["model_id"] == mid and r["direction"] == d]
            if not sel:
                continue
            t = Counter(tags[r["id"]]["tag"] if r["id"] in tags else "untagged" for r in sel)
            lw = Counter(tags[r["id"]]["label_looks_wrong"] if r["id"] in tags else "?" for r in sel)
            vis = Counter(tags[r["id"]]["visible"] if r["id"] in tags else "?" for r in sel)
            tt = ", ".join(f"{k} {v}" for k, v in t.most_common())
            dd = {"FN": "failure scored as pass", "FP": "pass scored as failure"}[d]
            print(f"| {NAMES[mid]} | {dd} | {sel[-1]['ties_at_cutoff']} | {tt} | yes {lw['yes']}, unsure {lw['unsure']}, no {lw['no']} | "
                  f"{vis['yes']}/{vis['partly']}/{vis['no']} |")
    allids = {r["id"] for r in mk}
    lab = {r["id"]: r["label"] for s in TEST_SETS.values() for r in load_split(s)}
    print()
    for L, nm in [(1, "failures"), (0, "passes")]:
        sub = [tags[i] for i in allids if i in tags and lab[i] == L]
        print(f"All {len(sub)} unique {nm} in the lists: tags {dict(Counter(r['tag'] for r in sub))}; "
              f"label looks wrong {dict(Counter(r['label_looks_wrong'] for r in sub))}; visible {dict(Counter(r['visible'] for r in sub))}")
    sh = rd(RESULTS / "mistakes_shared.csv")
    print(f"\nShared mistakes (in the worst quarter of its class for every model): {len(sh)} traces; "
          f"by direction {dict(Counter(r['direction'] for r in sh))}; reviewed {sum(r['id'] in tags for r in sh)}")
    for r in sh:
        t = tags.get(r["id"], {})
        print(f"  {r['id']} {r['direction']} auto={r['auto_tags']} manual={t.get('tag', '-')} label_wrong={t.get('label_looks_wrong', '-')} | {t.get('note', '')}")


def train_types():
    tr = load_split("train")
    f = [r for r in tr if r["label"]]
    c = Counter(t for r in f for t in r["auto_tags"])
    tasks = defaultdict(set)
    for r in f:
        for t in r["auto_tags"]:
            tasks[t].add(r["task_id"])
    print("| Failure type (auto, from tau-bench ground truth) | Train traces | Distinct train tasks |")
    print("|---|---|---|")
    for t, n in c.most_common():
        print(f"| {t} | {n} | {len(tasks[t])} |")
    print(f"\nTrain: {len(tr)} traces, {len(f)} failures, {len({r['task_id'] for r in tr})} tasks.")


if __name__ == "__main__":
    m = rd(RESULTS / "metrics.csv")
    print("## AUROC\n"); auroc_table(m)
    print("\n## P/R/F1\n"); prf_table(m, ["Q", "Q4", "T", "J", "O"])
    print("\n## Gap on test sets\n"); gap_table()
    print("\n## Extra AUROC\n"); extra_table(rd(RESULTS / "auroc_extra.csv"))
    print("\n## Mistakes\n"); mistakes()
    print("\n## Train failure types\n"); train_types()
