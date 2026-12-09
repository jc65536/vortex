# OoO Cost Experiment: Original W=1 vs. OoO W=4

This experiment compares the original in-order issue implementation with the teammate's four-entry OoO issue window. It measures standard-cell area and pre-layout static timing for the same **FIFO + scoreboard** boundary. The original RTL is unchanged. No head-only experimental variant or timing repair is included.

## 1. Designs and source identity

Repository: https://github.com/jc65536/vortex

| Variant | Pinned revision | Per-warp organization |
|---|---|---|
| `w1` | `baseline-results`, `e38cde8ef13a3a4280c59644972ca35b74219d6b` | FIFO4 → original single-entry staging |
| `w4` | `ooo-issue-window`, `aed7db9efdaeaad5a35b755f544c4f31d571631f` | FIFO4 → four-entry OoO issue window |

`W` refers to the staging/issue-window capacity, not the front FIFO depth or issue width. The baseline scoreboard predates the window parameter; `w1` labels its equivalent single-entry behavior. Both designs retain a four-entry front FIFO. Counting only that FIFO and staging/window gives **5 waiting entries per warp for w1 and 8 for w4**, for ordinary instructions without micro-op expansion. The common output buffer is not included in those capacity counts. Only the final four entries in w4 participate in OoO selection.

The measurement wrapper instantiates `VX_ibuffer` and `VX_scoreboard`. The measured boundary also contains the existing micro-op sequencer, dependency tracking, warp arbitration, FU credit/lock logic and output buffering. It excludes the register file, operand collector, execution units, caches and the rest of the GPU.

`source/common` contains the shared HDL dependencies loaded by the validated design, including generic-library definitions referenced in inactive parameter branches. These definitions are needed to reproduce the original frontend and mapper behavior even when they do not become cells in this configuration. The two scoreboards and the OoO window are in `source/w1` and `source/w4`. The configuration headers are frozen outputs from the original Vortex configuration generator. All preprocessing defines are recorded in `env setup/experiment.json`. File hashes are recorded in `source/source_manifest.json` and `env setup/protected_files.json`.

The common RTL is unchanged between the two pinned revisions. This package contains the required dependency subset, not a complete Vortex checkout. No Git history or old preprocessing/netlist cache is needed to run it.

Git attributes preserve the exact bytes of checked-in files so Windows line-ending conversion does not invalidate the recorded hashes. Git ignores regenerated text logs, validation output and replay results.

The frontend repeats the upstream `gen_sources.sh` step that removes `.master`/`.slave` qualifiers from generated copies. Shared/head files use the frozen hardware overrides; the baseline scoreboard uses its recorded fully resolved defines. Both lists are explicit in `experiment.json`. Raw source files are never edited.

sv2v's temporary identifiers depend on the complete input-file set. Removing unrelated modules changes those identifiers and can change ABC's mapping choices. The compact `env setup/frontend_names` tables rename only generated identifiers back to their recorded names. The runner then verifies that the **complete converted IR is byte-for-byte identical** to the recorded IR using SHA-256. No expressions, statements or hardware parameters are rewritten by this naming step. This preserves the historical mapping without shipping unrelated Vortex modules.

## 2. Environment

The recorded runs used Ubuntu 22.04 under WSL on Windows. Run the commands below in a Linux/WSL shell.

| Component | Recorded version |
|---|---|
| Yosys + its ABC mapper | Yosys `0.69`, revision `9f75ca1f9` |
| OpenSTA | `3.1.0`, revision `2f6ccdaeee` |
| sv2v | `v0.0.13-13-g493a88f` |
| Verilator | `5.050` |
| Other prerequisites | Python 3.10+, Bash, GNU make and a C++ compiler supporting Verilator's timed model |

The tool executables are **not bundled**. By default the runner expects:

```text
$HOME/tools/yosys/bin/yosys
$HOME/tools/sta/bin/sta
$HOME/tools/sv2v/bin/sv2v
$HOME/tools/verilator/bin/verilator
```

Set `TOOLDIR` if your installation is elsewhere. Matching tool versions matter: a different frontend or mapper can produce a different netlist. The included local Tcl runtime supports the recorded binaries; it does not replace system C/C++ runtime dependencies.

### Hardware configuration

