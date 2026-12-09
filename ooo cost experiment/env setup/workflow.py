import argparse
import concurrent.futures
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "env setup"
SOURCE = ROOT / "source"
RESULTS = ROOT / "results"
CONFIG = json.loads((ENV / "experiment.json").read_text(encoding="utf-8"))
TOP = CONFIG["top"]
VARIANTS = ("w1", "w4")
TOOLS = Path(os.environ.get("TOOLDIR", str(Path.home() / "tools")))
SCRATCH = Path(os.environ.get("SCRATCH", str(Path.home() / ".cache/ooo_cost_experiment")))
assert not any(c.isspace() for c in str(SCRATCH)), "Use a scratch path without whitespace; the experiment folder itself may contain spaces."

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))

def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.is_file() or sha(source) != sha(destination):
        shutil.copy2(source, destination)

def copy_tree(source, destination):
    for file in source.rglob("*"):
        if file.is_file():
            copy(file, destination / file.relative_to(source))

def command(args, log=None, cwd=None, env=None):
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("w", encoding="utf-8") as output:
            subprocess.run(list(map(str, args)), cwd=cwd, env=env, stdout=output, stderr=subprocess.STDOUT, check=True)
    else:
        subprocess.run(list(map(str, args)), cwd=cwd, env=env, check=True)

def verify(full=False):
    protected = read_json(ENV / "protected_files.json")
    for relative, record in protected.items():
        assert sha(ROOT / relative) == record["sha256"], f"Source/library changed: {relative}"
    for variant in VARIANTS:
        expected = read_json(ENV / "expected_results.json")[variant]
        assert sha(RESULTS / "netlist" / f"{variant}.v") == expected["netlist_sha256"]
    if full:
        for relative, expected in read_json(ENV / "recorded_results.json").items():
            assert sha(ROOT / relative) == expected, f"Recorded result changed: {relative}"
        for row in read_csv(ENV / "sdc/recorded/index.csv"):
            assert sha(ROOT / row["path"]) == row["sha256"], f"Recorded SDC changed: {row['path']}"
    print(f"Verified {len(protected)} source/library files and both reference netlists" + ("; raw reports verified." if full else "."), flush=True)

def stage_tools():
    copy_tree(SOURCE, SCRATCH / "source")
    copy_tree(ENV / "flow", SCRATCH / "flow")
    copy_tree(ENV / "technology/asap7/lib", SCRATCH / "lib")
    copy_tree(ENV / "technology/asap7/verilog", SCRATCH / "verilog")
    for name in ("nominal.sdc", "sweep.sdc"):
        copy(ENV / "sdc" / name, SCRATCH / "sdc" / name)

