# Per-Warp OoO Issue Window — Measured Performance

CS254A Project #3: Out-of-Order Execution. Results on the standard regression apps.

Knob: `VX_CFG_ISSUE_WINDOW_SIZE` in `VX_config.toml` (default 1), overridden per run with
`CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=N"`. Design background: [architecture.md](architecture.md).
Targeted scenario benchmarks: [../ooo_bench/README.md](../ooo_bench/README.md).

## 1. Headline

- **W=1 is identical to baseline.** Instructions, cycles and every `PERF:` counter match
  exactly for all 16 app/config pairs, on both SimX and rtlsim. This holds by construction,
  because W=1 generates the original logic.
- **The window works and passes every test at W = 2, 4, 6, 8.** That covers 15 regression
  apps plus the new directed hazard test `ooo_hazard`, on both SimX and rtlsim.
- **SimX and rtlsim agree.** Retired instructions match in every run. Cycles agree within
  1% everywhere except vecadd and relu at the default config, where they differ by 4.5% and
  3.6%. Those two gaps are already in the baseline, so the window didn't cause them. All
  runs are inside the repo's 5% `model_parity` tolerance.
- **Gains are modest.** The geomean speedup over the 8 apps is about 1.5–2.8%, with
  saturation at W=2–4. sgemv is the only large winner, at up to **1.126×**.

| Geomean speedup vs baseline | W=1 | W=2 | W=4 | W=6 | W=8 |
|---|---|---|---|---|---|
| rtlsim, 4 warps (8 apps) | 1.000 | 1.016 | 1.012 | 1.025 | 1.025 |
| rtlsim, 1 warp (7 apps)  | 1.000 | 1.015 | 1.015 | 1.015 | 1.015 |
| simx, 4 warps (8 apps)   | 1.000 | 1.019 | 1.015 | 1.028 | 1.027 |
| simx, 1 warp (7 apps)    | 1.000 | 1.015 | 1.015 | 1.015 | 1.015 |

## 2. Setup

| Item | Value |
|---|---|
| Machine config | 1 cluster, 1 core, 4 warps × 4 threads, ISSUE_WIDTH=1, IBUF_SIZE=4, RV32, L1 caches, no L2/L3 |
| Configs | `default` (4 warps) and `warps1` (`--warps=1`, i.e. no warp switching to hide latency) |
| Apps | vecadd, sgemm `-n32`, sgemv, dotproduct, conv3, stencil3d, relu, madmax (default args otherwise) |
| Variants | `baseline` (pristine worktree at e38cde8ef), `w1`, `w2`, `w4`, `w6`, `w8` |
| Drivers | simx (timing model) and rtlsim (Verilator RTL) |
| Command | `CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=N" ./ci/blackbox.sh --driver=<drv> --app=<app> [--args=-n32] [--warps=1] --perf=1 --nohup` |
| Runner | `docs/ooo_window/run_matrix.sh <build_dir> <out_dir> <driver>` (run inside `vortex-dev`) |

stencil3d with `warps1` fails at launch in **every** variant, including baseline. Its 2×2×2 =
8-thread block can't fit in 1 warp × 4 threads (`vx_enqueue_launch ... returned 3`), so this
is an app/config limit and not a defect. It is excluded from the 1-warp numbers.

## 3. Results

### 3.1 rtlsim cycles (speedup vs baseline)

