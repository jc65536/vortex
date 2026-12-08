#!/usr/bin/env python3
"""Parse alt-fetch rtlsim logs, join with the ooo-sweep baseline, write CSVs and print tables.

Usage: tabulate.py <logs_dir> <baseline_bench_csv> <baseline_apps_csv>
Writes bench_rtlsim.csv, apps_rtlsim.csv, verify_rtlsim.csv next to this script.
"""
import csv, math, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
logs, base_bench_csv, base_apps_csv = map(Path, sys.argv[1:4])
PERF = re.compile(r'^PERF: instrs=(\d+), cycles=(\d+)')
OOO = re.compile(r'scoreboard perf: issue_ooo=(\d+)')
MODES = {"m0": "stream", "m2": "sync", "m1": "chase"}
APPS = ["vecadd", "sgemm", "sgemv", "dotproduct", "conv3", "stencil3d", "relu", "madmax"]


def parse(p):
    t = p.read_text(errors="replace")
    perf = [m.groups() for m in map(PERF.match, t.splitlines()) if m]
    ex = re.search(r'^### EXIT: (-?\d+)', t, re.M)
    ooo = OOO.findall(t)
    ok = bool(perf) and "PASSED" in t and ex is not None and ex[1] == "0"
    return {"passed": ok, "exit": ex[1] if ex else None,
            "instrs": int(perf[-1][0]) if perf else None, "cycles": int(perf[-1][1]) if perf else None,
            "issue_ooo": sum(map(int, ooo)) if ooo else ""}


def geomean(xs):
    xs = [x for x in xs if x]
    return math.exp(sum(map(math.log, xs)) / len(xs)) if xs else float("nan")


# ---------------- bench ----------------
bb = {}
for r in csv.DictReader(open(base_bench_csv)):
    w = int(r["window"]) if r["window"].isdigit() else r["window"]
    bb[(r["mode"], int(r["warps"]), w)] = int(r["cycles"])
bench = []
for p in sorted((logs / "bench").glob("*.log")):
    m = re.match(r'(m\d)_n(\d+)_w(\w+?)_u(\d)\.log', p.name)
    mode, nw, w, u = m[1], int(m[2]), (int(m[3]) if m[3].isdigit() else m[3]), int(m[4])
    r = parse(p)
    b1, bw = bb.get((mode, nw, 1)), bb.get((mode, nw, w))
    bench.append(dict(mode=mode, name=MODES.get(mode, mode), warps=nw, W=w, unlock=u, **r,
                      base_w1_cycles=b1, base_sameW_cycles=bw,
                      speedup_vs_base_w1=round(b1 / r["cycles"], 4) if b1 and r["cycles"] else "",
                      speedup_vs_base_sameW=round(bw / r["cycles"], 4) if bw and r["cycles"] else "",
                      base_sameW_speedup_vs_w1=round(b1 / bw, 4) if b1 and bw else ""))