def prepare(variant):
    pp = SCRATCH / "preprocessed" / variant
    pp.mkdir(parents=True, exist_ok=True)
    flags = [f.replace("-DVX_CFG_ISSUE_WINDOW_SIZE=1", "-DVX_CFG_ISSUE_WINDOW_SIZE=4") if variant == "w4" else f for f in CONFIG["resolved_defines_w1"]]
    hardware_flags = [f.replace("-DVX_CFG_ISSUE_WINDOW_SIZE=1", "-DVX_CFG_ISSUE_WINDOW_SIZE=4") if variant == "w4" else f for f in CONFIG["hardware_defines_w1"]]
    paths = sorted((SCRATCH / "source/common").glob("*.sv")) + sorted((SCRATCH / "source/common").glob("*.v"))
    paths += sorted((SCRATCH / "source" / variant).glob("*.sv"))
    paths += sorted((SCRATCH / "source/top").glob("*.sv"))
    include = "-I" + str(SCRATCH / "source/include")
    log = pp / "preprocess.log"
    with log.open("w", encoding="utf-8") as diagnostics:
        for source in paths:
            # The historical shared/head source cache used the user overrides;
            # the separately preprocessed baseline used the full resolved list.
            source_flags = flags if source.parent.name == "w1" else hardware_flags
            with (pp / source.name).open("w", encoding="utf-8") as output:
                subprocess.run([str(TOOLS / "verilator/bin/verilator"), "-E", "-P", include, *source_flags, str(source)],
                               stdout=output, stderr=diagnostics, check=True)
            # Same frontend-only compatibility step as upstream gen_sources.sh.
            destination = pp / source.name
            destination.write_text(re.sub(r"\.(master|slave)\b", "", destination.read_text()), encoding="utf-8")
    ir = pp / "project.v"
    files = [pp / source.name for source in sorted(paths, key=lambda p: p.name)]
    command([TOOLS / "sv2v/bin/sv2v", "--top=" + TOP, *files, "-w", ir], log=pp / "sv2v.log")
    copy(ir, pp / "project.raw.v")
    # Alpha-renaming only: retain the historical temporary names so pruning
    # unrelated frontend modules does not change mapper tie-breaking.
    naming = read_json(ENV / "frontend_names" / f"{variant}.json")
    text = ir.read_text()
    identifiers = naming["generated_to_recorded_identifiers"]
    assert all(re.fullmatch(r"_(?:gv_|param_|bbase_)[A-Za-z0-9_$]+", name)
               for pair in identifiers.items() for name in pair)
    text = re.sub(r"\b[A-Za-z_$][A-Za-z0-9_$]*\b", lambda m: identifiers.get(m[0], m[0]), text)
    ir.write_text(text, encoding="utf-8")
    assert sha(ir) == naming["expected_ir_sha256"], f"Unexpected {variant} frontend output; use the recorded tools/configuration."
    print(f"Prepared {variant} from {len(paths)} original HDL files.", flush=True)
    return ir

def synth(variant, frequency, output, ir):
    run = SCRATCH / "synth" / variant / f"f{frequency}"
    run.mkdir(parents=True, exist_ok=True)
    copy(ir, run / "project.v")
    (run / "sources.txt").write_text(str(run / "project.v") + "\n", encoding="utf-8")
    env = dict(os.environ)
    env.update(TOP=TOP, SRC_FILE=str(run / "sources.txt"), CLOCK_FREQ=str(frequency), DELAY_UNC="0.02", DELAY_IO="0.05",
               LIB_TGT=str(SCRATCH / "lib/asap7_rvt_tt.lib"), ABC_DRIVER_CELL="BUFx4_ASAP7_75t_R", ABC_LOAD="5.0",
               DFF_DONT_USE="*DFFHQx4* *DFFLQx4*", YOSYS_FLATTEN="1", YOSYS_SHARE="1", RUN_SYNTH="1", RUN_MAP="1",
               RUN_STA="1", PDK="asap7", BB_MODULES="VX_dp_ram_asic,VX_sp_ram_asic", SDC_FILE=str(SCRATCH / "sdc/nominal.sdc"))
    command(["bash", SCRATCH / "flow/run_synth.sh"], log=run / "synthesis.log", cwd=run, env=env)
    command(["python3", SCRATCH / "flow/synth_summary.py", "--reports", run / "reports", "--top", TOP, "--clock-mhz", frequency], cwd=run)
    env.update(NETLIST=str(run / "out" / f"{TOP}_mapped.v"), SDC_FILE=str(run / "out" / f"{TOP}.resolved.sdc"), RPT_DIR=str(run / "reports"))
    command([env["STA"], "-exit", SCRATCH / "flow/check_timing.tcl"], log=run / "check_timing.log", env=env)
    assert not (run / "reports/check_setup.rpt").read_text().strip()
    for name in ("reports/sta.log", "check_timing.log"):
        assert not re.search(r"^Error", (run / name).read_text(errors="replace"), re.M), name
    target = output / "synthesis" / variant / f"f{frequency}"
    copy_tree(run / "reports", target / "qor")
    copy(run / "synthesis.log", target / "qor/synthesis.log")
    copy(run / "check_timing.log", target / "qor/check_timing.log")
    copy(run / "synth_summary.csv", target / "qor/synth_summary.csv")
    net = run / "out" / f"{TOP}_mapped.v"
    copy(net, target / "netlist.v")
    for file in (run / "out").iterdir():
        if file.suffix in (".ys", ".script", ".constr"):
            copy(file, ENV / "generated" / variant / f"f{frequency}" / file.name)
        elif file.suffix == ".sdc":
            copy(file, ENV / "sdc/generated/synthesis" / variant / f"f{frequency}.sdc")
    expected = read_json(ENV / "expected_results.json")[variant]
    same = sha(net) == expected["netlist_sha256"]
    print(f"SYNTH {variant} {frequency} MHz: identical to recorded 800 MHz netlist={same}", flush=True)
    return {"variant": variant, "frequency_mhz": frequency, "netlist_sha256": sha(net), "matches_recorded_netlist": same}

