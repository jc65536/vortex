#!/usr/bin/env python3
"""ASAP7 cost of the fetch early-unlock knob on the VX_scheduler + VX_fetch boundary.

Same Yosys/ABC + OpenSTA settings as docs/ooo_sweep/cost/cost_flow.py (frozen
`ooo cost experiment` package: TT mapping, ABC -D 1250 ps @ 800 MHz, BUFx4 driver,
5 fF load, flatten+share, nominal I/O STA sweep at TT/SS/FF). Differences: the top is
VX_frontend_cost_top (scheduler + fetch, interfaces flattened), the RTL is this
worktree's hw/rtl, and VX_CFG_FETCH_EARLY_UNLOCK enters as a -D override. No RTL
testbench (functional checks are the rtlsim runs).

  python3 frontend_cost.py design --warps 4 --unlock 2
  python3 frontend_cost.py collect     # -> frontend_cost.csv
"""
import argparse, csv, json, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WT = HERE.parents[3]
# Reuse cost_flow.py's helpers verbatim (run/sha/tool_env/find_rtl/synth/sta_sweep/
# parse_metrics) without running its CLI.
_cf_path = WT / "docs/ooo_sweep/cost/cost_flow.py"
_src = _cf_path.read_text()
_ns = {"__file__": str(_cf_path), "__name__": "cost_flow"}
exec(compile(_src[:_src.index("\nap = argparse")], str(_cf_path), "exec"), _ns)
cf = argparse.Namespace(**_ns)

TOP = "VX_frontend_cost_top"
BUILD = Path(os.environ.get("COST_BUILD", str(WT / "build_cost" / "frontend")))
RESULTS = HERE / "results"
RTL = ["VX_gpu_pkg.sv", "VX_scheduler.sv", "VX_fetch.sv", "VX_cta_dispatch.sv", "VX_bar_unit.sv",
       "VX_split_join.sv", "VX_uuid_gen.sv", "VX_pending_size.sv", "VX_priority_encoder.sv",
       "VX_elastic_buffer.sv", "VX_pipe_buffer.sv", "VX_pipe_register.sv", "VX_skid_buffer.sv",
       "VX_stream_buffer.sv", "VX_toggle_buffer.sv", "VX_fifo_queue.sv", "VX_dp_ram.sv", "VX_dp_ram_asic.v",
       "VX_lzc.sv", "VX_popcount.sv", "VX_ipdom_stack.sv", "VX_onehot_encoder.sv", "VX_scan.sv", "VX_find_first.sv", "VX_reduce_tree.sv",
       "VX_warp_ctl_if.sv", "VX_branch_ctl_if.sv", "VX_decode_sched_if.sv", "VX_issue_sched_if.sv",
       "VX_commit_sched_if.sv", "VX_kmu_bus_if.sv", "VX_schedule_if.sv", "VX_sched_csr_if.sv",
       "VX_gbar_bus_if.sv", "VX_fetch_if.sv", "VX_mem_bus_if.sv"]
EXTRA = [l.strip() for l in os.environ.get("EXTRA_RTL", "").split(",") if l.strip()]


def defines(warps, unlock):
    base = cf.CONFIG["hardware_defines_w1"]
    sub = {"-DVX_CFG_NUM_WARPS=4": f"-DVX_CFG_NUM_WARPS={warps}"}
    return [sub.get(f, f) for f in base] + [f"-DVX_CFG_FETCH_EARLY_UNLOCK={unlock}"]


def stage_common():
    common = BUILD / "_common"
    if (common / ".staged").exists():
        return common
    inc = common / "include"; inc.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, XLEN="32")
    cf.run(["python3", WT / "ci/gen_config.py", "--config", WT / "VX_config.toml", "--format", "verilog",
            "--output", inc / "VX_config.vh"], env=env)
    cf.run(["python3", WT / "ci/gen_config.py", "--config", WT / "VX_types.toml", "--format", "verilog",
            "--resolved", "--output", inc / "VX_types.vh"], env=env)
    for h in ("VX_define.vh", "VX_platform.vh", "VX_scope.vh"):
        shutil.copy2(WT / "hw/rtl" / h, inc / h)
    shutil.copytree(cf.ENV / "flow", common / "flow", dirs_exist_ok=True)
    shutil.copytree(cf.ENV / "technology/asap7/lib", common / "lib", dirs_exist_ok=True)
    (common / "sdc").mkdir(exist_ok=True)
    shutil.copy2(cf.ENV / "sdc/nominal.sdc", common / "sdc/nominal.sdc")
    (common / ".staged").write_text("ok\n")
    return common


def prepare(common, d, warps, unlock):
    pp = d / "preprocessed"
    if pp.exists(): shutil.rmtree(pp)
    pp.mkdir(parents=True)
    flags = defines(warps, unlock)
    paths = [cf.find_rtl(m) for m in RTL + EXTRA] + [HERE / f"{TOP}.sv"]
    with open(pp / "preprocess.log", "w") as diag:
        for src in paths:
            dst = pp / src.name
            with open(dst, "w") as out:
                subprocess.run([str(cf.TOOLS / "verilator/bin/verilator"), "-E", "-P", "-I" + str(common / "include"),
                                "-I" + str(WT / "hw/rtl"), *flags, str(src)], stdout=out, stderr=diag, check=True)
            dst.write_text(re.sub(r"\.(master|slave)\b", "", dst.read_text()))
    ir = pp / "project.v"
    files = sorted((pp / p.name for p in paths), key=lambda p: p.name)
    cf.run([cf.TOOLS / "sv2v/bin/sv2v", "--top=" + TOP, *files, "-w", ir], log=pp / "sv2v.log")
    (d / "inputs.json").write_text(json.dumps({"warps": warps, "unlock": unlock, "defines": flags,
                                               "ir_sha256": cf.sha(ir)}, indent=1))
    return ir


def design(a):
    _ns["TOP"] = TOP                   # cf.synth/sta_sweep/parse read the module-level TOP
    common = stage_common()
    d = BUILD / f"n{a.warps}_u{a.unlock}"
    ir = prepare(common, d, a.warps, a.unlock)
    cf.synth(common, d, ir, a.freq)
    cf.sta_sweep(common, d, a.freq, ["tt", "ss", "ff"])
    m = cf.parse_metrics(d, a.freq)
    m.update(warps=a.warps, unlock=a.unlock)
    out = RESULTS / d.name; out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(m, indent=1))
    shutil.copy2(d / "inputs.json", out / "inputs.json")
    for r in ("stat_lib.rpt", "sta.log"):
        p = d / f"f{a.freq}" / "reports" / r
        if p.exists(): shutil.copy2(p, out / r)
    print(json.dumps(m, indent=1))


def collect(a):
    rows = [json.loads(p.read_text()) for p in sorted(RESULTS.glob("*/metrics.json"))]
    keys = ["warps", "unlock"] + [k for k in rows[0] if k not in ("warps", "unlock")]
    with open(HERE / "frontend_cost.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore"); w.writeheader()
        for r in sorted(rows, key=lambda r: (r["warps"], r["unlock"])): w.writerow(r)
    print((HERE / "frontend_cost.csv").read_text())


p = argparse.ArgumentParser()
s = p.add_subparsers(dest="cmd", required=True)
x = s.add_parser("design"); x.add_argument("--warps", type=int, required=True)
x.add_argument("--unlock", type=int, required=True); x.add_argument("--freq", type=int, default=800)
s.add_parser("collect")
a = p.parse_args()
{"design": design, "collect": collect}[a.cmd](a)
