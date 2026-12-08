#!/usr/bin/env python3
"""Join rtlsim cycles/issue_ooo of the reduced window (logs/new) with the baseline:
ooo_sweep CSVs for bench/apps, a baseline-RTL rerun (logs/base) for ooo_hazard."""
import csv, re, sys
from pathlib import Path
new, base, sweep, out = map(Path, sys.argv[1:5])
def parse(p):
    t = p.read_text(errors="replace")
    c = re.findall(r"cycles=(\d+)", t); o = re.findall(r"issue_ooo=(\d+)", t)
    ok = "### EXIT: 0" in t and "PASSED" in t
    return (int(c[-1]) if c else None, int(o[-1]) if o else None, ok)
bench = {(r["mode"], r["warps"], r["window"]): r for r in csv.DictReader(open(sweep / "rtl_bench/ooo_bench_rtlsim.csv"))}
apps = {(r["app"], r["warps"], r["W"]): r for r in csv.DictReader(open(sweep / "rtl_apps/apps_rtlsim.csv"))}
rows = []
for p in sorted(new.glob("*.log")):
    k = p.stem.split("_"); c, o, ok = parse(p)
    if k[0] == "bench":
        b = bench[(k[1], k[2], k[3])]; bc, bo, src = int(b["cycles"]), int(b["issue_ooo"]), "ooo_sweep rtl_bench csv"
        test, nw, w = f"ooo_bench {k[1]}", k[2], k[3]
    elif k[0] == "app":
        b = apps[(k[1], k[2], k[3])]; bc, bo, src = int(b["cycles"]), int(b["issue_ooo"] or 0), "ooo_sweep rtl_apps csv"
        test, nw, w = k[1], k[2], k[3]
    else:
        bc, bo, _ = parse(base / p.name); src = "baseline RTL rerun"
        test, nw, w = "ooo_hazard", k[1], k[2]
    rows.append(dict(test=test, warps=nw, W=w, passed=ok, base_cycles=bc, new_cycles=c, base_issue_ooo=bo,
                     new_issue_ooo=o, identical=(bc == c and bo == o), baseline_source=src))
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for r in rows: print(r)
print("all identical:", all(r["identical"] and r["passed"] for r in rows), len(rows))