def test(variant, kind, output):
    build = SCRATCH / "tests" / f"{kind}_{variant}"
    build.mkdir(parents=True, exist_ok=True)
    pp = SCRATCH / "preprocessed" / variant
    files = [pp / "VX_gpu_pkg.sv"]
    if kind == "gate":
        files += [SCRATCH / "verilog/asap7_rvt_cells.v", RESULTS / "netlist" / f"{variant}.v"]
    else:
        files += [p for p in sorted(pp.iterdir()) if p.suffix in (".v", ".sv") and p.name not in ("VX_gpu_pkg.sv", "project.v", "project.raw.v")]
    # Mirror reference netlists into the space-free scratch directory as well.
    if kind == "gate":
        copy(files[-1], SCRATCH / "netlist" / f"{variant}.v")
        files[-1] = SCRATCH / "netlist" / f"{variant}.v"
    args = [TOOLS / "verilator/bin/verilator", "--binary", "--timing", "-j", "2", "-CFLAGS", "-O0",
            "--top-module", "fifo_scoreboard_tb", "--Mdir", build, "-Wno-fatal", "-Wno-SPECIFYIGN",
            f"-DEXPECT_OOO={int(variant == 'w4')}", f"-DTOTAL_CAPACITY={5 if variant == 'w1' else 8}",
            *files, SCRATCH / "source/testbench/fifo_scoreboard_tb.sv"]
    command(args, log=output / "functional" / f"{kind}_{variant}_build.log")
    log = output / "functional" / f"{kind}_{variant}.log"
    command([build / "Vfifo_scoreboard_tb"], log=log)
    text = log.read_text()
    assert text.count("PASS case=") == 9 and "ALL PASS" in text, log
    assert f"capacity={5 if variant == 'w1' else 8} extra_backpressured=1" in text
    print(f"TEST {kind} {variant}: 9 cases passed.", flush=True)
    return {"variant": variant, "kind": kind, "cases_passed": 9}

def sweep(variant, output, quick=False, controls=False):
    summaries = []
    label = "hold_controls" if controls else ("quick_sta" if quick else "sweep")
    for corner in ("tt", "ss", "ff"):
        run = SCRATCH / label / variant / corner
        env = dict(os.environ)
        env.update(ROOT=str(ROOT), TOP=TOP, VARIANT=variant, CORNER=corner,
                   NETLIST=str(RESULTS / "netlist" / f"{variant}.v"), LIB_TGT=str(SCRATCH / f"lib/asap7_rvt_{corner}.lib"),
                   RPT_DIR=str(run), SDC_DIR=str(ENV / "sdc/generated" / label / variant / corner))
        for key in ("PROFILES", "UNCERTAINTY_NS", "TEST_FREQUENCIES"):
            env.pop(key, None)
        if quick:
            env["TEST_FREQUENCIES"] = "800"
        if controls:
            env.update(TEST_FREQUENCIES="400", UNCERTAINTY_NS="0.025", PROFILES="{nominal 0.02 5.0}")
        log = output / "logs" / f"{label}_{variant}_{corner}.log"
        command([env["STA"], "-exit", SCRATCH / "flow/sweep.tcl"], log=log, env=env)
        args = ["python3", ENV / "flow/verify_sta.py", log, run]
        if not (quick or controls):
            args.append("3")
        command(args)
        actual = read_csv(run / "points.csv")
        if quick or controls:
            prior = {p["profile"]: p for p in read_csv(RESULTS / ("hold_controls" if controls else "sweep") / variant / corner / "points.csv") if p["frequency_mhz"] == ("400" if controls else "800")}
            assert len(actual) == (1 if controls else 3)
            for point in actual:
                for key in ("setup_slack_ns", "hold_slack_ns"):
                    assert abs(float(point[key]) - float(prior[point["profile"]][key])) < 1e-6
                assert point["electrical_violations"] == prior[point["profile"]]["electrical_violations"]
        copy_tree(run, output / label / variant / corner)
        summaries.append({"variant": variant, "corner": corner, "points": len(actual), "matches_recorded": quick or controls})
        print(f"STA {variant} {corner}: {len(actual)} points checked.", flush=True)
    return summaries

