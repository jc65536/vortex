#!/usr/bin/env python3
"""Parse ooo-merge rtlsim logs, join with reference CSVs, write perf_rtlsim.csv and print markdown tables.

Usage: tabulate.py <sweep_wt_root>   (e.g. /home/.../.ignore/ooo_sweep_wt)
Reads logs/ next to this script; reference CSVs from the sweep worktree and docs/ooo_alt/{isocap,fetch}.
"""
import csv, math, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALT = HERE.parent / "ooo_alt"
SWEEP = Path(sys.argv[1]) / "docs/ooo_sweep"
LOGS = HERE / "logs"
PERF = re.compile(r'^PERF: instrs=(\d+), cycles=(\d+)')
OOO = re.compile(r'scoreboard perf: issue_ooo=(\d+)')
APPS = ["vecadd", "sgemm", "sgemv", "dotproduct", "conv3", "stencil3d", "relu", "madmax"]
WARPS = [1, 2, 4]


def parse(p):
    t = p.read_text(errors="replace")
    perf = [m.groups() for m in map(PERF.match, t.splitlines()) if m]
    ex = re.search(r'^### EXIT: (-?\d+)', t, re.M)
    ooo = OOO.findall(t)
    ok = bool(perf) and "PASSED" in t and ex is not None and ex[1] == "0"
    return {"passed": ok, "exit": ex[1] if ex else "",
            "instrs": int(perf[-1][0]) if perf else "", "cycles": int(perf[-1][1]) if perf else "",
            "issue_ooo": sum(map(int, ooo)) if ooo else ""}


def gm(xs):
    xs = [x for x in xs if x]
    return math.exp(sum(map(math.log, xs)) / len(xs)) if xs else float("nan")


# ---------- reference data: ref[(ib, W, u)][(workload, warps)] = (cycles, instrs) ----------
ref = {}
def put(cfg, wl, nw, cyc, ins):
    ref.setdefault(cfg, {})[(wl, int(nw))] = (int(cyc), int(ins) if ins not in ("", None) else None)

for r in csv.DictReader(open(SWEEP / "rtl_apps/apps_rtlsim.csv")):
    if r["status"] == "PASS" and r["W"] in ("1", "2"):
        put((4, int(r["W"]), 0), r["app"], r["warps"], r["cycles"], r["instrs"])
for r in csv.DictReader(open(SWEEP / "rtl_bench/ooo_bench_rtlsim.csv")):
    if r["passed"] == "True" and r["window"] in ("1", "2"):
        put((4, int(r["window"]), 0), r["mode"], r["warps"], r["cycles"], r["instrs"])
for r in csv.DictReader(open(ALT / "isocap/perf_rtlsim.csv")):
    if r["passed"] == "True" and r["ibuf"] == "2" and r["window"] == "2" and r["workload"] != "hazard":
        put((2, 2, 0), r["workload"], r["warps"], r["cycles"], r["instrs"])
for r in csv.DictReader(open(ALT / "fetch/apps_rtlsim.csv")):
    if r["passed"] == "True" and r["W"] == "2" and r["unlock"] == "2":
        put((4, 2, 2), r["app"], r["warps"], r["cycles"], r["instrs"])
for r in csv.DictReader(open(ALT / "fetch/bench_rtlsim.csv")):
    if r["passed"] == "True" and r["W"] == "2" and r["unlock"] == "2" and r["mode"] in ("m0", "m2"):
        put((4, 2, 2), r["mode"], r["warps"], r["cycles"], r["instrs"])
BASE = ref[(4, 1, 0)]

# ---------- our runs ----------
rows = []
def add(phase, ib, w, u, nw, wl, p):
    r = parse(p)
    b = BASE.get((wl, nw))
    rows.append(dict(phase=phase, ibuf=ib, W=w, unlock=u, warps=nw, workload=wl, **r,
                     base_cycles=b[0] if b else "", base_instrs=b[1] if b and b[1] else "",
                     instrs_match_base=(b[1] == r["instrs"]) if b and b[1] and r["instrs"] else "",
                     speedup_vs_base=round(b[0] / r["cycles"], 4) if b and r["cycles"] else "",
                     log=str(p.relative_to(HERE))))

for sub, phase in (("verify", "verify"), ("apps", "sweep")):
    for p in sorted(LOGS.glob(f"{sub}/i*/u*/w*/rtlsim/*.log")):
        ib, u, w = (int(x[1:]) for x in p.parts[-5:-2])
        app, nw = re.match(r'(\w+?)_warps(\d+)\.log', p.name).groups()
        add(phase, ib, w, u, int(nw), app, p)
for sub, phase in (("verify_bench", "verify"), ("bench", "sweep")):
    for p in sorted(LOGS.glob(f"{sub}/*.log")):
        m = re.match(r'(m\d)_n(\d+)_i(\d+)_w(\d+)_u(\d)\.log', p.name)
        add(phase, int(m[3]), int(m[4]), int(m[5]), int(m[2]), m[1], p)
p = LOGS / "verify_default_vecadd_n4.log"
if p.exists():
    t = p.read_text(errors="replace") + "\n### EXIT: 0\n"  # run by hand, rc=0 recorded in transcript
    q = LOGS / ".tmp"; q.write_text(t); add("verify", 4, 1, 0, 4, "vecadd", q); rows[-1]["log"] = str(p.relative_to(HERE)); q.unlink()

