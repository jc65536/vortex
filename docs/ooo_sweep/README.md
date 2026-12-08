# OoO Issue Window: Warps × W Performance and Cost Sweep

CS254A Project #3. This sweep extends the earlier results ([../ooo_window/README.md](../ooo_window/README.md),
[../ooo_bench/README.md](../ooo_bench/README.md)) to every combination of:

- **warps** ∈ {1, 2, 4, 8}: hardware `VX_CFG_NUM_WARPS`, set by `blackbox.sh --warps=N`. Each value is a different
  hardware build, in simulation and in synthesis.
- **W** ∈ {1, 2, 4, 8, 12}: `VX_CFG_ISSUE_WINDOW_SIZE`. The only RTL/SimX change on this branch raises the
  W limit from 8 to 16 so that W=12 builds.

| Part | Where | Runs | Result |
|---|---|---|---|
| ooo_bench, SimX | [simx_bench/](simx_bench/summary.md) | 162 (5 modes, with in-order controls 1i5/1i7/1i11/1i15) | all pass |
| ooo_bench, rtlsim | [rtl_bench/](rtl_bench/summary.md) | 126 (5 modes, with controls 1i8/1i16) | all pass |
| Regression apps, SimX | [simx_apps/](simx_apps/summary.md) | 160 (8 apps) | 155 pass; 5 = known stencil3d launch limit at 1 warp |
| Regression apps, rtlsim | [rtl_apps/](rtl_apps/summary.md) | 160 | 155 pass; same 5 |
| `ooo_hazard` at W=12 | simx_apps, rtl_apps | 1 and 4 warps, both drivers | pass |
| Area/timing, 20 designs | [cost/](cost/summary.md) | ASAP7, Yosys/ABC + OpenSTA, FIFO + scoreboard boundary | all meet 800 MHz at SS/TT/FF; RTL testbench passes |

The cost flow reproduces the recorded `ooo cost experiment` exactly. (4 warps, W=4) is hash-identical to the recorded
w4 netlist. (4 warps, W=1) matches the recorded w1 in area, cell types and Fmax; only some wire names differ.
Retired instruction counts are identical across W for every app/benchmark and warp count, and the W ≤ 8 points
reproduce the earlier sweeps cycle for cycle.

`combine.py` joins the rtlsim performance with the cost matrix into [combined.csv](combined.csv).

## 1. Headline

1. **W=12 buys nothing over W=8.**
   - At 1–2 warps, the gain stops growing at W=2–4.
   - At 4–8 warps, W=12 is within ±1.5% of W=8 for the regression apps.
   - The window's area grows about linearly with W: +36% / +86% / +190% / +300% of the block at W = 2 / 4 / 8 / 12.
2. **At equal area, adding warps beats adding a window in every pairing**, even counting only the
   measured block. The block excludes the register file, so this comparison is the one most favorable to the window.

   | ≈ equal area (µm²) | streaming | sync stalls | regression apps |
   |---|---:|---:|---:|
   | 1 warp, W=4 (1,252) vs 2 warps, W=1 (1,286) | 1.16 vs **1.69** | 1.16 vs **1.68** | 1.01 vs **1.93** |
   | 2 warps, W=4 (2,434) vs 4 warps, W=1 (2,634) | 2.31 vs **3.47** | 2.30 vs **3.08** | 1.97 vs **3.46** |
   | 4 warps, W=4 (4,895) vs 8 warps, W=1 (5,555) | 4.50 vs **4.72** | 3.50 vs **3.71** | 3.51 vs **4.90** |

   Values are throughput (benchmarks) or geomean speedup (7 apps) relative to 1 warp, W=1, on rtlsim.
3. **The window is cheapest to justify at W=2.** It costs about 240 µm² per warp, roughly a third of one warp's
   block area. It captures almost all of the benchmark gain:
   - 1.16× at 1 warp, on extra buffering alone;
   - 1.37× at 2 warps;
   - 1.29× at 4 warps.
   For the regression apps it gains only 0.6–1.6% geomean.
4. **Clock speed does not decide it either way.** Pre-layout Fmax of this block varies non-monotonically with W.
   - At 1–2 warps it drops as W grows.
   - At 4–8 warps, every W > 1 design is faster than W=1 (SS: 936 → 1036 MHz at 4 warps, 824 → 863 at 8).
   - These are single mappings with picosecond margins, and the core's real critical path is likely elsewhere,
     so we don't use Fmax to rank designs.

## 2. Tables (rtlsim performance, measured block area)

**Area of FIFO + scoreboard (µm²)**

| warps | W=1 | W=2 | W=4 | W=8 | W=12 |
|---|---:|---:|---:|---:|---:|
| 1 | 688 | 928 | 1,252 | 1,959 | 2,735 |
| 2 | 1,286 | 1,771 | 2,434 | 3,832 | 5,405 |
| 4 | 2,634 | 3,574 | 4,895 | 7,721 | 10,881 |
| 8 | 5,555 | 7,555 | 10,263 | 15,825 | 21,980 |

**Streaming-miss throughput** (ooo_bench m0, ×1 warp W=1)