def parallel(function, jobs):
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        return [future.result() for future in [pool.submit(function, *job) for job in jobs]]

parser = argparse.ArgumentParser(description="Original W=1 FIFO versus unmodified teammate W=4 OoO cost experiment")
parser.add_argument("action", choices=("versions", "verify", "prepare", "synth", "test", "sweep", "hold-controls", "resynthesis", "validate"))
parser.add_argument("--variant", choices=("w1", "w4", "both"), default="both")
parser.add_argument("--frequency", type=int, default=800)
parser.add_argument("--kind", choices=("rtl", "gate"), default="rtl")
parser.add_argument("--output", type=Path, default=RESULTS / "reproduced")
args = parser.parse_args()
selected = VARIANTS if args.variant == "both" else (args.variant,)
if args.action == "versions":
    for tool, flag in ((TOOLS / "yosys/bin/yosys", "-V"), (TOOLS / "sta/bin/sta", "-version"),
                       (TOOLS / "sv2v/bin/sv2v", "--version"), (TOOLS / "verilator/bin/verilator", "--version")):
        command([tool, flag])
else:
    verify(full=args.action in ("verify", "validate"))
    if args.action != "verify":
        stage_tools()
        prepared = dict(zip(selected, parallel(prepare, [(v,) for v in selected]))) if args.action in ("prepare", "synth", "test", "resynthesis", "validate") else {}
        if args.action == "synth":
            assert args.frequency > 0
            parallel(synth, [(v, args.frequency, args.output, prepared[v]) for v in selected])
        elif args.action == "test":
            parallel(test, [(v, args.kind, args.output) for v in selected])
        elif args.action == "sweep":
            parallel(sweep, [(v, args.output) for v in selected])
        elif args.action == "hold-controls":
            parallel(sweep, [(v, args.output, False, True) for v in selected])
        elif args.action == "resynthesis":
            jobs = [(v, f, args.output, prepared[v]) for f in (1000, 1200, 1400, 1500, 1600, 1800, 2000, 2500, 3000, 5000) for v in selected]
            jobs += [(v, f, args.output, prepared[v]) for v, fs in (("w1", (1392, 1393)), ("w4", (1568, 1569))) if v in selected for f in fs]
            parallel(synth, jobs)
        elif args.action == "validate":
            assert selected == VARIANTS
            record = {"synthesis": parallel(synth, [(v, 800, args.output, prepared[v]) for v in VARIANTS])}
            assert all(r["matches_recorded_netlist"] for r in record["synthesis"]), record["synthesis"]
            record["rtl"] = parallel(test, [(v, "rtl", args.output) for v in VARIANTS])
            record["gate"] = parallel(test, [(v, "gate", args.output) for v in VARIANTS])
            record["sta"] = parallel(sweep, [(v, args.output, True) for v in VARIANTS])
            record["all_checks_passed"] = True
            record["functional_cases_passed"] = 36
            record["sta_points_rechecked"] = 18
            destination = RESULTS / "validation"
            destination.mkdir(exist_ok=True)
            (destination / "validation.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
            copy_tree(args.output / "functional", destination / "functional")
            print(json.dumps(record, indent=2), flush=True)