with open(HERE / "perf_rtlsim.csv", "w", newline="") as f:
    wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)

# ---------- verification table ----------
EXP = [((4, 1, 0), "vecadd", 4, 1216), ((4, 1, 0), "m0", 1, 16635),
       ((4, 2, 2), "vecadd", 1, 3605), ((4, 2, 2), "sgemm", 2, 183886), ((4, 2, 2), "conv3", 2, 345924),
       ((4, 2, 2), "sgemv", 4, 131918), ((4, 2, 2), "m0", 1, 11343), ((4, 2, 2), "m0", 4, 13097),
       ((4, 2, 2), "m2", 1, 11943), ((4, 2, 2), "m2", 4, 19498),
       ((4, 2, 2), "ooo_hazard", 1, None), ((4, 2, 2), "ooo_hazard", 4, None),
       ((2, 2, 2), "ooo_hazard", 1, None), ((2, 2, 2), "ooo_hazard", 4, None)]
idx = {(r["phase"], r["ibuf"], r["W"], r["unlock"], r["workload"], r["warps"]): r for r in rows}
print("## verification\n\n| (IBUF, W, unlock) | workload | warps | expected | got | result |\n|---|---|---:|---:|---:|---|")
for cfg, wl, nw, e in EXP:
    r = idx.get(("verify",) + cfg + (wl, nw))
    if not r:
        print(f"| {cfg} | {wl} | {nw} | {e or 'PASS'} | missing | **MISSING** |"); continue
    got = r["cycles"]
    ok = r["passed"] and (e is None or got == e)
    print(f"| ({cfg[0]}, {cfg[1]}, {cfg[2]}) | {wl} | {nw} | {e if e else 'PASS'} | "
          f"{('PASS, ' + str(got) + ' cyc') if e is None and r['passed'] else got} | {'ok' if ok else '**MISMATCH/FAIL**'} |")

# ---------- sweep tables ----------
ours = {}
for r in rows:
    if r["phase"] == "sweep" and r["passed"]:
        ours.setdefault((r["ibuf"], r["W"], r["unlock"]), {})[(r["workload"], r["warps"])] = (r["cycles"], r["instrs"])
DESIGNS = [("window only (4,2,0)", (4, 2, 0), ref), ("(2,2,0)", (2, 2, 0), ref),
           ("(4,2,u2)", (4, 2, 2), ref), ("**R1 (2,2,u1)**", (2, 2, 1), ours), ("**R2 (2,2,u2)**", (2, 2, 2), ours)]


def sp(src, cfg, wl, nw):
    d = src.get(cfg, {}); b = BASE.get((wl, nw)); x = d.get((wl, nw))
    return b[0] / x[0] if b and x else None


for nw in WARPS:
    apps = [a for a in APPS if (a, nw) in BASE]
    print(f"\n## {nw} warp(s)  (speedup vs baseline (4,1,0); apps geomean over {len(apps)} apps)\n")
    print("| design | stream m0 | sync m2 | apps geomean | geomean excl. stencil3d | " + " | ".join(apps) + " |")
    print("|---|---:|---:|---:|---:|" + "---:|" * len(apps))
    for name, cfg, src in DESIGNS:
        s = [sp(src, cfg, a, nw) for a in apps]
        g = gm(s) if all(s) else float("nan")
        s7 = [v for a, v in zip(apps, s) if a != "stencil3d"]
        g7 = gm(s7) if all(s7) else float("nan")
        f = lambda v: f"{v:.3f}" if v else "n/a"
        print(f"| {name} | {f(sp(src, cfg, 'm0', nw))} | {f(sp(src, cfg, 'm2', nw))} | {f(g)}"
              f"{'' if all(s) else ' (incomplete)'} | {f(g7)} | " + " | ".join(f(v) for v in s) + " |")

# ---------- regressions / instruction checks ----------
print("\n## checks")
for r in rows:
    if r["phase"] != "sweep":
        continue
    if not r["passed"]:
        print(f"- FAIL: {r['workload']} warps={r['warps']} cfg=({r['ibuf']},{r['W']},u{r['unlock']}) exit={r['exit']}")
    elif r["instrs_match_base"] is False:
        print(f"- INSTR MISMATCH: {r['workload']} warps={r['warps']} cfg=({r['ibuf']},{r['W']},u{r['unlock']}) "
              f"{r['instrs']} vs {r['base_instrs']}")
    else:
        cfg = (r["ibuf"], r["W"], r["unlock"])
        ref42 = ref[(4, 2, 2)].get((r["workload"], r["warps"]))
        if r["speedup_vs_base"] and r["speedup_vs_base"] < 1.0:
            print(f"- below baseline: {r['workload']} warps={r['warps']} cfg={cfg} {r['speedup_vs_base']}")
        if cfg == (2, 2, 2) and ref42 and r["cycles"] > ref42[0]:
            print(f"- R2 slower than (4,2,u2): {r['workload']} warps={r['warps']} {r['cycles']} vs {ref42[0]} "
                  f"({ref42[0] / r['cycles']:.4f})")
        ref220 = ref[(2, 2, 0)].get((r["workload"], r["warps"]))
        if r["unlock"] and r["ibuf"] == 2 and ref220 and r["cycles"] > ref220[0]:
            print(f"- slower than (2,2,0): {r['workload']} warps={r['warps']} cfg={cfg} {r['cycles']} vs {ref220[0]}")