| app | cfg | baseline | w1 | w2 | w4 | w6 | w8 |
|---|---|---|---|---|---|---|---|
| vecadd | 4w | 1,216 | 1,216 | 1,152 (1.056) | 1,161 (1.047) | 1,161 (1.047) | 1,161 (1.047) |
| sgemm | 4w | 115,224 | 115,224 | 115,412 (0.998) | 115,404 (0.998) | 115,404 (0.998) | 115,404 (0.998) |
| sgemv | 4w | 139,486 | 139,486 | 134,806 (1.035) | 136,794 (1.020) | 123,951 (1.125) | 123,877 (**1.126**) |
| dotproduct | 4w | 12,524 | 12,524 | 12,137 (1.032) | 12,137 (1.032) | 12,137 (1.032) | 12,137 (1.032) |
| conv3 | 4w | 212,404 | 212,404 | 211,533 (1.004) | 210,248 (1.010) | 210,248 (1.010) | 210,248 (1.010) |
| stencil3d | 4w | 4,177,542 | 4,177,542 | 4,166,900 (1.003) | 4,215,092 (0.991) | 4,206,784 (0.993) | 4,208,354 (0.993) |
| relu | 4w | 1,489 | 1,489 | 1,489 (1.000) | 1,489 (1.000) | 1,489 (1.000) | 1,489 (1.000) |
| madmax | 4w | 1,342,309 | 1,342,309 | 1,342,245 (1.000) | 1,342,235 (1.000) | 1,342,235 (1.000) | 1,342,203 (1.000) |
| vecadd | 1w | 4,244 | 4,244 | 4,192 (1.012) | 4,194 (1.012) | 4,194 (1.012) | 4,194 (1.012) |
| sgemm | 1w | 459,728 | 459,728 | 459,728 (1.000) | 459,728 (1.000) | 459,728 (1.000) | 459,728 (1.000) |
| sgemv | 1w | 449,508 | 449,508 | 420,790 (1.068) | 420,494 (1.069) | 420,494 (1.069) | 420,494 (1.069) |
| dotproduct | 1w | 36,619 | 36,619 | 36,043 (1.016) | 36,043 (1.016) | 36,043 (1.016) | 36,043 (1.016) |
| conv3 | 1w | 828,640 | 828,640 | 828,640 (1.000) | 828,640 (1.000) | 828,640 (1.000) | 828,640 (1.000) |
| relu | 1w | 5,378 | 5,378 | 5,378 (1.000) | 5,378 (1.000) | 5,378 (1.000) | 5,378 (1.000) |
| madmax | 1w | 4,280,248 | 4,280,248 | 4,246,520 (1.008) | 4,245,986 (1.008) | 4,245,986 (1.008) | 4,245,986 (1.008) |

### 3.2 SimX cycles (speedup vs baseline)

| app | cfg | baseline | w1 | w2 | w4 | w6 | w8 |
|---|---|---|---|---|---|---|---|
| vecadd | 4w | 1,270 | 1,270 | 1,204 (1.055) | 1,213 (1.047) | 1,213 (1.047) | 1,213 (1.047) |
| sgemm | 4w | 115,058 | 115,058 | 114,963 (1.001) | 114,954 (1.001) | 114,954 (1.001) | 114,954 (1.001) |
| sgemv | 4w | 140,500 | 140,500 | 135,819 (1.034) | 136,909 (1.026) | 123,914 (**1.134**) | 124,858 (1.125) |
| dotproduct | 4w | 12,574 | 12,574 | 12,120 (1.037) | 12,120 (1.037) | 12,120 (1.037) | 12,120 (1.037) |
| conv3 | 4w | 211,719 | 211,719 | 209,956 (1.008) | 208,889 (1.014) | 208,889 (1.014) | 208,889 (1.014) |
| stencil3d | 4w | 4,218,346 | 4,218,346 | 4,153,367 (1.016) | 4,233,424 (0.996) | 4,217,387 (1.000) | 4,219,988 (1.000) |
| relu | 4w | 1,542 | 1,542 | 1,542 (1.000) | 1,542 (1.000) | 1,542 (1.000) | 1,542 (1.000) |
| madmax | 4w | 1,342,311 | 1,342,311 | 1,342,138 (1.000) | 1,342,120 (1.000) | 1,342,101 (1.000) | 1,342,084 (1.000) |
| vecadd | 1w | 4,237 | 4,237 | 4,181 (1.013) | 4,184 (1.013) | 4,184 (1.013) | 4,184 (1.013) |
| sgemm | 1w | 458,801 | 458,801 | 458,801 (1.000) | 458,801 (1.000) | 458,801 (1.000) | 458,801 (1.000) |
| sgemv | 1w | 448,436 | 448,436 | 419,718 (1.068) | 419,536 (1.069) | 419,536 (1.069) | 419,536 (1.069) |
| dotproduct | 1w | 36,552 | 36,552 | 35,848 (1.020) | 35,848 (1.020) | 35,848 (1.020) | 35,848 (1.020) |
| conv3 | 1w | 824,666 | 824,666 | 824,666 (1.000) | 824,666 (1.000) | 824,666 (1.000) | 824,666 (1.000) |
| relu | 1w | 5,371 | 5,371 | 5,371 (1.000) | 5,371 (1.000) | 5,371 (1.000) | 5,371 (1.000) |
| madmax | 1w | 4,280,058 | 4,280,058 | 4,246,330 (1.008) | 4,245,795 (1.008) | 4,245,795 (1.008) | 4,245,795 (1.008) |