| Parameter | Value |
|---|---:|
| XLEN / FLEN | 32 / 32 |
| Clusters / cores | 1 / 1 |
| Warps / threads per warp | 4 / 4 |
| Issue width | 1 |
| Front FIFO depth | 4 |
| Dispatch queue size | 4 |
| Staging/window size | w1: 1; w4: 4 |
| Synthesis defines | `ASIC`, `SYNTHESIS`, `YOSYS`, `NDEBUG` |
| Performance counters | Disabled |

The frozen configuration enables M, F and ZICOND. The complete resolved define list, including other defaults, is in `env setup/experiment.json`. Use that file rather than assuming a minimal RV32I configuration.

### Mapping and library settings

Technology is **ASAP7 7.5-track regular threshold voltage (RVT)**. Mapping uses the TT Liberty library. The same mapped netlist is then checked separately with each PVT library:

| Corner | Supply voltage | Temperature | Library |
|---|---:|---:|---|
| SS | 0.63 V | 100°C | `asap7_rvt_ss.lib` |
| TT | 0.70 V | 25°C | `asap7_rvt_tt.lib` |
| FF | 0.77 V | 0°C | `asap7_rvt_ff.lib` |

The Liberty files, functional cell model and source checksum metadata are included under `env setup/technology/asap7`. Libraries are not silently downloaded at run time.

Mapping follows the original Yosys flow: flatten/share enabled; ABC driver `BUFx4_ASAP7_75t_R`; ABC output-load parameter 5 fF; `DFF_DONT_USE='*DFFHQx4* *DFFLQx4*'`; no retiming or added pipeline stages. ABC receives a delay target of `1000000 / frequency_MHz` ps. OpenSTA, rather than ABC, reads the SDC. These are standard-cell results: the four-entry FIFOs map to cells, with no instantiated SRAM blackboxes or estimated SRAM area in the measured designs.

## 3. Timing assumptions and stress conditions

Nominal synthesis/STA starts at **800 MHz**, the original flow's default comparison target. It is not a specified silicon operating frequency.

| Constraint at 800 MHz | Value |
|---|---:|
| Clock period | 1.25 ns |
| Clock uncertainty, setup and hold | 0.025 ns |
| Input/output delay | 0.0625 ns |
| Data-input transition | 0.020 ns |
| External load per top-level output | 5 fF |

OpenSTA units are explicitly set to ns and fF. `ext_clk` is a virtual clock with the same period as `clk`. Input/output minimum and maximum delays use the same value. Reset is ideal and false-pathed. Clock latency/slew, routed parasitics, CTS, OCV and crosstalk are not modeled.

For a swept frequency `f` in MHz:

```text
period_ns       = 1000 / f
uncertainty_ns  = 0.02 * period_ns
io_delay_ns     = 0.05 * period_ns
```

| I/O profile | Input transition | Output load per port |
|---|---:|---:|
| Light load | 5 ps | 1 fF |
| Nominal load | 20 ps | 5 fF |
| Heavy load | 80 ps | 20 fF |

These are sensitivity-test assumptions, not I/O loads extracted from an integrated core. The 20 ps input slew was explicitly chosen; 5 fF follows the original flow's default load. Heavy-load and SS/FF tests reanalyze the TT-mapped design; they do not remap or repair it for the changed environment.

Each profile/corner sweep covers 400, 600, 800, 1000, 1200, 1400, 1500, 1600, 1800, 2000, 2500, 3000, 4000, 5000 and 10000 MHz, followed by refinement to a 1 MHz setup/hold pass/fail bracket. At 400 MHz, the proportional uncertainty is 50 ps and can cause hold failures. Six separate control cases used a fixed 25 ps uncertainty and passed. Those controls are stored separately and are not substituted for the original sweep results.

SDC templates and every retained resolved SDC are under `env setup/sdc`. `recorded/index.csv` maps the historical cases to their exact SDC and checksum. Fresh SDCs go to `env setup/sdc/generated`.

## 4. How to reproduce

Quote the paths because the requested directory names contain spaces:

```bash
cd "/path/to/ooo cost experiment"
export TOOLDIR="$HOME/tools"    # change if needed

bash "env setup/run.sh" versions
bash "env setup/run.sh" verify
bash "env setup/run.sh" synth --frequency 800
```

`synth` runs both variants by default. It copies the required raw source and libraries into a space-free Linux scratch directory, preprocesses each original HDL file with Verilator, converts SystemVerilog with sv2v, runs Yosys/ABC, and runs OpenSTA. It does not synthesize a saved netlist or reuse an old frontend cache. The original synthesis scripts are preserved under `env setup/flow`.