| warps | W=1 | W=2 | W=4 | W=8 | W=12 |
|---|---:|---:|---:|---:|---:|
| 1 | 1.00 | 1.16 | 1.16 | 1.16 | 1.16 |
| 2 | 1.69 | 2.31 | 2.31 | 2.31 | 2.31 |
| 4 | 3.47 | 4.49 | 4.50 | 4.50 | 4.50 |
| 8 | 4.72 | 5.10 | 5.21 | 5.21 | 5.11 |

**Synchronized-stall throughput** (ooo_bench m2, barrier before every round of loads)

| warps | W=1 | W=2 | W=4 | W=8 | W=12 |
|---|---:|---:|---:|---:|---:|
| 1 | 1.00 | 1.16 | 1.16 | 1.16 | 1.16 |
| 2 | 1.68 | 2.30 | 2.30 | 2.30 | 2.30 |
| 4 | 3.08 | 3.50 | 3.50 | 3.50 | 3.50 |
| 8 | 3.71 | 4.27 | 4.28 | 4.28 | 4.29 |

**Regression apps**, geomean speedup vs 1 warp W=1 (7 apps; stencil3d can't launch at 1 warp)

| warps | W=1 | W=2 | W=4 | W=8 | W=12 |
|---|---:|---:|---:|---:|---:|
| 1 | 1.00 | 1.01 | 1.01 | 1.01 | 1.01 |
| 2 | 1.93 | 1.97 | 1.97 | 1.97 | 1.97 |
| 4 | 3.46 | 3.52 | 3.51 | 3.56 | 3.55 |
| 8 | 4.90 | 4.92 | 4.91 | 4.90 | 4.91 |

**Regression-app speedup per area**, normalized to (1 warp, W=1). Two area bases:
- measured block only;
- block plus a rough register-file model (cost/summary.md §5: the package's `sram_cost.py` defaults, not ASAP7 data).

| warps | W=1 | W=2 | W=4 | W=8 | W=12 |
|---|---:|---:|---:|---:|---:|
| 1 | 1.00 / 1.00 | 0.75 / 0.90 | 0.56 / 0.78 | 0.36 / 0.61 | 0.26 / 0.49 |
| 2 | 1.03 / 1.11 | 0.76 / 0.98 | 0.56 / 0.84 | 0.35 / 0.64 | 0.25 / 0.51 |
| 4 | 0.90 / 1.04 | 0.68 / 0.93 | 0.49 / 0.78 | 0.32 / 0.60 | 0.23 / 0.47 |
| 8 | 0.61 / 0.72 | 0.45 / 0.63 | 0.33 / 0.53 | 0.21 / 0.40 | 0.15 / 0.32 |

Perf-per-area of a single block favors small designs by construction, and the whole-GPU area is far larger
than this block. Read these as relative trends across W, not as chip efficiency.

## 3. Things that look odd

- **Pointer chase (`chase`), 4 warps, W=12: 15–18% faster than W=8, on both SimX and rtlsim.**
  - Nothing in `chase` is reorderable. `issue_ooo` barely changes (445 → 539 rtlsim), and the
    instruction counts are identical.
  - Average load latency drops from 78 to 57 cycles, which points to a memory-timing effect rather than
    a reordering gain. Not root-caused.
- **SimX and rtlsim disagree on streaming at 8 warps.** The window helps on rtlsim (1.08–1.10×) but hurts on SimX
  (0.91–0.98×). For the regression apps at 8 warps the models agree: geomean change is under 1%.
- **sgemv and conv3 get slower with W at 8 warps** (about 0.96–0.98×) on both drivers, while `issue_ooo` keeps rising.
- **A bigger in-order buffer hurts streaming at 8 warps** (rtlsim: 1i16 is 3% slower than 1i8). That inflates
  OoO-only ratios measured against 1i16.

## 4. Caveats

- **Block boundary.** The cost block is FIFO + scoreboard (ibuffer, uop sequencer, dependency tracking, warp arbiter,
  FU credits/lock, output buffer). Adding warps also adds register file, PC/fetch and warp-control state outside it.
  So the per-warp cost here is a lower bound, and the equal-area comparison favors the window.
- **Timing.** Pre-layout, standard-cell only, nominal I/O. Fmax comes from an STA sweep of each 800 MHz netlist;
  the designs were not re-synthesized at other targets.
- **Benchmarks.** ooo_bench is synthetic best-case code (every load misses). All runs use 1 core, 4 threads per warp,
  L1 only, ISSUE_WIDTH=1.
- **Controls.** RTL controls must be powers of 2 (1i8, 1i16), so they hold at least as much as the window they
  are compared against. That makes OoO-only ratios conservative.

## 5. Reproducing

All commands run inside `vortex-dev`, from a build directory configured with
`../configure --xlen=32 --tooldir=/opt/vortex-tools`. Each part has its own runner and parser next to its
summary (`run_sweep.sh`, `run_all.sh`, `summarize.py`, `make_report.py`, `tabulate_simx.py`).
The cost flow is `cost/cost_flow.py design --warps N --window W`, then `cost_flow.py collect`; see cost/summary.md.
Raw logs, per-run scratch and build directories aren't committed.

The worktree's `third_party/` submodules must be checked out (or `THIRD_PARTY_DIR` pointed at an existing
checkout) before building.
