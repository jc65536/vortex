#!/usr/bin/env python3
"""Baseline (ooo_sweep cost_matrix.csv) vs reduced window (cost_matrix.csv here) -> comparison.csv."""
import csv, json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
base = {(r["warps"], r["window"]): r for r in csv.DictReader(open(sys.argv[1]))}
new = list(csv.DictReader(open(here / "cost_matrix.csv")))
for d in sorted(here.glob("results/r1only_n*_w*/metrics.json")):   # diagnostic: R1 only
    m = json.loads(d.read_text())
    new.append({"variant": "r1only", "warps": str(m["warps"]), "window": str(m["window"]),
                "cell_area_um2": m["cell_area_um2"], "cell_count": m["cell_count"], "ff_count": m["ff_count"],
                "fmax_tt_mhz": m["fmax_tt_mhz"], "fmax_ss_mhz": m["fmax_ss_mhz"], "fmax_ff_mhz": m["fmax_ff_mhz"],
                "ss_setup_slack_800_ns": m["ss_setup_slack_800_ns"], "rtl_test_pass": m["rtl_test"]["all_pass"]})
rows = []
for r in new:
    n, w = r["warps"], r["window"]; b = base[(n, w)]; b1 = base[(n, "1")]
    a, ab, a1 = float(r["cell_area_um2"]), float(b["cell_area_um2"]), float(b1["cell_area_um2"])
    rows.append({"variant": r.get("variant", "r1r2"), "warps": n, "window": w,
                 "area_base": ab, "area_new": a, "d_area": round(a - ab, 3), "d_area_per_warp": round((a - ab) / int(n), 1),
                 "ovh_per_warp_base": round((ab - a1) / int(n), 1), "ovh_per_warp_new": round((a - a1) / int(n), 1),
                 "cells_base": b["cell_count"], "cells_new": r["cell_count"], "ff_base": b["ff_count"], "ff_new": r["ff_count"],
                 "fmax_tt_base": b["fmax_tt_mhz"], "fmax_tt_new": r["fmax_tt_mhz"], "fmax_ss_base": b["fmax_ss_mhz"],
                 "fmax_ss_new": r["fmax_ss_mhz"], "fmax_ff_base": b["fmax_ff_mhz"], "fmax_ff_new": r["fmax_ff_mhz"],
                 "ss_setup_800_base": round(float(b["ss_setup_slack_800_ns"]), 4),
                 "ss_setup_800_new": round(float(r["ss_setup_slack_800_ns"]), 4), "rtl_tb_new": r["rtl_test_pass"]})
with open(here / "comparison.csv", "w", newline="") as f:
    wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
for r in rows: print(r)