with open(HERE / "bench_rtlsim.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(bench[0])); w.writeheader(); w.writerows(bench)

# ---------------- apps ----------------
ba = {}
for r in csv.DictReader(open(base_apps_csv)):
    if r["status"] == "PASS":
        ba[(r["app"], int(r["warps"]), int(r["W"]))] = (int(r["cycles"]), int(r["instrs"]))
apps = []
for p in sorted(logs.glob("apps/u*/w*/rtlsim/*.log")):
    u = int(p.parts[-4][1:]); w = int(p.parts[-3][1:])
    app, nw = re.match(r'(\w+?)_warps(\d+)\.log', p.name).groups(); nw = int(nw)
    r = parse(p)
    b1, bw = ba.get((app, nw, 1)), ba.get((app, nw, w))
    apps.append(dict(app=app, warps=nw, W=w, unlock=u, **r,
                     base_w1_cycles=b1[0] if b1 else "", base_sameW_cycles=bw[0] if bw else "",
                     instrs_match_base=(bw[1] == r["instrs"]) if bw and r["instrs"] else "",
                     speedup_vs_base_w1=round(b1[0] / r["cycles"], 4) if b1 and r["cycles"] else "",
                     speedup_vs_base_sameW=round(bw[0] / r["cycles"], 4) if bw and r["cycles"] else "",
                     base_sameW_speedup_vs_w1=round(b1[0] / bw[0], 4) if b1 and bw else ""))
if apps:
    with open(HERE / "apps_rtlsim.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(apps[0])); w.writeheader(); w.writerows(apps)

# ---------------- verify ----------------
ver = []
for p in sorted(logs.glob("verify/u*/w*/rtlsim/*.log")):
    u = int(p.parts[-4][1:]); w = int(p.parts[-3][1:])
    app, nw = re.match(r'(\w+?)_warps(\d+)\.log', p.name).groups()
    ver.append(dict(app=app, warps=int(nw), W=w, unlock=u, **parse(p)))
with open(HERE / "verify_rtlsim.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(ver[0])); w.writeheader(); w.writerows(ver)

# ---------------- print ----------------
f2 = lambda x: f"{x:.3f}" if isinstance(x, float) else str(x)
print("## bench (rtlsim): cycles, speedup vs base W=1 | vs base same W")
idx = {(r["mode"], r["warps"], r["W"], r["unlock"]): r for r in bench}
for mode in MODES:
    print(f"\n### {MODES[mode]} ({mode})")
    print("| warps | base W=1 | base W=2 | base W=4 | u1 W=1 | u1 W=2 | u2 W=1 | u2 W=2 | u2 W=4 |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for nw in (1, 2, 4):
        b1 = bb.get((mode, nw, 1))
        cells = [f"{b1}"] + [f2(b1 / bb[(mode, nw, w)]) if (mode, nw, w) in bb else "" for w in (2, 4)]
        for u, w in ((1, 1), (1, 2), (2, 1), (2, 2), (2, 4)):
            r = idx.get((mode, nw, w, u))
            cells.append(f"{r['speedup_vs_base_w1']:.3f} / {r['speedup_vs_base_sameW']:.3f}" if r and r["cycles"] else "")
        print(f"| {nw} | " + " | ".join(cells) + " |")
    for nw in (1, 2):
        r = idx.get((mode, nw, "1i8", 2))
        if r and r["cycles"]:
            print(f"in-order control W=1 IBUF=8, {nw} warp(s): base {bb.get((mode, nw, '1i8'))} cycles, "
                  f"u2 {r['cycles']} cycles; u2 W=2 vs u2 1i8 (OoO-only) = "
                  f"{r['cycles'] / idx[(mode, nw, 2, 2)]['cycles']:.3f}")
    print("(base columns: base W=1 cycles, then base W=2/W=4 speedup over base W=1; uX cells: vs base W=1 / vs base same W)")

if apps:
    print("\n## apps (rtlsim, unlock=2): geomean speedup (7 apps, stencil3d excluded at 1 warp)")
    print("| warps | base W=2 vs W=1 | u2 W=1 vs base W=1 | u2 W=2 vs base W=1 | u2 W=2 vs base W=2 | all pass |")
    print("|---|---:|---:|---:|---:|---|")
    for nw in (1, 2, 4):
        rows = {(r["app"], r["W"]): r for r in apps if r["warps"] == nw and r["unlock"] == 2}
        ok = all(r["passed"] for r in rows.values() if not (r["app"] == "stencil3d" and nw == 1))
        sel = [a for a in APPS if a != "stencil3d"]
        g = lambda W, key: geomean([rows[(a, W)][key] for a in sel if (a, W) in rows and rows[(a, W)][key] != ""])
        gb = geomean([ba[(a, nw, 1)][0] / ba[(a, nw, 2)][0] for a in sel if (a, nw, 1) in ba and (a, nw, 2) in ba])
        print(f"| {nw} | {gb:.3f} | {g(1, 'speedup_vs_base_w1'):.3f} | {g(2, 'speedup_vs_base_w1'):.3f} | "
              f"{g(2, 'speedup_vs_base_sameW'):.3f} | {ok} ({len(rows)} runs) |")
    for nw in (1, 2, 4):
        sel = [a for a in APPS if a != "stencil3d"]
        u1 = {r["app"]: r for r in apps if r["warps"] == nw and r["unlock"] == 1 and r["W"] == 1}
        if u1:
            g = geomean([u1[a]["speedup_vs_base_w1"] for a in sel if a in u1 and u1[a]["speedup_vs_base_w1"] != ""])
            print(f"u1 W=1, {nw} warp(s): geomean vs base W=1 = {g:.3f}; all pass = "
                  f"{all(r['passed'] for a, r in u1.items() if not (a == 'stencil3d' and nw == 1))} ({len(u1)} runs)")
    print("\nper-app (u2): speedup vs base same W")
    print("| app | " + " | ".join(f"n{nw} W{w}" for nw in (1, 2, 4) for w in (1, 2)) + " |")
    print("|---|" + "---:|" * 6)
    for a in APPS:
        cells = []
        for nw in (1, 2, 4):
            for w in (1, 2):
                r = next((r for r in apps if r["app"] == a and r["warps"] == nw and r["W"] == w and r["unlock"] == 2), None)
                if a == "stencil3d" and nw == 1: cells.append("n/a (launch limit)")
                elif not r: cells.append("")
                elif not r["passed"]: cells.append("FAIL")
                else: cells.append(f"{r['speedup_vs_base_sameW']:.3f}")
        print(f"| {a} | " + " | ".join(cells) + " |")

print("\n## verify")
for r in ver:
    print(f"{r['app']} warps={r['warps']} W={r['W']} u={r['unlock']}: {'PASS' if r['passed'] else 'FAIL'} cycles={r['cycles']}")
