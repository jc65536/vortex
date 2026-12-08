#!/usr/bin/env python3
"""[docs/ooo_alt/area copy of docs/ooo_sweep/cost/cost_flow.py: RTL is read from THIS worktree; adds the
`window` command (standalone VX_issue_window synthesis, same flow settings, for area attribution).]

Parameterized (NUM_WARPS, ISSUE_WINDOW_SIZE) cost flow for the FIFO+scoreboard boundary.

Generalizes `ooo cost experiment/env setup/workflow.py` (which only builds the two
frozen designs w1/w4 at 4 warps) to any (warps, W).  Every frontend, mapping and STA
setting is taken from the frozen package unchanged; the differences are:

  * RTL comes from this worktree's `hw/rtl` (branch ooo-sweep) for every W, i.e. the
    same VX_scoreboard.sv for W=1 (original staging path) and W>1 (VX_issue_window).
  * Config headers are regenerated with ci/gen_config.py exactly as ./configure does
    (VX_config.vh unresolved, VX_types.vh --resolved with XLEN=32) and checked to be
    byte-identical to the frozen package headers.  The headers are configuration-free
    (`ifndef defaults), so NUM_WARPS/W enter only through -D overrides, which are the
    package's `hardware_defines_w1` with NUM_WARPS and ISSUE_WINDOW_SIZE substituted.
  * The frozen sv2v identifier-renaming tables and IR-hash locks are NOT applied (they
    describe only the two recorded designs).

Run inside the vortex-dev container (tools under /opt/vortex-tools):

  python3 cost_flow.py design --warps 4 --window 4 [--freq 800] [--steps synth,sta,test]
  python3 cost_flow.py collect          # -> cost_matrix.csv

Scratch/build output goes to <worktree>/build_cost/sweep/n<N>_w<W>/; per-design
reports (no netlists) are copied to docs/ooo_sweep/cost/results/n<N>_w<W>/.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
WT = HERE.parents[2]                                    # worktree root
PKG = WT / "ooo cost experiment"                        # frozen package (read only)
ENV = PKG / "env setup"
CONFIG = json.loads((ENV / "experiment.json").read_text())
TOP = CONFIG["top"]
TOOLS = Path(os.environ.get("TOOLDIR", "/opt/vortex-tools"))
BUILD = Path(os.environ.get("COST_BUILD", str(WT / "build_cost" / "sweep")))
RESULTS = HERE / "results"
assert not any(c.isspace() for c in str(BUILD))

# RTL file locations in this worktree for every module the frozen package loads.
EXTRA_RTL = {"VX_dp_ram_asic.v": WT / "hw/syn/libs/no_mem/VX_dp_ram_asic.v"}
DESIGN_RTL = ["VX_scoreboard.sv", "VX_issue_window.sv"]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def run(args, log=None, cwd=None, env=None):
    args = list(map(str, args))
    if log:
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        with open(log, "w") as out:
            subprocess.run(args, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT, check=True)
    else:
        subprocess.run(args, cwd=cwd, env=env, check=True)


def tool_env():
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = str(ENV / "runtime/tcl/lib") + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    env["TCL_LIBRARY"] = str(ENV / "runtime/tcl/tcl8.6")
    env["YOSYS"] = str(TOOLS / "yosys/bin/yosys")
    env["STA"] = str(TOOLS / "sta/bin/sta")
    return env


RTL_OVERRIDE = {}


def find_rtl(name):
    if name in RTL_OVERRIDE:
        return RTL_OVERRIDE[name]
    if name in EXTRA_RTL:
        return EXTRA_RTL[name]
    hits = sorted((WT / "hw/rtl").rglob(name))
    assert len(hits) == 1, (name, hits)
    return hits[0]


def defines(warps, window, resolved=False):
    base = CONFIG["resolved_defines_w1" if resolved else "hardware_defines_w1"]
    sub = {"-DVX_CFG_NUM_WARPS=4": f"-DVX_CFG_NUM_WARPS={warps}",
           "-DVX_CFG_ISSUE_WINDOW_SIZE=1": f"-DVX_CFG_ISSUE_WINDOW_SIZE={window}"}
    out = [sub.get(f, f) for f in base]
    assert out.count(f"-DVX_CFG_NUM_WARPS={warps}") >= 1 and f"-DVX_CFG_ISSUE_WIDTH=1" in out
    return out


def stage_common():
    """Shared, design-independent inputs: headers, flow scripts, libraries."""
    common = BUILD / "_common"
    if (common / ".staged").exists():      # staged once; concurrent design runs only read it
        return common
    inc = common / "include"
    inc.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, XLEN="32")
    run(["python3", WT / "ci/gen_config.py", "--config", WT / "VX_config.toml", "--format", "verilog",
         "--output", inc / "VX_config.vh"], env=env)
    run(["python3", WT / "ci/gen_config.py", "--config", WT / "VX_types.toml", "--format", "verilog",
         "--resolved", "--output", inc / "VX_types.vh"], env=env)
    for h in ("VX_define.vh", "VX_platform.vh", "VX_scope.vh"):
        shutil.copy2(WT / "hw/rtl" / h, inc / h)
    for h in inc.iterdir():
        assert sha(h) == sha(PKG / "source/include" / h.name), f"header differs from frozen package: {h.name}"
    for sub in ("flow",):
        shutil.copytree(ENV / sub, common / sub, dirs_exist_ok=True)
    shutil.copytree(ENV / "technology/asap7/lib", common / "lib", dirs_exist_ok=True)
    (common / "sdc").mkdir(exist_ok=True)
    shutil.copy2(ENV / "sdc/nominal.sdc", common / "sdc/nominal.sdc")
    shutil.copy2(PKG / "source/top/VX_fifo_scoreboard_cost_top.sv", common / "VX_fifo_scoreboard_cost_top.sv")
    shutil.copy2(PKG / "source/testbench/fifo_scoreboard_tb.sv", common / "fifo_scoreboard_tb.sv")
    (common / ".staged").write_text("ok\n")
    return common


def prepare(common, d, warps, window):
    pp = d / "preprocessed"
    if pp.exists():
        shutil.rmtree(pp)
    pp.mkdir(parents=True)
    flags = defines(warps, window)
    paths = [find_rtl(m) for m in CONFIG["common_modules"]] + [find_rtl(m) for m in DESIGN_RTL]
    paths.append(common / "VX_fifo_scoreboard_cost_top.sv")
    manifest = {}
    with open(pp / "preprocess.log", "w") as diag:
        for src in paths:
            dst = pp / src.name
            with open(dst, "w") as out:
                subprocess.run([str(TOOLS / "verilator/bin/verilator"), "-E", "-P", "-I" + str(common / "include"), *flags, str(src)],
                               stdout=out, stderr=diag, check=True)
            dst.write_text(re.sub(r"\.(master|slave)\b", "", dst.read_text()))
            manifest[str(src.relative_to(WT)) if WT in src.parents else src.name] = sha(src)
    ir = pp / "project.v"
    files = sorted((pp / p.name for p in paths), key=lambda p: p.name)
    run([TOOLS / "sv2v/bin/sv2v", "--top=" + TOP, *files, "-w", ir], log=pp / "sv2v.log")
    (d / "inputs.json").write_text(json.dumps({"warps": warps, "window": window, "defines": flags,
                                               "rtl_sha256": manifest, "ir_sha256": sha(ir)}, indent=1))
    return ir


def synth(common, d, ir, freq):
    run_dir = d / f"f{freq}"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    shutil.copy2(ir, run_dir / "project.v")
    (run_dir / "sources.txt").write_text(str(run_dir / "project.v") + "\n")
    env = tool_env()
    # Identical to workflow.py synth().
    env.update(TOP=TOP, SRC_FILE=str(run_dir / "sources.txt"), CLOCK_FREQ=str(freq), DELAY_UNC="0.02", DELAY_IO="0.05",
               LIB_TGT=str(common / "lib/asap7_rvt_tt.lib"), ABC_DRIVER_CELL="BUFx4_ASAP7_75t_R", ABC_LOAD="5.0",
               DFF_DONT_USE="*DFFHQx4* *DFFLQx4*", YOSYS_FLATTEN="1", YOSYS_SHARE="1", RUN_SYNTH="1", RUN_MAP="1",
               RUN_STA="1", PDK="asap7", BB_MODULES="VX_dp_ram_asic,VX_sp_ram_asic", SDC_FILE=str(common / "sdc/nominal.sdc"))
    run(["bash", common / "flow/run_synth.sh"], log=run_dir / "synthesis.log", cwd=run_dir, env=env)
    run(["python3", common / "flow/synth_summary.py", "--reports", run_dir / "reports", "--top", TOP, "--clock-mhz", freq], cwd=run_dir)
    env.update(NETLIST=str(run_dir / "out" / f"{TOP}_mapped.v"), SDC_FILE=str(run_dir / "out" / f"{TOP}.resolved.sdc"),
               RPT_DIR=str(run_dir / "reports"))
    run([env["STA"], "-exit", common / "flow/check_timing.tcl"], log=run_dir / "check_timing.log", env=env)
    assert not (run_dir / "reports/check_setup.rpt").read_text().strip()
    for name in ("reports/sta.log", "check_timing.log"):
        assert not re.search(r"^Error", (run_dir / name).read_text(errors="replace"), re.M), name
    return run_dir


def sta_sweep(common, d, freq, corners):
    """workflow.py sweep(), nominal I/O profile only, on the `freq` netlist."""
    net = d / f"f{freq}" / "out" / f"{TOP}_mapped.v"
    for corner in corners:
        out = d / "sweep" / corner
        if out.exists():
            shutil.rmtree(out)
        env = tool_env()
        env.update(ROOT=str(PKG), TOP=TOP, VARIANT=d.name, CORNER=corner, NETLIST=str(net),
                   LIB_TGT=str(common / f"lib/asap7_rvt_{corner}.lib"), RPT_DIR=str(out),
                   SDC_DIR=str(d / "sweep_sdc" / corner), PROFILES="{nominal 0.02 5.0}")
        for k in ("UNCERTAINTY_NS", "TEST_FREQUENCIES"):
            env.pop(k, None)
        log = d / "sweep" / f"{corner}.log"
        run([env["STA"], "-exit", common / "flow/sweep.tcl"], log=log, env=env)
        run(["python3", common / "flow/verify_sta.py", log, out, "1"])


def rtl_test(common, d, warps, window):
    pp = d / "preprocessed"
    build = d / "tb_build"
    if build.exists():
        shutil.rmtree(build)
    files = [pp / "VX_gpu_pkg.sv"] + [p for p in sorted(pp.iterdir())
                                       if p.suffix in (".v", ".sv") and p.name not in ("VX_gpu_pkg.sv", "project.v")]
    cap = 4 + window
    args = [TOOLS / "verilator/bin/verilator", "--binary", "--timing", "-j", "2", "-CFLAGS", "-O0",
            "--top-module", "fifo_scoreboard_tb", "--Mdir", build, "-Wno-fatal", "-Wno-SPECIFYIGN",
            f"-DEXPECT_OOO={int(window > 1)}", f"-DTOTAL_CAPACITY={cap}", *files, common / "fifo_scoreboard_tb.sv"]
    run(args, log=d / "tb_build.log")
    log = d / "tb_rtl.log"
    rc = subprocess.run([str(build / "Vfifo_scoreboard_tb")], stdout=open(log, "w"), stderr=subprocess.STDOUT).returncode
    text = log.read_text()
    passed = text.count("PASS case=")
    ok = rc == 0 and passed == 9 and "ALL PASS" in text and f"capacity={cap} extra_backpressured=1" in text
    shutil.rmtree(build, ignore_errors=True)
    return {"rc": rc, "cases_passed": passed, "all_pass": ok}


def parse_metrics(d, freq):
    rep = d / f"f{freq}" / "reports"
    stat = (rep / "stat_lib.rpt").read_text()
    summ = list(csv.DictReader(open(d / f"f{freq}" / "synth_summary.csv")))[0]
    # Cell list of the top module (flattened design -> one module block).
    ff = sum(int(m[1]) for m in re.finditer(r"^\s*(\d+)\s+\S+\s+(\S*(?:DFF|DHL|DLL)\S*)\s*$", stat, re.M))
    m = {"cell_area_um2": float(summ["cell_area_um2"]), "seq_area_um2": float(summ["seq_area_um2"]),
         "cell_count": int(summ["cell_count"]), "ff_count": ff,
         "netlist_sha256": sha(d / f"f{freq}" / "out" / f"{TOP}_mapped.v")}
    ws = re.search(r"worst slack max\s+([-+0-9.eE]+)", (rep / "worst_slack.rpt").read_text())
    m["synth_report_setup_slack_ns"] = float(ws[1]) if ws else None
    for corner in ("tt", "ss", "ff"):
        sw = d / "sweep" / corner
        if not (sw / "boundaries.csv").exists():
            continue
        b = list(csv.DictReader(open(sw / "boundaries.csv")))[0]
        m[f"fmax_{corner}_mhz"] = int(b["highest_passing_mhz"])
        m[f"ffail_{corner}_mhz"] = int(b["next_failing_mhz"])
        pts = {int(p["frequency_mhz"]): p for p in csv.DictReader(open(sw / "points.csv"))}
        if freq in pts:
            m[f"{corner}_setup_slack_{freq}_ns"] = float(pts[freq]["setup_slack_ns"])
            m[f"{corner}_hold_slack_{freq}_ns"] = float(pts[freq]["hold_slack_ns"])
            m[f"{corner}_elec_viol_{freq}"] = int(pts[freq]["electrical_violations"])
    return m


def export(d, freq):
    dst = RESULTS / d.name
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for f in ("stat_lib.rpt", "worst_slack.rpt", "setup.rpt", "hold.rpt", "setup_top10.rpt", "register_paths.rpt", "wns.rpt", "tns.rpt"):
        p = d / f"f{freq}" / "reports" / f
        if p.exists():
            shutil.copy2(p, dst / f)
    shutil.copy2(d / f"f{freq}" / "synth_summary.csv", dst / "synth_summary.csv")
    shutil.copy2(d / "inputs.json", dst / "inputs.json")
    for corner in ("tt", "ss", "ff"):
        sw = d / "sweep" / corner
        if sw.exists():
            (dst / "sweep" / corner).mkdir(parents=True, exist_ok=True)
            for f in ("points.csv", "boundaries.csv"):
                shutil.copy2(sw / f, dst / "sweep" / corner / f)
    for f in ("metrics.json", "tb_rtl.log"):
        if (d / f).exists():
            shutil.copy2(d / f, dst / f)


def design(args):
    common = stage_common()
    if args.rtl:   # variant VX_issue_window.sv (diagnostics); results go to results/<tag>_n<N>_w<W>
        RTL_OVERRIDE["VX_issue_window.sv"] = Path(args.rtl).resolve() / "VX_issue_window.sv"
    d = BUILD / f"{args.tag + '_' if args.tag else ''}n{args.warps}_w{args.window}"
    d.mkdir(parents=True, exist_ok=True)
    steps = set(args.steps.split(","))
    ir = d / "preprocessed" / "project.v"
    if "prepare" in steps or "synth" in steps or "test" in steps or not ir.exists():
        ir = prepare(common, d, args.warps, args.window)
        print(f"[{d.name}] prepared IR sha256={sha(ir)[:16]}", flush=True)
    if "synth" in steps:
        synth(common, d, ir, args.freq)
        print(f"[{d.name}] synthesized at {args.freq} MHz", flush=True)
    if "sta" in steps:
        sta_sweep(common, d, args.freq, args.corners.split(","))
        print(f"[{d.name}] STA sweep done", flush=True)
    m = parse_metrics(d, args.freq) if (d / f"f{args.freq}" / "reports/stat_lib.rpt").exists() else {}
    old = json.loads((d / "metrics.json").read_text()) if (d / "metrics.json").exists() else {}
    old.update(m)
    old.update(warps=args.warps, window=args.window, freq_mhz=args.freq)
    if "test" in steps:
        old["rtl_test"] = rtl_test(common, d, args.warps, args.window)
        print(f"[{d.name}] RTL test: {old['rtl_test']}", flush=True)
    (d / "metrics.json").write_text(json.dumps(old, indent=1))
    export(d, args.freq)
    print(json.dumps(old, indent=1), flush=True)


COLS = ["warps", "window", "cell_area_um2", "seq_area_um2", "comb_area_um2", "cell_count", "ff_count",
        "tt_setup_slack_800_ns", "tt_hold_slack_800_ns", "fmax_tt_mhz", "fmax_ss_mhz", "fmax_ff_mhz",
        "ss_setup_slack_800_ns", "ss_hold_slack_800_ns", "tt_elec_viol_800", "ss_elec_viol_800",
        "rtl_test_pass", "netlist_sha256"]


def collect(args):
    rows = []
    for mf in sorted(RESULTS.glob("n*_w*/metrics.json")):   # tagged variants are not in the matrix
        m = json.loads(mf.read_text())
        r = {k: m.get(k) for k in COLS}
        r["comb_area_um2"] = round(m["cell_area_um2"] - m["seq_area_um2"], 3)
        r["rtl_test_pass"] = m.get("rtl_test", {}).get("all_pass")
        rows.append(r)
    rows.sort(key=lambda r: (r["warps"], r["window"]))
    with open(HERE / "cost_matrix.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {HERE / 'cost_matrix.csv'}")


WIN_TOP = "VX_issue_window_cost_top"
WIN_MODULES = ["VX_gpu_pkg.sv", "VX_ibuffer_if.sv", "VX_issue_window.sv"]


def window(args):
    """Standalone VX_issue_window (flat-port wrapper), identical mapping settings.
    --rtl DIR overrides VX_issue_window.sv with DIR/VX_issue_window.sv (ablation variants)."""
    common = stage_common()
    d = BUILD / "window" / f"{args.tag}_n{args.warps}_w{args.window}"
    pp = d / "preprocessed"
    if d.exists():
        shutil.rmtree(d)
    pp.mkdir(parents=True)
    flags = defines(args.warps, args.window) + (["-DWIN_BASELINE"] if args.baseline else [])
    paths = [find_rtl(m) for m in WIN_MODULES]
    if args.rtl:
        paths[-1] = Path(args.rtl).resolve() / "VX_issue_window.sv"
    paths.append(HERE / "standalone" / f"{WIN_TOP}.sv")
    with open(pp / "preprocess.log", "w") as diag:
        for src in paths:
            dst = pp / src.name
            with open(dst, "w") as out:
                subprocess.run([str(TOOLS / "verilator/bin/verilator"), "-E", "-P", "-I" + str(common / "include"), *flags, str(src)],
                               stdout=out, stderr=diag, check=True)
            dst.write_text(re.sub(r"\.(master|slave)\b", "", dst.read_text()))
    ir = pp / "project.v"
    run([TOOLS / "sv2v/bin/sv2v", "--top=" + WIN_TOP, *sorted(pp / p.name for p in paths), "-w", ir], log=pp / "sv2v.log")
    run_dir = d / "f800"
    run_dir.mkdir()
    shutil.copy2(ir, run_dir / "project.v")
    (run_dir / "sources.txt").write_text(str(run_dir / "project.v") + "\n")
    env = tool_env()
    env.update(TOP=WIN_TOP, SRC_FILE=str(run_dir / "sources.txt"), CLOCK_FREQ="800", DELAY_UNC="0.02", DELAY_IO="0.05",
               LIB_TGT=str(common / "lib/asap7_rvt_tt.lib"), ABC_DRIVER_CELL="BUFx4_ASAP7_75t_R", ABC_LOAD="5.0",
               DFF_DONT_USE="*DFFHQx4* *DFFLQx4*", YOSYS_FLATTEN="1", YOSYS_SHARE="1", RUN_SYNTH="1", RUN_MAP="1",
               RUN_STA="1", PDK="asap7", SDC_FILE=str(common / "sdc/nominal.sdc"))
    run(["bash", common / "flow/run_synth.sh"], log=run_dir / "synthesis.log", cwd=run_dir, env=env)
    run(["python3", common / "flow/synth_summary.py", "--reports", run_dir / "reports", "--top", WIN_TOP, "--clock-mhz", "800"], cwd=run_dir)
    summ = list(csv.DictReader(open(run_dir / "synth_summary.csv")))[0]
    stat = (run_dir / "reports/stat_lib.rpt").read_text()
    ff = sum(int(m[1]) for m in re.finditer(r"^\s*(\d+)\s+\S+\s+(\S*(?:DFF|DHL|DLL)\S*)\s*$", stat, re.M))
    row = {"tag": args.tag, "warps": args.warps, "window": args.window, "area_um2": float(summ["cell_area_um2"]),
           "seq_um2": float(summ["seq_area_um2"]), "cells": int(summ["cell_count"]), "ffs": ff}
    print(json.dumps(row), flush=True)
    out = HERE / "standalone_runs.csv"
    new = not out.exists()
    with open(out, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


ap = argparse.ArgumentParser()
sub = ap.add_subparsers(dest="cmd", required=True)
p = sub.add_parser("design")
p.add_argument("--warps", type=int, required=True)
p.add_argument("--window", type=int, required=True)
p.add_argument("--freq", type=int, default=800)
p.add_argument("--steps", default="synth,sta,test")
p.add_argument("--corners", default="tt,ss,ff")
p.add_argument("--rtl", default=None, help="dir with a variant VX_issue_window.sv")
p.add_argument("--tag", default="")
p = sub.add_parser("window")
p.add_argument("--warps", type=int, default=4)
p.add_argument("--window", type=int, required=True)
p.add_argument("--tag", default="base")
p.add_argument("--rtl", default=None)
p.add_argument("--baseline", action="store_true", help="--rtl is a baseline-interface window (no wb_rel ports)")
sub.add_parser("collect")
sub.add_parser("stage")
a = ap.parse_args()
{"design": design, "collect": collect, "window": window, "stage": lambda a: print(stage_common())}[a.cmd](a)