Retired instruction counts are identical across all variants for every app.

### 3.3 Out-of-order issues (`issue_ooo`, W = 2 / 4 / 6 / 8; always 0 at W=1)

| app | cfg | rtlsim | simx |
|---|---|---|---|
| vecadd | 4w | 48 / 48 / 48 / 48 | 48 / 48 / 48 / 48 |
| sgemm | 4w | 4093 / 4087 / 4087 / 4087 | 2130 / 2615 / 2615 / 2615 |
| sgemv | 4w | 4160 / 4608 / 4614 / 4612 | 4096 / 4608 / 4594 / 4660 |
| dotproduct | 4w | 40 (all) | 40 (all) |
| conv3 | 4w | 5818 / 6516 / 6516 / 6516 | 6124 / 6625 / 6625 / 6625 |
| stencil3d | 4w | 156186 / 320884 / 337781 / 339690 | 112209 / 327419 / 345445 / 345055 |
| relu | 4w | 0 | 0 |
| madmax | 4w | 33114 / 33216 / 33216 / 33216 | 33091 / 33216 / 33216 / 33216 |
| vecadd / sgemm / sgemv / dotproduct / conv3 / relu | 1w | 36 / 1048 / 4096 / 64 / 2048 / 0 (all W) | same |
| madmax | 1w | 32960 / 33214 / 33216 / 33216 | same |

### 3.4 SimX ↔ rtlsim parity

| Variant | Instructions | Largest cycle gap (excl. vecadd/relu 4w) | vecadd / relu 4w |
|---|---|---|---|
| baseline / w1 | match | 0.98% (stencil3d) | +4.4% / +3.6% (already in baseline) |
| w2 | match | 0.75% (conv3, sgemv) | same |
| w4 | match | 0.65% (conv3) | same |
| w6 | match | 0.65% (conv3) | same |
| w8 | match | 0.79% (sgemv) | same |

## 4. Interpretation

- **Why the gains are small:**
  - At 4 warps the warp scheduler already hides most latency. At 1 warp the window does
    help, but the rules that keep it correct cap the benefit:
    - LSU ops stay in order.
    - SFU, CSR, fence and macro-ops serialize.
  - Most of these kernels' stalls are a load followed by its consumer, with few independent
    ALU/FPU instructions between them for the window to pull forward.
  - The compiler's schedule, not the hardware, is the main limit. Unrolled or
    software-pipelined kernels would expose more independent work.
- **sgemv is the clear winner.** Its inner loop has independent FP and address arithmetic
  next to long-latency loads. Scoreboard stalls fall the most there, giving 6.9% at 1 warp
  and 12.6% at 4 warps.
- **Speedup doesn't rise steadily with W** (sgemv 4w: W=4 is worse than W=2, and W=6 is much
  better). SimX and rtlsim both show it, so it is real behavior and not a model artifact. A
  larger window changes the order in which loads reach the cache and memory, and therefore
  which warp gets ahead. The effect here is the cross-warp schedule shifting, not simply
  "more lookahead".
- **Small regressions:**
  - stencil3d 4w is −0.7% at W≥4 on rtlsim, despite having the most OoO issues.
  - sgemm 4w is −0.16% on rtlsim.
  - The likely cause is that reordering inside one warp hurts how memory requests across
    warps overlap or line up for the cache, and the greedy cross-warp arbiter amplifies it.
    I haven't root-caused it; use the perfetto/trace tooling in `docs/debugging.md` for that.
- **`issue_ooo` counts differ between models where cycles agree** (sgemm 4w: rtlsim ~4090 vs
  simx ~2600). The two implementations interpreted two timing details differently:
  - RTL readiness is a per-entry flop computed one cycle ahead. SimX lets a younger entry
    issue in the cycle it arrives.
  - SimX lets a younger entry pass a head that is blocked only by a full FU queue.

  Cycles still agree within 1%, so this is a counter-level divergence. Before adding a
  `model_parity` case at W>1, align the two (pick the RTL behavior).

## 5. Where the profiling data is

| What | Path |
|---|---|
| Parsed results, all 192 runs | `docs/ooo_window/results.csv`: variant ∈ {baseline, w1, w2, w4, w6, w8} × driver ∈ {simx, rtlsim} × 8 apps × cfg ∈ {default, warps1}, with every `PERF:` counter and `issue_ooo` |
| Sweep runner | `docs/ooo_window/run_matrix.sh <build_dir> <out_dir> <driver>`. Runs the 16 app/config jobs for one driver and writes one log per run to `<out_dir>/<driver>/<app>_<cfg>.log`. Set the window with `CONFIGS` in the environment. |
| Parser | `docs/ooo_window/parse_perf_rtl.py <root> [-o out.csv] [--variant NAME ...]`. Reads `<root>/<variant>/<driver>/*.log`, including the RTL `issue_ooo` trace line |