The default scratch directory is `$HOME/.cache/ooo_cost_experiment`. Override `SCRATCH` if needed, using a path without whitespace. This avoids the original flow's whitespace-sensitive file-list parser while allowing the experiment folder to keep its requested name.

New synthesis output is written to:

```text
results/reproduced/synthesis/w1/f800/netlist.v
results/reproduced/synthesis/w1/f800/qor/
results/reproduced/synthesis/w4/f800/netlist.v
results/reproduced/synthesis/w4/f800/qor/
```

Generated Yosys commands and ABC constraints go to `env setup/generated`; resolved SDCs go to `env setup/sdc/generated`. Historical results are not overwritten. The runner prints whether each fresh mapped netlist matches the recorded reference hash.

Other commands:

```bash
# Rebuild the frontend only.
bash "env setup/run.sh" prepare

# Run one variant or change the synthesis target.
bash "env setup/run.sh" synth --variant w4 --frequency 1600

# Directed RTL and zero-delay mapped-gate functional simulations.
bash "env setup/run.sh" test --kind rtl
bash "env setup/run.sh" test --kind gate

# Full three-corner, three-profile scan of the recorded 800 MHz netlists.
bash "env setup/run.sh" sweep

# Repeat the six 400 MHz checks with fixed 25 ps uncertainty.
bash "env setup/run.sh" hold-controls

# Repeat the 24 recorded TT synthesis targets, including pass/fail endpoints.
bash "env setup/run.sh" resynthesis

# End-to-end check: rebuild both netlists, run 36 functional cases,
# and compare 18 corner/profile STA points against the recorded results.
bash "env setup/run.sh" validate
```

The explicit `resynthesis` targets are 1000, 1200, 1400, 1500, 1600, 1800, 2000, 2500, 3000 and 5000 MHz for both variants, plus 1392/1393 MHz for w1 and 1568/1569 MHz for w4. A successful tool exit means the run completed, not that the requested frequency met timing. Check signed slack and electrical violations.

## 5. Recorded results

### Nominal I/O, TT, 800 MHz

| Metric | Original w1 | OoO w4 |
|---|---:|---:|
| Standard-cell area (um²) | 2633.687 | 4895.075 |
| Mapped cells | 25423 | 50017 |
| Flip-flops | 3571 | 4946 |
| Worst setup slack (ns) | +0.521435 | +0.600257 |
| Worst hold slack (ns) | +0.021449 | +0.021449 |
| WNS / TNS | 0 / 0 | 0 / 0 |

OoO increases this region's area by **85.86%**. This includes both the 5-to-8-entry waiting-capacity increase and OoO checking/selection logic. It is not an equal-capacity estimate of the selection logic alone, nor an 85.86% whole-GPU area increase.

Both variants meet the recorded 800 MHz nominal-I/O checks in all three corners. The OoO version has more setup margin in this specific mapped implementation. Total gate count does not determine the longest path; this result is not a general claim that OoO raises clock frequency.

### Nominal-I/O frequency boundaries

Each cell below is “highest passing MHz / next tested failing MHz.”

| Corner | Original w1 | OoO w4 |
|---|---:|---:|
| SS | 936 / 937 | 1036 / 1037 |
| TT | 1392 / 1393 | 1568 / 1569 |
| FF | 1929 / 1930 | 2177 / 2178 |

All 24 recorded re-synthesis targets produced the same mapped netlist hash as their respective 800 MHz reference. Duplicate netlists were removed; two unique mapped netlists remain, with per-run hash references and raw reports. This is an observation about the fixed flow and sampled targets, not a proof of a globally optimal mapping.

The three-corner nominal-I/O boundary is limited by SS: 936 MHz for w1 and 1036 MHz for w4. These are pre-layout STA boundaries with very small endpoint margin, not recommended silicon frequencies.

### Heavy-load failures

At 800 MHz, both designs meet setup/hold under the heavy-load assumptions, but electrical checks do not all pass:

| Corner | w1 reported max-slew violations | w4 reported max-slew violations |
|---|---:|---:|
| SS | 13 | 29 |
| TT | 1 | 1 |
| FF | 0 | 0 |

