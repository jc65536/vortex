#!/usr/bin/env python3
"""Parse the sweep32 logs into CSVs, join rtlsim with cost, compare with the pre-optimization sweep.

Usage: python3 docs/ooo_sweep32/tabulate.py [--logs <out dir>]   (default <repo>/.ignore/sweep32/out)
Writes perf_simx.csv, perf_rtlsim.csv, combined.csv, preopt_cmp.csv and tables.md next to this script.
Plain python3 stdlib.
"""
import argparse
import csv
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PRE = ROOT / "docs/ooo_sweep"
WARPS = [1, 2, 4, 8, 16, 32]
WINS = [1, 2, 4, 8, 12]
APPS = ["vecadd", "sgemm", "sgemv", "dotproduct", "conv3", "stencil3d", "relu", "madmax"]
# stencil3d cannot launch at 1 warp, so every geomean that spans warp counts uses the other 7 apps.
APPS7 = [a for a in APPS if a != "stencil3d"]
MODES = {"m0": "stream", "m1": "chase", "m2": "sync", "m3c1": "hetero_c1", "m3c2": "hetero_c2"}
# Equal-buffering in-order control for each W: SimX has exact capacity (IBUF 4 + W - 1); RTL needs a power of 2.
CTRL = {"simx": {2: "1i5", 4: "1i7", 8: "1i11", 12: "1i15"},
        "rtlsim": {2: "1i8", 4: "1i8", 8: "1i16", 12: "1i16"}}
PERF = re.compile(r"^PERF: instrs=(\d+), cycles=(\d+), IPC=([\d.]+)", re.M)
LOADLAT = re.compile(r"^PERF: memory: .*load_lat=([\d.]+)", re.M)
OOO_SIMX = re.compile(r"^PERF: core\d+: issue_ooo=(\d+)", re.M)
OOO_RTL = re.compile(r"(issue\d+)-scoreboard perf: issue_ooo=(\d+)")


def parse(p):
    t = p.read_text(errors="replace")
    m = PERF.findall(t)
    ex = re.search(r"^### EXIT: (-?\d+)", t, re.M)
    ok = bool(m) and "PASSED!" in t and ex is not None and ex[1] == "0"
    ooo = [int(x) for x in OOO_SIMX.findall(t)]
    if not ooo:  # rtlsim prints a running total per issue slice; keep the last value of each
        last = {}
        for s, v in OOO_RTL.findall(t):
            last[s] = int(v)
        ooo = list(last.values())
    ll = LOADLAT.findall(t)
    return {"instrs": int(m[-1][0]) if m else "", "cycles": int(m[-1][1]) if m else "",
            "ipc": float(m[-1][2]) if m else "", "passed": ok,
            "issue_ooo": sum(ooo) if ooo else "", "load_lat": float(ll[-1]) if ll else ""}


def spec_split(spec):
    w, _, ib = spec.partition("i")
    return int(w), int(ib) if ib else 4


def collect(logs, drv):
    rows = []
    for kind in ("bench", "app"):
        d = logs / ("bench" if kind == "bench" else "apps") / drv
        for p in sorted(d.glob("*.log")):
            wl, nw, spec = re.match(r"(\w+?)_n(\d+)_w(\w+)\.log$", p.name).groups()
            w, ib = spec_split(spec)
            r = {"driver": drv, "kind": kind, "workload": MODES.get(wl, wl), "warps": int(nw), "spec": spec,
                 "window": w, "ibuf": ib}
            r.update(parse(p))
            rows.append(r)
    rows.sort(key=lambda r: (r["kind"], r["workload"], r["warps"], r["window"], r["ibuf"]))
    return rows


def gm(xs):
    return math.exp(sum(map(math.log, xs)) / len(xs))


