#!/usr/bin/env python3
"""Figures for the sweep32 results. Reads perf_rtlsim.csv and combined.csv (run tabulate.py first).

Usage (needs matplotlib, e.g. inside vortex-dev): python3 docs/ooo_sweep32/figures.py
Writes figs/{speedup_vs_w,cost_vs_w,perf_vs_area}.{pdf,png}.
"""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
PRE = HERE.parent / "ooo_sweep"
FIGS = HERE / "figs"
WARPS = [1, 2, 4, 8, 16, 32]
WINS = [1, 2, 4, 8, 12]
XPOS = {w: i for i, w in enumerate(WINS)}
COLOR = dict(zip(WARPS, ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"]))
MARK = dict(zip(WARPS, ["o", "s", "^", "D", "v", "P"]))
CTRL = {2: "1i8", 4: "1i8", 8: "1i16", 12: "1i16"}

plt.rcParams.update({
    "font.size": 7, "axes.titlesize": 7.5, "axes.labelsize": 7, "xtick.labelsize": 6.5, "ytick.labelsize": 6.5,
    "legend.fontsize": 6.5, "lines.linewidth": 1.2, "lines.markersize": 3.5, "axes.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.linewidth": 0.4,
    "grid.color": "#dddddd", "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.dpi": 300,
})


def rd(p):
    with open(p) as f:
        return list(csv.DictReader(f))


perf = {(r["workload"], int(r["warps"]), r["spec"]): int(r["cycles"])
        for r in rd(HERE / "perf_rtlsim.csv") if r["passed"] == "True"}
comb = {(int(r["warps"]), int(r["window"])): r for r in rd(HERE / "combined.csv")}
pre = {(int(r["warps"]), int(r["window"])): r for r in rd(PRE / "combined.csv")}
pre_cost = {(int(r["warps"]), int(r["window"])): r for r in rd(PRE / "cost/cost_matrix.csv")}


def save(fig, name):
    FIGS.mkdir(exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(FIGS / f"{name}.{ext}", bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)


def warp_legend(fig, extra=(), ncol=None):
    h = [plt.Line2D([], [], color=COLOR[n], marker=MARK[n], label=f"{n} warp{'s' if n > 1 else ''}") for n in WARPS]
    h += list(extra)
    fig.legend(handles=h, loc="upper center", ncol=ncol or len(h), frameon=False, bbox_to_anchor=(0.5, 1.04),
               handlelength=1.8, columnspacing=1.0)


def wx(ax):
    ax.set_xticks(range(len(WINS)))
    ax.set_xticklabels([str(w) for w in WINS])
    ax.set_xlabel("window size W")


# (a) speedup vs W, same warps W=1 baseline; equal-buffering in-order control as hollow markers
def fig_speedup():
    panels = [("stream", "ooo_bench stream (m0)"), ("sync", "ooo_bench sync (m2)"),
              ("chase", "ooo_bench chase (m1)"), ("apps", "8 apps, geomean")]
    fig, axs = plt.subplots(1, 4, figsize=(7.0, 1.9), sharey=False)
    for ax, (wl, title) in zip(axs, panels):
        for n in WARPS:
            if wl == "apps":
                ys = [float(comb[n, w]["apps_vs_W1"]) for w in WINS]
            else:
                ys = [perf[wl, n, "1"] / perf[wl, n, str(w)] for w in WINS]
            ax.plot(range(len(WINS)), ys, color=COLOR[n], marker=MARK[n])
            if wl != "apps":
                cy = [perf[wl, n, "1"] / perf[wl, n, CTRL[w]] for w in WINS[1:]]
                ax.plot([XPOS[w] for w in WINS[1:]], cy, ls="none", marker=MARK[n], mfc="white",
                        mec=COLOR[n], mew=0.8, ms=4.5, zorder=1)
        ax.axhline(1.0, color="#888888", lw=0.6, zorder=0)
        ax.set_title(title)
        wx(ax)
    axs[0].set_ylabel("speedup vs same warps, W=1")
    ctrl = plt.Line2D([], [], ls="none", marker="o", mfc="white", mec="#555555", label="in-order ctrl (1i8/1i16)")
    warp_legend(fig, [ctrl])
    fig.tight_layout(w_pad=0.8)
    save(fig, "speedup_vs_w")


# (b) area and SS Fmax vs W, latest (solid) vs pre-opt (dashed)
def fig_cost():
    fig, (a1, a2, a3) = plt.subplots(1, 3, figsize=(7.0, 2.0))
    cw = [n for n in WARPS if (n, 1) in comb and comb[n, 1]["area_um2"]]
    for n in cw:
        a1.plot(range(len(WINS)), [float(comb[n, w]["area_um2"]) for w in WINS], color=COLOR[n], marker=MARK[n])
        if (n, 1) in pre_cost:
            a1.plot(range(len(WINS)), [float(pre_cost[n, w]["cell_area_um2"]) for w in WINS], color=COLOR[n],
                    ls="--", lw=0.8, marker=MARK[n], mfc="white", ms=3)
            sav = [100 * (1 - float(comb[n, w]["area_um2"]) / float(pre_cost[n, w]["cell_area_um2"])) for w in WINS[1:]]
            a2.plot([XPOS[w] for w in WINS[1:]], sav, color=COLOR[n], marker=MARK[n])
        a3.plot(range(len(WINS)), [int(comb[n, w]["fmax_ss_mhz"]) for w in WINS], color=COLOR[n], marker=MARK[n])
        if (n, 1) in pre_cost:
            a3.plot(range(len(WINS)), [int(pre_cost[n, w]["fmax_ss_mhz"]) for w in WINS], color=COLOR[n],
                    ls="--", lw=0.8, marker=MARK[n], mfc="white", ms=3)
    a1.set_yscale("log")
    a1.set_ylabel("block area (µm²)")
    a1.set_title("area (ASAP7, FIFO+scoreboard)")
    a2.set_ylabel("area saved vs pre-opt (%)")
    a2.set_title("area-reduced window saving")
    a2.set_ylim(0, 30)
    a3.axhline(800, color="#888888", lw=0.6, ls=":")
    a3.text(-0.15, 790, "800 MHz target", ha="left", va="top", fontsize=6, color="#555555")
    a3.set_ylabel("Fmax, SS corner (MHz)")
    a3.set_title("timing (pre-layout STA)")
    for ax in (a1, a2, a3):
        wx(ax)
    h = [plt.Line2D([], [], color=COLOR[n], marker=MARK[n], label=f"{n}w") for n in cw]
    h += [plt.Line2D([], [], color="#555555", label="latest"),
          plt.Line2D([], [], color="#555555", ls="--", lw=0.8, marker="o", mfc="white", ms=3, label="pre-opt")]
    fig.legend(handles=h, loc="upper center", ncol=len(h), frameon=False, bbox_to_anchor=(0.5, 1.04))
    fig.tight_layout(w_pad=0.8)
    save(fig, "cost_vs_w")


# (c) performance vs block area, Pareto frontier
def fig_pareto():
    panels = [("stream_thr", "stream throughput (×1 warp, W=1)"), ("apps7_speedup", "apps speedup (7-app geomean)")]
    fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.4))
    for ax, (key, ylab) in zip(axs, panels):
        pts = []
        for n in WARPS:
            xs = [(float(comb[n, w]["area_um2"]), float(comb[n, w][key]), w) for w in WINS if comb[n, w]["area_um2"]]
            if not xs:
                continue
            pts += xs
            ax.plot([p[0] for p in xs], [p[1] for p in xs], color=COLOR[n], lw=0.9, zorder=2)
            ax.scatter([xs[0][0]], [xs[0][1]], color=COLOR[n], marker=MARK[n], s=22, zorder=3)
            ax.scatter([p[0] for p in xs[1:]], [p[1] for p in xs[1:]], facecolor="white", edgecolor=COLOR[n],
                       marker=MARK[n], s=14, lw=0.8, zorder=3)
            if n in (1, 4, 8, 16):
                a, v, _ = xs[-1]
                ax.annotate("W=12", (a, v), textcoords="offset points", xytext=(0, 5), ha="center", fontsize=5.5, color="#555555")
            if n == 1:
                a, v, _ = xs[1]
                ax.annotate("W=2", (a, v), textcoords="offset points", xytext=(-4, 4), fontsize=5.5, color="#555555")
        pre_pts = [(float(pre[k]["area_um2"]), float(pre[k][key.replace("apps7", "apps")])) for k in pre if k[1] > 1]
        ax.scatter([p[0] for p in pre_pts], [p[1] for p in pre_pts], marker="x", s=10, lw=0.6, color="#aaaaaa",
                   zorder=1)
        front, best = [], -1
        for a, v, _ in sorted(pts):
            if v > best:
                front.append((a, v))
                best = v
        fx, fy = [front[0][0]], [front[0][1]]
        for a, v in front[1:]:
            fx += [a, a]
            fy += [fy[-1], v]
        ax.plot(fx, fy, color="#222222", lw=0.6, ls=":", zorder=1)
        ax.set_xscale("log")
        ax.set_xlabel("FIFO + scoreboard area (µm², log)")
        ax.set_ylabel(ylab)
    extra = [plt.Line2D([], [], ls="none", marker="o", color="#555555", label="W=1"),
             plt.Line2D([], [], ls="none", marker="o", mfc="white", mec="#555555", label="W=2..12"),
             plt.Line2D([], [], ls="none", marker="x", color="#aaaaaa", label="pre-opt W>1"),
             plt.Line2D([], [], color="#222222", lw=0.6, ls=":", label="Pareto front")]
    h = [plt.Line2D([], [], color=COLOR[n], marker=MARK[n], label=f"{n}w") for n in WARPS[:-1]]
    fig.legend(handles=h + extra, loc="upper center", ncol=len(h) + len(extra), frameon=False,
               bbox_to_anchor=(0.5, 1.03), columnspacing=0.9, handlelength=1.5)
    fig.tight_layout(w_pad=1.5)
    save(fig, "perf_vs_area")


fig_speedup()
fig_cost()
fig_pareto()
print("wrote", sorted(p.name for p in FIGS.iterdir()))