The raw logs aren't committed. To regenerate them (inside `vortex-dev`, from a configured build
directory):

```bash
for w in 1 2 4 6 8; do
  CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=$w" ../docs/ooo_window/run_matrix.sh . /tmp/ooo/w$w simx
done
python3 ../docs/ooo_window/parse_perf_rtl.py /tmp/ooo -o results.csv
```

The `baseline` variant comes from an unmodified v3.0 checkout (commit e38cde8ef) run the same way
without `CONFIGS`.

## 6. How to read the profiling data

### 6.1 A log file

Each log starts and ends with harness markers and has the `PERF:` block near the end:

```
### CMD: ./ci/blackbox.sh --driver=simx --app=sgemv --perf=1 --nohup   ← exact command
### START: 2026-11-21T22:48:30+00:00
CONFIGS=-DVX_CFG_ISSUE_WINDOW_SIZE=4 -DPERF_ENABLE                      ← confirms which W ran
...build + program output...
PERF: scheduler: idle=69%, occupancy=4.0 (100%), simt_util=4.0 (100%)
PERF: stalls: fetch=0%, ibuf=0%, scrb=65%, opds=4%, alu=0%, lsu=0%, sfu=0%, fpu=0%
PERF: inst_mix: alu=27%, lsu=42%, sfu=5%, fpu=25%
PERF: branches: total=3072, divergent=0 (rate=0%)
PERF: memory: ifetch_lat=5.01, load_lat=17.63, loads=70656, stores=2048
PERF: instrs=42768, cycles=136909, IPC=0.312
PERF: core0: issue_ooo=4608                                             ← SimX only (new)
PASSED!
### EXIT: 0                                                             ← 0 = pass
### ELAPSED_S: 21                                                       ← wall-clock seconds
```

**rtlsim `issue_ooo`:** rtlsim prints it as trace lines instead, e.g.
`273677: cluster0-socket0-core0-issue0-scoreboard perf: issue_ooo=4608`. They repeat
during the run, and the **last** one is the running total. There is one per issue slice,
so with ISSUE_WIDTH>1 you add the slices together.

### 6.2 What each counter means (`--perf=1`, core pipeline class)

| Line | Field | Meaning | What to look for with the window |
|---|---|---|---|
| `instrs/cycles/IPC` | | Retired thread-instructions (per warp-instr), total cycles, IPC = instrs/cycles | Instrs must stay constant across W. Cycles is the figure of merit. |
| `scheduler` | `idle` | % of cycles the warp scheduler had no warp it could fetch for | High means the front end is starved: warps are stalled on control instructions or have a full ibuffer. |
| | `occupancy` | Average active warps (and % of max) | Should not change with W |
| | `simt_util` | Average active threads per warp | Should not change with W |
| `stalls` | `fetch` | % of cycles fetch was blocked (I-cache) | |
| | `ibuf` | % of cycles decode couldn't push into a full ibuffer | A larger window drains the ibuffer faster, so this can shift. |
| | `scrb` | % of cycles a ready-to-issue instruction was blocked by data hazards (scoreboard) | **The counter the window targets.** With W>1 it counts only cycles where no entry in the window could issue. |
| | `opds` | % of cycles the operand collectors back-pressured issue | Can rise as the window issues more often. |
| | `alu/lsu/sfu/fpu` | % of cycles dispatch to that FU was blocked | Shows which FU queue is the bottleneck. |
| `inst_mix` | | Share of instructions by FU class | lsu/sfu-heavy kernels benefit less: LSU ops stay in order and SFU ops serialize. |
| `branches` | | Branch count and divergence rate | |
| `memory` | `ifetch_lat`, `load_lat` | Average I-fetch and load latency in cycles | Long `load_lat` with low IPC means there is latency the window could hide. |
| | `loads/stores` | Count of memory requests | |
| `issue_ooo` | | Instructions issued from a window slot other than the oldest | **0 at W=1.** Non-zero shows the window is active. The amount of reordering doesn't predict speedup; compare it against the change in cycles. |