def write(name, rows):
    with open(HERE / name, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default=str(ROOT / ".ignore/sweep32/out"))
    logs = Path(ap.parse_args().logs)

    out = []  # markdown lines for tables.md
    P = lambda s="": out.append(s)
    perf = {}
    for drv in ("simx", "rtlsim"):
        rows = collect(logs, drv)
        write(f"perf_{drv}.csv", rows)
        npass = sum(r["passed"] for r in rows)
        P(f"- {drv}: {len(rows)} runs, {npass} passed; failed: "
          + (", ".join(f"{r['workload']} n{r['warps']} w{r['spec']}" for r in rows if not r["passed"]) or "none"))
        perf[drv] = {(r["workload"], r["warps"], r["spec"]): r for r in rows if r["passed"]}

    # ---- instruction-count invariance across W / ibuf ----
    P("\n## Retired-instruction checks\n")
    for drv in ("simx", "rtlsim"):
        groups = {}
        for (wl, nw, spec), r in perf[drv].items():
            groups.setdefault((wl, nw), set()).add(r["instrs"])
        bad = {k: v for k, v in groups.items() if len(v) != 1}
        P(f"- {drv}: {len(groups)} (workload, warps) groups; instrs identical across all specs in "
          f"{len(groups) - len(bad)}" + ("" if not bad else f"; DIFFER: {bad}"))
    diff = [(k, perf['simx'][k]['instrs'], r['instrs']) for k, r in perf['rtlsim'].items()
            if k in perf['simx'] and perf['simx'][k]['instrs'] != r['instrs']]
    P(f"- SimX vs rtlsim instrs differ in {len(diff)} of {len(set(perf['rtlsim']) & set(perf['simx']))} shared runs"
      + (": " + "; ".join(f"{k[0]} n{k[1]} w{k[2]} {a} vs {b}" for k, a, b in sorted(diff)[:12]) if diff else ""))

    def cyc(drv, wl, nw, spec):
        r = perf[drv].get((wl, nw, str(spec)))
        return r["cycles"] if r else None

    def thr(drv, wl, nw, spec):  # bench: each warp does the same work
        a, b = cyc(drv, wl, 1, 1), cyc(drv, wl, nw, spec)
        return nw * a / b if a and b else None

    def app_sp(drv, nw, spec, apps=APPS7):  # fixed problem size: geomean speedup vs 1 warp W=1
        v = [cyc(drv, a, 1, 1) / cyc(drv, a, nw, spec) for a in apps]
        return gm(v)

    def app_wgain(drv, nw, spec, base="1"):  # same warps, vs W=1 (8 apps when available)
        apps = APPS if nw > 1 else APPS7
        return gm([cyc(drv, a, nw, base) / cyc(drv, a, nw, spec) for a in apps])

    def tbl(title, f, fmt="{:.2f}", warps=WARPS, wins=WINS):
        P(f"\n**{title}**\n")
        P("| warps | " + " | ".join(f"W={w}" for w in wins) + " |")
        P("|---|" + "---:|" * len(wins))
        for n in warps:
            vals = [f(n, w) for w in wins]
            P(f"| {n} | " + " | ".join("–" if v is None else fmt.format(v) for v in vals) + " |")

    # ---- cost ----
    def load_cost(p, key=("warps", "window")):
        return {tuple(int(r[k]) for k in key): r for r in csv.DictReader(open(p))}
    cost = load_cost(HERE / "cost/cost_matrix.csv")
    pre_cost = load_cost(PRE / "cost/cost_matrix.csv")

    combined = []
    for n in WARPS:
        for w in WINS:
            c, pc = cost.get((n, w)), pre_cost.get((n, w))
            rec = {"warps": n, "window": w}
            rec["area_um2"] = round(float(c["cell_area_um2"]), 1) if c else ""
            rec["seq_area_um2"] = round(float(c["seq_area_um2"]), 1) if c else ""
            for k in ("fmax_tt_mhz", "fmax_ss_mhz", "fmax_ff_mhz"):
                rec[k] = int(c[k]) if c else ""
            rec["preopt_area_um2"] = round(float(pc["cell_area_um2"]), 1) if pc else ""
            rec["preopt_fmax_ss_mhz"] = int(pc["fmax_ss_mhz"]) if pc else ""
            for wl in ("stream", "chase", "sync"):
                rec[f"{wl}_thr"] = round(thr("rtlsim", wl, n, w), 4)
            for wl in ("stream", "chase", "sync", "hetero_c1", "hetero_c2"):
                a, b = cyc("rtlsim", wl, n, 1), cyc("rtlsim", wl, n, w)
                rec[f"{wl}_vs_W1"] = round(a / b, 4) if a and b else ""
            rec["apps7_speedup"] = round(app_sp("rtlsim", n, w), 4)
            rec["apps_vs_W1"] = round(app_wgain("rtlsim", n, w), 4)
            for wl in ("stream", "sync"):
                ct = CTRL["rtlsim"].get(w)
                rec[f"{wl}_ooo_only"] = round(cyc("rtlsim", wl, n, ct) / cyc("rtlsim", wl, n, w), 4) if ct else ""
            combined.append(rec)
    base_area = combined[0]["area_um2"]
    for rec in combined:
        for k in ("stream_thr", "apps7_speedup"):
            rec[k + "_per_area"] = round(rec[k] / rec["area_um2"] * base_area, 4) if rec["area_um2"] else ""
    write("combined.csv", combined)
    C = {(r["warps"], r["window"]): r for r in combined}

    P("\n## rtlsim performance (reference)\n")
    tbl("Streaming-miss throughput (ooo_bench m0, ×1 warp W=1)", lambda n, w: C[n, w]["stream_thr"])
    tbl("Synchronized-stall throughput (m2, ×1 warp W=1)", lambda n, w: C[n, w]["sync_thr"])
    tbl("Pointer-chase throughput (m1, ×1 warp W=1)", lambda n, w: C[n, w]["chase_thr"])
    tbl("Apps geomean speedup vs 1 warp W=1 (7 apps, excl. stencil3d)", lambda n, w: C[n, w]["apps7_speedup"])
    for wl in ("stream", "sync", "chase", "hetero_c1", "hetero_c2"):
        tbl(f"{wl}: speedup vs same warps W=1", lambda n, w, wl=wl: C[n, w][f"{wl}_vs_W1"] or None, "{:.3f}")
    tbl("Apps geomean speedup vs same warps W=1 (8 apps; 7 at 1 warp)", lambda n, w: C[n, w]["apps_vs_W1"], "{:.3f}")
    P("\n**Equal-buffering in-order control (rtlsim)**: OoO-only = cycles(control)/cycles(W); "
      "W=2,4 vs 1i8, W=8,12 vs 1i16\n")
    for wl in ("stream", "sync"):
        tbl(f"{wl} OoO-only", lambda n, w, wl=wl: C[n, w][f"{wl}_ooo_only"] or None, "{:.3f}", wins=WINS[1:])
    P("\n**Equal-buffering in-order control (SimX, exact capacity 1i5/1i7/1i11/1i15)**\n")
    for wl in ("stream", "sync", "chase"):
        tbl(f"SimX {wl} OoO-only", lambda n, w, wl=wl: cyc("simx", wl, n, CTRL["simx"][w]) / cyc("simx", wl, n, w),
            "{:.3f}", wins=WINS[1:])
        tbl(f"SimX {wl} control vs W=1", lambda n, w, wl=wl: cyc("simx", wl, n, 1) / cyc("simx", wl, n, CTRL["simx"][w]),
            "{:.3f}", wins=WINS[1:])
    tbl("rtlsim stream control vs W=1", lambda n, w: cyc("rtlsim", "stream", n, 1) / cyc("rtlsim", "stream", n, CTRL["rtlsim"][w]),
        "{:.3f}", wins=WINS[1:])

    P("\n## Per-app speedup vs same warps W=1 (rtlsim)\n")
    for a in APPS:
        tbl(a, lambda n, w, a=a: (cyc("rtlsim", a, n, 1) / cyc("rtlsim", a, n, w)) if cyc("rtlsim", a, n, w) else None,
            "{:.3f}")

    P("\n## Cost (FIFO + scoreboard, ASAP7)\n")
    cw = WARPS[:-1]
    tbl("Area (µm²), latest", lambda n, w: C[n, w]["area_um2"], "{:,.0f}", warps=cw)
    tbl("Area (µm²), pre-opt", lambda n, w: C[n, w]["preopt_area_um2"] or None, "{:,.0f}", warps=cw)
    tbl("Area saving vs pre-opt (%)", lambda n, w: (100 * (1 - C[n, w]["area_um2"] / C[n, w]["preopt_area_um2"]))
        if C[n, w]["preopt_area_um2"] else None, "{:.1f}", warps=cw)
    tbl("Area growth vs same warps W=1 (%), latest", lambda n, w: 100 * (C[n, w]["area_um2"] / C[n, 1]["area_um2"] - 1),
        "{:.0f}", warps=cw)
    tbl("Window area per warp vs W=1 (µm²), latest", lambda n, w: (C[n, w]["area_um2"] - C[n, 1]["area_um2"]) / n,
        "{:.0f}", warps=cw)
    for k in ("fmax_ss_mhz", "fmax_tt_mhz", "fmax_ff_mhz"):
        tbl(f"{k}, latest", lambda n, w, k=k: C[n, w][k], "{:d}", warps=cw)
    tbl("fmax_ss_mhz, pre-opt", lambda n, w: C[n, w]["preopt_fmax_ss_mhz"] or None, "{:d}", warps=cw)
    tbl("Apps (7) speedup per area, ×(1,1)", lambda n, w: C[n, w]["apps7_speedup_per_area"], "{:.2f}", warps=cw)
    tbl("Stream throughput per area, ×(1,1)", lambda n, w: C[n, w]["stream_thr_per_area"], "{:.2f}", warps=cw)

    # ---- SimX vs rtlsim agreement ----
    P("\n## SimX vs rtlsim agreement: cycles(simx)/cycles(rtlsim)\n")
    shared = sorted(set(perf["simx"]) & set(perf["rtlsim"]), key=lambda k: (k[1], k[0], k[2]))
    P("| warps | bench mean |Δ| | bench max |Δ| | apps mean |Δ| | apps max |Δ| | worst run |")
    P("|---|---:|---:|---:|---:|---|")
    for n in WARPS:
        line, worst = [], (0, "")
        for kind in ("bench", "app"):
            ds = []
            for k in shared:
                if k[1] != n or perf["rtlsim"][k]["kind"] != kind:
                    continue
                d = perf["simx"][k]["cycles"] / perf["rtlsim"][k]["cycles"] - 1
                ds.append(abs(d))
                if abs(d) > abs(worst[0]):
                    worst = (d, f"{k[0]} w{k[2]}")
            line += [f"{100 * sum(ds) / len(ds):.1f}%", f"{100 * max(ds):.1f}%"]
        P(f"| {n} | " + " | ".join(line) + f" | {worst[1]} ({100 * worst[0]:+.1f}%) |")
    tbl("Apps (7) geomean speedup vs 1 warp W=1, SimX", lambda n, w: app_sp("simx", n, w))
    tbl("stream throughput, SimX", lambda n, w: thr("simx", "stream", n, w))

    # ---- latest vs pre-opt cycles (warps 1-8) ----
    pre = {"rtlsim": {}, "simx": {}}
    for drv, sub in (("rtlsim", "rtl"), ("simx", "simx")):
        for r in csv.DictReader(open(PRE / f"{sub}_bench/ooo_bench_{drv}.csv")):
            if r["passed"] == "True":
                pre[drv][(MODES[r["mode"]], int(r["warps"]), r["window"])] = (int(r["cycles"]), int(r["instrs"]))
        for r in csv.DictReader(open(PRE / f"{sub}_apps/apps_{drv}.csv")):
            if r["status"] == "PASS":
                pre[drv][(r["app"], int(r["warps"]), r["W"])] = (int(r["cycles"]), int(r["instrs"]))
    cmp_rows = []
    for drv in ("simx", "rtlsim"):
        for k, (pc, pi) in sorted(pre[drv].items()):
            r = perf[drv].get(k)
            if not r:
                continue
            cmp_rows.append({"driver": drv, "workload": k[0], "warps": k[1], "spec": k[2], "preopt_cycles": pc,
                             "cycles": r["cycles"], "ratio": round(r["cycles"] / pc, 5), "preopt_instrs": pi,
                             "instrs": r["instrs"]})
    write("preopt_cmp.csv", cmp_rows)
    P("\n## Latest vs pre-opt cycles (warps 1–8, overlapping configs)\n")
    for drv in ("simx", "rtlsim"):
        rs = [r for r in cmp_rows if r["driver"] == drv]
        same = sum(r["cycles"] == r["preopt_cycles"] for r in rs)
        isame = sum(r["instrs"] == r["preopt_instrs"] for r in rs)
        P(f"- {drv}: {len(rs)} configs compared; cycles identical in {same}; instrs identical in {isame}")
        for r in rs:
            if r["cycles"] != r["preopt_cycles"] or r["instrs"] != r["preopt_instrs"]:
                P(f"  - {r['workload']} n{r['warps']} w{r['spec']}: cycles {r['preopt_cycles']} -> {r['cycles']} "
                  f"({r['ratio']}), instrs {r['preopt_instrs']} -> {r['instrs']}")

    (HERE / "tables.md").write_text("# sweep32 tables (generated by tabulate.py)\n\n" + "\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
