#!/usr/bin/env python3
"""Standalone VX_issue_window area attribution from standalone_runs.csv -> breakdown.csv."""
import csv
from pathlib import Path
here = Path(__file__).resolve().parents[1]
A = {}
for r in csv.DictReader(open(here / "standalone_runs.csv")):
    A[(r["tag"], int(r["window"]))] = float(r["area_um2"])
FF = 0.2916   # DFFHQNx1_ASAP7_75t_R um2 (stat_lib)
PASS_B, CTL_B = 68, 40   # stored bits/entry: passive payload, control fields (wid is never stored)
rows = []
for W in (2, 4):
    a = lambda t: A[(t, W)]
    base, haz, pay, res = a("base"), a("base") - a("nohaz"), a("nohaz") - a("nohaz_nopass"), a("nohaz_nopass")
    busy, dep, cls = a("base") - a("nobusy"), a("base") - a("nodep"), a("base") - a("nocls")
    outmux = a("base") - a("pass_out0")
    ctl_ff = CTL_B * W * FF
    st_ff = (2 * W + W * (W - 1)) * FF          # valid, ready, rw/war lower triangles
    parts = [
        ("GPR/xreg busy reduction (regs_mask decode & wb_inuse, W+1 copies)", busy),
        ("dependency matrix (rw/war compares, bits, shift, rsv)", dep),
        ("class/FU terms (serial, LSU order, fu_goingfull)", cls),
        ("hazard-term overlap (sum of singles - joint)", haz - busy - dep - cls),
        ("passive payload flops (68 b/entry)", PASS_B * W * FF),
        ("passive payload output mux (data_r[sel])", outmux),
        ("passive payload insert/shift next-state muxes", pay - PASS_B * W * FF - outmux),
        ("control payload flops (40 b/entry)", ctl_ff),
        ("valid/ready/rw/war flops", st_ff),
        ("control-field shift/insert/out muxes, queue control, oldest-ready select", res - ctl_ff - st_ff),
    ]
    assert abs(sum(p[1] for p in parts) - base) < 1e-6
    for name, v in parts:
        rows.append({"W": W, "part": name, "um2": round(v, 1), "pct_of_window": round(100 * v / base, 1)})
    rows.append({"W": W, "part": "TOTAL standalone window (baseline)", "um2": round(base, 1), "pct_of_window": 100.0})
    for t, lab in (("r1", "after R1 (incremental operand busy)"), ("r1r2", "after R1+R2 (final)")):
        rows.append({"W": W, "part": f"TOTAL standalone window {lab}", "um2": round(a(t), 1), "pct_of_window": round(100 * a(t) / base, 1)})
with open(here / "breakdown.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for r in rows: print(r["W"], f'{r["um2"]:8.1f} {r["pct_of_window"]:6.1f}%  {r["part"]}')
