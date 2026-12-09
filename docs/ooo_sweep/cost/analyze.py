#!/usr/bin/env python3
"""Print markdown tables (main matrix + derived overheads) from cost_matrix.csv."""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
rows = list(csv.DictReader(open(HERE / "cost_matrix.csv")))
R = {(int(r["warps"]), int(r["window"])): r for r in rows}
WARPS = sorted({k[0] for k in R})
WINS = sorted({k[1] for k in R})
A = lambda n, w: float(R[(n, w)]["cell_area_um2"])


def table(head, body):
    print("| " + " | ".join(head) + " |")
    print("|" + "|".join("---:" for _ in head) + "|")
    for b in body:
        print("| " + " | ".join(map(str, b)) + " |")
    print()


print("### Per-design results (800 MHz netlist, nominal I/O)\n")
table(["warps", "W", "area um2", "seq um2", "cells", "FFs", "TT setup ns", "TT hold ns", "Fmax TT", "Fmax SS", "Fmax FF", "RTL tb"],
      [[n, w, f"{A(n, w):.3f}", R[(n, w)]["seq_area_um2"], R[(n, w)]["cell_count"], R[(n, w)]["ff_count"],
        f"{float(R[(n, w)]['tt_setup_slack_800_ns']):+.4f}", f"{float(R[(n, w)]['tt_hold_slack_800_ns']):+.4f}",
        R[(n, w)]["fmax_tt_mhz"], R[(n, w)]["fmax_ss_mhz"], R[(n, w)]["fmax_ff_mhz"],
        "pass" if R[(n, w)]["rtl_test_pass"] == "True" else R[(n, w)]["rtl_test_pass"]] for n, w in sorted(R)])

print("### Total area (um2), warps x W\n")
table(["warps \\ W"] + [str(w) for w in WINS], [[n] + [f"{A(n, w):.1f}" for w in WINS] for n in WARPS])

print("### Window overhead vs W=1 at same warps: um2 (%)\n")
table(["warps \\ W"] + [str(w) for w in WINS if w > 1],
      [[n] + [f"{A(n, w) - A(n, 1):+.1f} ({100 * (A(n, w) / A(n, 1) - 1):+.1f}%)" for w in WINS if w > 1] for n in WARPS])

print("### Window overhead per warp: (A(N,W) - A(N,1)) / N, um2\n")
table(["warps \\ W"] + [str(w) for w in WINS if w > 1],
      [[n] + [f"{(A(n, w) - A(n, 1)) / n:.1f}" for w in WINS if w > 1] for n in WARPS])

print("### Adding warps vs adding a window (this boundary only)\n")
body = []
for i in range(len(WARPS) - 1):
    n, n2 = WARPS[i], WARPS[i + 1]
    dw = A(n2, 1) - A(n, 1)
    body.append([f"{n}->{n2}", f"{dw:+.1f}", f"{dw / (n2 - n):.1f}"] +
                [f"{A(n, w) - A(n, 1):+.1f}" for w in WINS if w > 1])
table(["warps N->2N (W=1)", "dA warps um2", "per added warp um2"] + [f"window W={w} at N" for w in WINS if w > 1], body)

print("### Fmax change vs W=1 (MHz, TT / SS)\n")
table(["warps \\ W"] + [str(w) for w in WINS if w > 1],
      [[n] + [f"{int(R[(n, w)]['fmax_tt_mhz']) - int(R[(n, 1)]['fmax_tt_mhz']):+d} / {int(R[(n, w)]['fmax_ss_mhz']) - int(R[(n, 1)]['fmax_ss_mhz']):+d}"
              for w in WINS if w > 1] for n in WARPS])
