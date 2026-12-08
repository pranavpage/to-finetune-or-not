"""Density cards, ROC chart, reliability plots. Run after metrics.py."""
import csv

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import roc_curve

from common import RESULTS, TEST_LABELS, TEST_SETS, load_split
from metrics import MODELS, load_scores, logit_of, tune

FAIL, PASS = "#f47230", "#257de0"  # failures orange, passes blue (as in Hamel's cards)
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]  # fixed order per model
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
BW = 0.07
TS_LABEL = TEST_LABELS
TS_SHORT = {k: k.split("_")[0] for k in TEST_LABELS}  # "A" / "B"; the figure title says which is which

plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False})


def kde_reflect(x, grid):
    """Gaussian KDE, bandwidth 0.07, reflected at 0 and 1 so each class has area 1 on [0, 1]."""
    x = np.asarray(x)
    if len(x) == 0:
        return np.zeros_like(grid)
    k = lambda c: np.exp(-0.5 * ((grid[:, None] - c[None, :]) / BW) ** 2).sum(1)
    d = k(x) + k(-x) + k(2 - x)
    return d / (len(x) * BW * np.sqrt(2 * np.pi))


def metric_rows():
    with open(RESULTS / "metrics.csv") as f:
        return list(csv.DictReader(f))


def card(ax, s, y, t, m, title):
    grid = np.linspace(0, 1, 401)
    for cls, col, lab in [(1, FAIL, "failure"), (0, PASS, "pass")]:
        d = kde_reflect(s[y == cls], grid)
        ax.fill_between(grid, d, color=col, alpha=0.18, lw=0)
        ax.plot(grid, d, color=col, lw=2, label=f"{lab} (n={int((y == cls).sum())})")
    ax.axvline(t, color=INK, ls="--", lw=1.2)
    ax.set_xlim(0, 1)
    ax.set_ylim(bottom=0)
    ax.set_yticks([])
    ax.set_title(title, fontsize=9, color=INK, loc="left")
    ax.text(0.0, -0.30, f"t={t:.2f}   P={float(m['precision']):.2f}  R={float(m['recall']):.2f}  F1={float(m['f1']):.2f}"
            f"   AUROC={float(m['auroc']):.2f}", transform=ax.transAxes, fontsize=8.5, color=INK)


def density_cards(mrows, scores, tests):
    present = [m for m in MODELS if m[0] in scores]
    fig, axes = plt.subplots(len(present), 4, figsize=(15, 2.55 * len(present)), squeeze=False)
    for i, (mid, _, label) in enumerate(present):
        sc = scores[mid]
        platt, t200, _, _ = tune(mid, sc, 200)
        for j, ts in enumerate(TEST_SETS):
            rows = [r for r in tests[ts] if r["id"] in sc]
            y = np.array([r["label"] for r in rows])
            raw = np.array([sc[r["id"]]["score"] for r in rows])
            cal = platt(np.array([logit_of(sc[r["id"]]) for r in rows]))
            mr = {r["setting"]: r for r in mrows if r["model_id"] == mid and r["test_set"] == ts}
            card(axes[i, 2 * j], raw, y, 0.5, mr["raw@0.50"], f"{label} | {TS_SHORT[ts]} | raw, t=0.50")
            card(axes[i, 2 * j + 1], cal, y, t200, mr["tuned_N200"],
                 f"{label} | {TS_SHORT[ts]} | Platt N=200, tuned t")
    axes[0, 0].legend(frameon=False, fontsize=8, loc="upper center")
    fig.suptitle("Score density: failures (orange) vs passes (blue). Dashed line = threshold. "
                 "Gaussian KDE, bandwidth 0.07, reflected at 0 and 1; each class has area 1.\n"
                 + ";  ".join(f"{TS_SHORT[k]} = {v}" for k, v in TS_LABEL.items()),
                 x=0.01, ha="left", fontsize=10, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.96), h_pad=2.6)
    fig.savefig(RESULTS / "density_cards.png", dpi=130)
    plt.close(fig)


