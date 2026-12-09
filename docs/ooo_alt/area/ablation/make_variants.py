#!/usr/bin/env python3
"""Area-attribution ablations of hw/rtl/core/VX_issue_window.sv (NOT functional designs).

Each variant removes one part of the window so the standalone synthesis delta
attributes area to that part.  Usage: make_variants.py <src.sv> <out_root>
"""
import sys
from pathlib import Path

src = Path(sys.argv[1]).read_text()
root = Path(sys.argv[2])

# Fields the window logic never reads (pure payload, only passed to issue).
PASSIVE = ["uuid", "cta_id", "tmask", "PC", "op_args", "bytesel"]
mask_assign = "\n".join(f"        data_r[j].{f} <= '0;" for f in PASSIVE)


def sub(s, old, new, count=1):
    assert s.count(old) >= 1, old
    return s.replace(old, new, count)


V = {}
# 1. passive payload not stored (flops + shift muxes + output mux for 68 bits)
V["nopass"] = sub(src, "            data_r[j] <= nxt_data[fire][j];\n",
                  "            data_r[j] <= nxt_data[fire][j];\n" + mask_assign.replace("        ", "            ") + "\n")
# 2. passive payload stored and shifted, but output read from slot 0 (removes its sel output mux)
V["pass_out0"] = sub(src, "    assign staging_if.data  = data_r[sel];",
                     "    always @(*) begin\n        staging_if.data = data_r[sel];\n" +
                     "\n".join(f"        staging_if.data.{f} = data_r[0].{f};" for f in PASSIVE) + "\n    end")
# 3. no register/xreg busy reduction (regs_mask decode + AND/OR with wb_inuse)
V["nobusy"] = sub(sub(src, "assign busy_c[i] = (|", "assign busy_c[i] = 1'b0 && (|"), "wire busy_in = (|", "wire busy_in = 1'b0 && (|")
# 4. no inter-entry dependency matrix (rw/war comparators, flops, shifting, rsv)
V["nodep"] = sub(sub(src, "assign rw_in[i]  = (", "assign rw_in[i]  = 1'b0 && ("), "assign war_in[i] = (", "assign war_in[i] = 1'b0 && (")
# 5. no class blocking / fu_goingfull (ser, lsu, gf)
s = src
for a, b in [("assign gf_c[i]   = ", "assign gf_c[i]   = 1'b0 && "), ("assign ser_c[i]  = ", "assign ser_c[i]  = 1'b0 && "),
             ("assign lsu_c[i]  = ", "assign lsu_c[i]  = 1'b0 && "), ("wire gf_in   = ", "wire gf_in   = 1'b0 && "),
             ("wire ser_in  = ", "wire ser_in  = 1'b0 && "), ("wire lsu_in  = ", "wire lsu_in  = 1'b0 && ")]:
    s = sub(s, a, b)
V["nocls"] = s
# 6. all hazard terms off (busy + dep + cls): residual = queue control + ready flops + select
s = V["nocls"]
for a, b in [("assign busy_c[i] = (|", "assign busy_c[i] = 1'b0 && (|"), ("wire busy_in = (|", "wire busy_in = 1'b0 && (|"),
             ("assign rw_in[i]  = (", "assign rw_in[i]  = 1'b0 && ("), ("assign war_in[i] = (", "assign war_in[i] = 1'b0 && (")]:
    s = sub(s, a, b)
V["nohaz"] = s
# 7. nohaz + nopass: only control payload (40 b) + queue
V["nohaz_nopass"] = sub(s, "            data_r[j] <= nxt_data[fire][j];\n",
                        "            data_r[j] <= nxt_data[fire][j];\n" + mask_assign.replace("        ", "            ") + "\n")

for name, text in V.items():
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "VX_issue_window.sv").write_text(text)
    print(d)