The library max-transition limit is 320 ps. Counts are reported pin checks, not necessarily distinct nets. These violations remain unrepaired. A setup/hold boundary in `boundaries.csv` must not be interpreted as full electrical signoff when its violation count is nonzero.

### Where to inspect the raw reports

- `results/netlist/w1.v` and `w4.v`: the unique mapped reference netlists.
- `results/qor/800mhz/<variant>/stat_lib.rpt`: original Yosys area and cell-type statistics.
- `setup.rpt`, `hold.rpt`, `setup_top10.rpt`, `register_paths.rpt`: original OpenSTA paths.
- `worst_slack.rpt`: signed setup slack. `wns.rpt` and `tns.rpt` clamp passing designs to zero.
- `check_setup.rpt`: an empty file is expected when this coverage check reports no issues.
- `power.rpt`: default/vectorless estimates only; no workload-based power conclusion is claimed.
- `results/qor/resynthesis`: raw reports from the 24 synthesis targets.
- `results/sweep/<variant>/<corner>/<profile>_<MHz>`: full setup/hold paths, electrical checks and signed slack for each scan point.
- `results/summary`: CSV data and figures; `corner_boundaries.csv` contains the measured frequency brackets.

The reorganized package was validated from raw source: both converted IRs and both mapped netlists match their recorded hashes, all 36 functional cases pass, and all 18 corner/profile STA points reproduce the recorded values. The six fixed-25-ps uncertainty controls were also reproduced. Optional reproduction-check outputs and text logs have been removed from this package; the original netlists, QoR and sweep reports remain the reference data. Run `validate` to create fresh end-to-end check records under `results/validation`, and `hold-controls` to repeat the six uncertainty controls. Fresh runs generate new tool logs normally.

The original helper's `synth_summary.csv` also contains an `fmax_mhz` estimate derived from a single slack report. Use the measured sweep boundaries above for frequency comparisons; sweeping changes uncertainty and I/O budgets with the period. Archived command scripts contain historical scratch paths and are audit records. Run the entrypoint to generate current paths rather than executing those archived scripts directly.

## 6. File layout

```text
ooo cost experiment/
├── README.md                 # the only README
├── env setup/
│   ├── run.sh                # entrypoint
│   ├── workflow.py           # source → synthesis → STA / functional tests
│   ├── experiment.json       # complete frozen preprocessing and mapping settings
│   ├── expected_results.json # reference hashes and 800 MHz results
│   ├── frontend_names/       # temporary-identifier maps and locked IR hashes
│   ├── flow/                 # synthesis and STA scripts
│   ├── sdc/                  # templates, recorded SDCs and fresh resolved SDCs
│   ├── generated/            # recorded/fresh Yosys and ABC command files
│   ├── technology/asap7/     # RVT libraries, models and source checksums
│   └── runtime/tcl/          # local runtime needed by the recorded binaries
├── source/
│   ├── common/               # required shared raw HDL dependencies
│   ├── include/              # original/frozen configuration headers
│   ├── w1/                   # unchanged baseline scoreboard
│   ├── w4/                   # unchanged OoO scoreboard and issue window
│   ├── top/                  # common measurement wrapper
│   ├── testbench/            # nine directed cases
│   └── source_manifest.json  # source hashes and origins
└── results/
    ├── netlist/              # unique mapped w1 and w4 netlists
    ├── qor/                  # original 800 MHz and re-synthesis reports
    ├── sweep/                # fixed-netlist corner/load/frequency reports
    ├── hold_controls/        # separate fixed-25-ps uncertainty controls
    ├── summary/              # CSV data and plots
    └── reproduced/           # fresh runs, created on demand
```

## 7. Limits of the conclusions

This is a block-level, pre-layout area/timing comparison. There is no placement/routing, clock-tree extraction, OCV, IR-drop or crosstalk analysis, and no passed SDF-annotated timing simulation. Functional simulations use a 10 ns testbench clock without SDF; the 800 MHz timing claim comes from STA. The recorded flow emitted library-read Warning 1212 for unused FA/HA cells rather than cells instantiated in the two mapped netlists. Text logs are omitted from this package; fresh runs regenerate them for troubleshooting.

Workload-based dynamic power, leakage/energy comparisons, physical timing-repair overhead and whole-core performance/area efficiency remain outside this experiment. Program speedup still requires workload cycle/IPC measurements. No RTL, queue depth, pipeline stage or existing violation was changed to improve these results.