**Stall values are percentages of total cycles,** not counts. Several can be non-zero in
the same cycle, so they don't sum to 100%.

### 6.3 CSV columns

`variant, driver, app, cfg, status (PASS/FAIL/TIMEOUT/INCOMPLETE), exit_code, elapsed_s,
instrs, cycles, ipc, scb_stalls, ibuf_stalls, issue_ooo`, then one `perf_<section>_<key>`
column for every number in a `PERF:` line. For example, `perf_stalls_scrb` is the `scrb=`
value and `perf_memory_load_lat` is `load_lat=`. To read a result:

- Speedup = `cycles(baseline) / cycles(wN)` for the same driver/app/cfg.
- Filter `status == PASS`.
- Use rtlsim rows for hardware claims and SimX rows for fast exploration. Parity says they
  agree.

### 6.4 Going deeper than counters

For per-instruction timing (why a given instruction did or didn't issue out of order), see
`docs/debugging.md`. Rebuild with `--debug=3`: the SimX trace prints
`pipeline issue: ...` lines and `scoreboard-stall` lines with the blocking register, and the
RTL prints matching stall traces. Perfetto timelines are covered in
`docs/perfetto_analysis.md`. Keep `--perf=1` and leave debug off for measurement runs;
debug builds are slow and produce huge logs.

## 7. What was implemented

| File | Change |
|---|---|
| `VX_config.toml` | `VX_CFG_ISSUE_WINDOW_SIZE = 1` under `[pipeline]` |
| `hw/rtl/core/VX_issue_window.sv` (new, 264 lines) | Per-warp W-entry age-ordered collapsing queue: dependency bits recorded when an entry enters, oldest-ready pick, registered per-entry readiness, per-slot stall-timeout asserts, `issue_ooo` counter |
| `hw/rtl/core/VX_scoreboard.sv` | Range `STATIC_ASSERT`. W=1 generates the original staging logic unchanged; W>1 instantiates the window. Arbiter, FU lock, FU credits, operands and dispatch are untouched |
| `sim/simx/core.cpp`, `core.h` | Window scan over the first W ibuffer entries (`window_pick`, `is_serializing`), ibuffer/credit sizing IBUF_SIZE+W−1, flush drains the window, `issue_ooo` stat |
| `sim/simx/scoreboard.{h,cpp}` | `Scoreboard::window_hazard(older, younger)`: RAW/WAW/WAR/FCSR conflicts |
| `tests/regression/ooo_hazard/` (new) + `tests/regression/Makefile` | Directed test covering WAR, WAW, RAW chains, store→load ordering, fence, `minstret` ordering, `frm`/`fflags` ordering. Mutation-tested: disabling the WAR, WAW, RAW, LSU-order or serialize rule each makes it fail |

Issue rules, identical in both models: entry j issues if
- (a) the scoreboard is clear;
- (b) it has no RAW/WAW/WAR/FCSR conflict with an older entry still waiting in the window;
- (c) LSU ops issue in order among LSU ops;
- (d) serializing ops (SFU, fence, multi-uop sequences) issue only from slot 0 and block
  everything younger;
- (e) the existing FU-credit and FU-lock rules allow it.

Selection is oldest-ready within the warp, then the existing cross-warp arbiter.

## 8. Known gaps and follow-ups

1. **`issue_ooo` isn't in the runtime perf report.** It needs a CSR in `VX_types.toml` plus
   a `sw/runtime` change; for now it is a SimX print or an RTL trace line.
2. **The two models' timing details differ** (§4). Align them, then add `model_parity` cases
   at W=4 and W=8 in `ci/testcases/core.yaml`, as AGENTS.md requires for hardware features.
3. **SimX async-trap flush (RTU only, off by default).** At W>1 it can re-execute younger
   instructions that already issued. RTL behavior on this path is unverified.
4. **Pre-existing bug, not caused by this change:** the FPU reads `frm` at execute, so a
   younger `csrwi frm` can take effect before an older in-flight `fdiv` uses it, even at
   W=1. `ooo_hazard` works around it.
5. **No PPA data yet.** Fmax and area at W = 1/4/8 haven't been measured. Add
   `VX_scoreboard` to `hw/syn/{xilinx,yosys}/dut/catalog.mk` and run the gates.
6. **Missing data points.** amo needs `-DVX_CFG_EXT_A_ENABLE`; it passes at every W but
   isn't in the perf matrix. stencil3d at 1 warp needs `--args="-n32 -b1"` to get a number.