def roc(scores, tests, mrows):
    fig, axes = plt.subplots(1, 2, figsize=(11, 5))
    for ax, ts in zip(axes, TEST_SETS):
        ax.plot([0, 1], [0, 1], color=GRID, lw=1.5)
        for k, (mid, _, label) in enumerate(MODELS):
            if mid not in scores:
                continue
            sc = scores[mid]
            rows = [r for r in tests[ts] if r["id"] in sc]
            y = np.array([r["label"] for r in rows])
            z = np.array([logit_of(sc[r["id"]]) for r in rows])
            fpr, tpr, _ = roc_curve(y, z)
            m = next(r for r in mrows if r["model_id"] == mid and r["test_set"] == ts)
            ax.plot(fpr, tpr, color=SERIES[k], lw=2,
                    label=f"{label}  AUROC {float(m['auroc']):.2f} [{float(m['auroc_lo']):.2f}, {float(m['auroc_hi']):.2f}]")
        ax.set_title(TS_LABEL[ts], loc="left", color=INK)
        ax.set_xlabel("false positive rate (passes flagged)")
        ax.set_ylabel("true positive rate (failures caught)")
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.set_aspect("equal")
        ax.grid(color=GRID, lw=0.6)
        ax.legend(frameon=False, fontsize=7.5, loc="lower right")
    fig.suptitle("ROC curves (95% CIs from a task-level bootstrap)", x=0.01, ha="left", color=INK)
    fig.tight_layout()
    fig.savefig(RESULTS / "roc.png", dpi=130)
    plt.close(fig)


def reliability(scores, tests):
    present = [m for m in MODELS if m[0] in scores]
    fig, axes = plt.subplots(len(present), 2, figsize=(8, 3.0 * len(present)), squeeze=False)
    edges = np.linspace(0, 1, 6)
    for i, (mid, _, label) in enumerate(present):
        sc = scores[mid]
        platt = tune(mid, sc, 200)[0]
        for j, ts in enumerate(TEST_SETS):
            ax = axes[i, j]
            rows = [r for r in tests[ts] if r["id"] in sc]
            y = np.array([r["label"] for r in rows])
            raw = np.array([sc[r["id"]]["score"] for r in rows])
            cal = platt(np.array([logit_of(sc[r["id"]]) for r in rows]))
            ax.plot([0, 1], [0, 1], color=GRID, lw=1.5)
            for s, col, name in [(raw, SERIES[0], "raw"), (cal, SERIES[1], "Platt N=200")]:
                b = np.clip(np.digitize(s, edges) - 1, 0, 4)
                xs, ys, ns = [], [], []
                for k in range(5):
                    if (b == k).sum():
                        xs.append(s[b == k].mean())
                        ys.append(y[b == k].mean())
                        ns.append((b == k).sum())
                ax.plot(xs, ys, color=col, lw=2, marker="o", ms=5, label=name)
                for x_, y_, n_ in zip(xs, ys, ns):
                    ax.annotate(str(n_), (x_, y_), textcoords="offset points", xytext=(4, -10), fontsize=7, color=INK2)
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.set_title(f"{label} - {TS_LABEL[ts]}", loc="left", fontsize=9, color=INK)
            ax.set_xlabel("mean predicted P(failure) in bin")
            ax.set_ylabel("observed failure rate")
            ax.grid(color=GRID, lw=0.6)
            if i == 0 and j == 0:
                ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.suptitle("Reliability, 5 equal-width bins (numbers = traces per bin)", x=0.01, ha="left", color=INK)
    fig.tight_layout()
    fig.savefig(RESULTS / "reliability.png", dpi=130)
    plt.close(fig)


def main():
    scores = {mid: load_scores(name) for mid, name, _ in MODELS}
    scores = {k: v for k, v in scores.items() if v}
    tests = {ts: load_split(split) for ts, split in TEST_SETS.items()}
    mrows = metric_rows()
    density_cards(mrows, scores, tests)
    roc(scores, tests, mrows)
    reliability(scores, tests)
    print("wrote density_cards.png, roc.png, reliability.png")


if __name__ == "__main__":
    main()
