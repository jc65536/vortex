# Alternative design: "in-order first" cross-warp priority (`VX_CFG_ISSUE_OOO_FALLBACK`)

Branch `alt-priority` (based on `ooo-sweep` @ 791ce0a45). CS254A project, follow-up to
[../../ooo_sweep/README.md](../../ooo_sweep/README.md).

## 1. Idea

At 8 warps the per-warp OoO window slightly hurts some workloads (rtlsim sgemv 0.96–0.98×, conv3 ~0.98×).
The hypothesis we tested: a warp's OoO pick takes the issue slot from another warp that had in-order work, and
it launches extra outstanding misses that compete with that warp. Warp switching would have hidden the
latency anyway.

The design: each warp's window still offers its oldest-ready slot. The cross-warp arbiter now gives priority
to warps whose candidate is slot 0, i.e. an in-order issue. A warp whose candidate is a younger slot (an OoO
pick) may request only in cycles where no warp has an in-order candidate. OoO issue then only fills bubbles.

## 2. Change (`git diff ooo-sweep -- hw sim VX_config.toml`: 4 files, +39/−1)

| File | Lines | Change |
|---|---:|---|
| `VX_config.toml` | +4 | New knob `VX_CFG_ISSUE_OOO_FALLBACK = 0` (0 = off, the previous behavior). |
| `hw/rtl/core/VX_issue_window.sv` | +2 | New output `head_ready = ready_r[0]`. This is the slot-0 ready flop, so it adds no logic. |
| `hw/rtl/core/VX_scoreboard.sv` | +19/−1 | `OOO_FALLBACK = (W > 1) && knob`. If set: `inorder_req = arb_valid_in & head_ready`, then `arb_req_in = \|inorder_req ? inorder_req : arb_valid_in`, which feeds `out_arb`. Otherwise `arb_req_in = arb_valid_in`. At W=1, `head_ready` is the staging `operands_ready_r`, but the mask isn't generated there. |
| `sim/simx/core.cpp` | +14 | Same rule in SimX: if any ready warp has `ready_slot == 0`, the arbiter sees only those warps. |

Notes on the structure:
- The rest of the issue path is unchanged: the `staging_if.ready` / `fu_locked` / grant logic, and the
  ready-bit trick (the 2-way hold/fire mux after the grant).
- Every input to the mask is already a flop (`valid_r[0]`, `ready_r`, `fu_locked`). The only new logic before
  the arbiter is one AND per warp, an OR-reduce over the warps and a 2:1 mux on the request vector.
- No warp can starve. A masked warp's slot 0 becomes ready once its producer writes back, and the mask never
  removes every request.

The cost flow and the experiment are in this directory:
- `cost/cost_flow.py` is a copy of the ooo-sweep flow. It adds `--fallback F` and names designs `n<N>_w<W>_fb<F>`.
  Its frozen-header check ignores only the new `VX_CFG_ISSUE_OOO_FALLBACK` default block.
- `run.sh` is the serial rtlsim runner, with an `EXTRA_CONFIGS` env var.
- `summarize.py` parses the logs, joins them with the baseline CSVs and prints the tables below.
- Raw logs go to `logs/` and are not committed.

## 3. Verification

| Check | Result |
|---|---|
| Knob off (default) reproduces baseline cycles, rtlsim | **Exact** at 4 points: vecadd (4 warps, W=4) 1161, conv3 (8 warps, W=4) 143532, ooo_bench m0 (8 warps, W=4) 25539, sgemv (8 warps, W=2) 102002 (`priority_rtlsim_off.csv`) |
| Knob off, SimX | sgemv (8 warps, W=4) 103923 cycles = baseline `simx_apps` |
| Knob off, hardware | Netlist from the cost flow at (4 warps, W=4, fb0) is **hash-identical** to the baseline (`2129b9b8…`) |
| `ooo_hazard`, rtlsim, knob on, W=4 | PASS at 1 warp (issue_ooo=10) and 4 warps (issue_ooo=50) |
| Sweep correctness | 60/60 runs pass; retired instructions identical to baseline in every run |
| Cost-flow RTL testbench (9 cases) | pass for (4, 4, fb1) and (8, 4, fb1) |
| SimX knob on | builds; sgemv (8 warps, W=4) passes, 105353 cycles (0.986× of the same W with the knob off; rtlsim: 0.978×) |

## 4. Results (rtlsim, knob on)

Setup: 1 core, 4 threads per warp, `--perf=1`. sgemm runs with `-n32`; ooo_bench with `-s32 -c1`.
Baselines come from `ooo_sweep_wt/docs/ooo_sweep/{rtl_bench,rtl_apps}` (same base commit).
Raw rows are in `priority_rtlsim.csv`.

**Speedup vs baseline W=1.** Each cell reads: baseline window → **fallback** (fallback ÷ baseline at the same W).

| job | warps | W=2 | W=4 |
|---|---:|---:|---:|
| m0 (stream) | 2 | 1.367 → **1.367** (1.000) | 1.367 → **1.367** (1.000) |
| m0 | 4 | 1.293 → **1.292** (1.000) | 1.297 → **1.299** (1.002) |
| m0 | 8 | 1.082 → **1.093** (1.011) | 1.104 → **1.104** (1.000) |
| m2 (sync) | 2 | 1.365 → **1.365** (1.000) | 1.365 → **1.365** (1.000) |
| m2 | 4 | 1.135 → **1.135** (1.000) | 1.136 → **1.136** (1.000) |
| m2 | 8 | 1.150 → **1.151** (1.001) | 1.153 → **1.151** (0.998) |
| vecadd | 2 | 1.024 → **1.021** (0.998) | 1.023 → **1.023** (1.000) |
| vecadd | 4 | 1.056 → **1.033** (0.979) | 1.047 → **1.047** (1.000) |
| vecadd | 8 | 1.009 → **1.022** (1.013) | 1.021 → **1.013** (0.992) |
| sgemm | 2 | 1.000 → **1.000** (1.000) | 1.000 → **1.000** (1.000) |
| sgemm | 4 | 0.998 → **1.003** (1.005) | 0.998 → **0.999** (1.001) |
| sgemm | 8 | 1.041 → **1.030** (0.990) | 1.034 → **1.037** (1.003) |
| sgemv | 2 | 1.069 → **1.066** (0.998) | 1.098 → **1.098** (1.000) |
| sgemv | 4 | 1.035 → **1.062** (1.026) | 1.020 → **1.137** (1.115) |
| sgemv | 8 | 0.976 → **0.971** (0.995) | 0.963 → **0.942** (0.978) |
| dotproduct | 2 | 1.021 → **1.021** (1.000) | 1.021 → **1.021** (1.000) |
| dotproduct | 4 | 1.032 → **1.032** (1.000) | 1.032 → **1.032** (1.000) |
| dotproduct | 8 | 1.026 → **1.027** (1.001) | 1.018 → **1.019** (1.002) |
| conv3 | 2 | 1.000 → **1.000** (1.000) | 1.000 → **1.000** (1.000) |
| conv3 | 4 | 1.004 → **1.006** (1.002) | 1.010 → **1.011** (1.001) |
| conv3 | 8 | 0.977 → **0.986** (1.008) | 0.977 → **0.978** (1.001) |
| stencil3d | 2 | 1.000 → **1.000** (1.000) | 1.000 → **1.000** (1.000) |
| stencil3d | 4 | 1.003 → **1.005** (1.003) | 0.991 → **0.993** (1.001) |
| stencil3d | 8 | 1.022 → **1.023** (1.001) | 1.037 → **1.035** (0.998) |
| relu | 2 | 1.000 → **1.000** (1.000) | 1.000 → **1.000** (1.000) |
| relu | 4 | 1.000 → **1.000** (1.000) | 1.000 → **1.000** (1.000) |
| relu | 8 | 0.997 → **1.003** (1.007) | 1.001 → **1.007** (1.005) |
| madmax | 2 | 1.008 → **1.008** (1.000) | 1.008 → **1.008** (1.000) |
| madmax | 4 | 1.000 → **1.000** (1.000) | 1.000 → **1.000** (1.000) |
| madmax | 8 | 1.000 → **1.000** (1.000) | 1.000 → **1.000** (1.000) |

**Geomean over the 8 regression apps** (speedup vs baseline W=1)

| warps | W | baseline window | fallback | fallback ÷ baseline same W | same, without sgemv |
|---:|---:|---:|---:|---:|---:|
| 2 | 2 | 1.0150 | 1.0144 | 0.9994 | 0.9997 |
| 2 | 4 | 1.0183 | 1.0183 | 1.0000 | 1.0000 |
| 4 | 2 | 1.0157 | 1.0175 | 1.0017 | 0.9983 |
| 4 | 4 | 1.0122 | 1.0266 | **1.0142** | 1.0005 |
| 8 | 2 | 1.0057 | 1.0075 | 1.0018 | 1.0028 |
| 8 | 4 | 1.0060 | 1.0033 | 0.9973 | 1.0001 |

**How much OoO the fallback suppresses** (issue_ooo, baseline same W → fallback; selected rows. All rows are
printed by `summarize.py`.)

| job | warps | W | issue_ooo | avg load latency |
|---|---:|---:|---:|---:|
| m0 | 8 | 2 | 5153 → 1818 | 86.9 → 86.1 |
| m0 | 8 | 4 | 5276 → 1581 | 93.7 → 76.8 |
| m2 | 8 | 4 | 9476 → 9436 | 188.8 → 194.0 |
| sgemv | 8 | 4 | 5371 → 5232 | 15.9 → 16.0 |
| conv3 | 8 | 4 | 10888 → 10082 | 10.9 → 10.8 |
| stencil3d | 8 | 4 | 295943 → 207972 | 12.7 → 12.8 |
| sgemm | 8 | 4 | 16178 → 15263 | 10.2 → 10.3 |

**Diagnostic: in-order core with the window's extra buffering** (W=1, IBUF_SIZE=8, knob off, 8 warps;
`priority_rtlsim_diag_1i8.csv`). Cycles:

| app | baseline W=1 | W=1, IBUF 8 | baseline W=4 | fallback W=4 |
|---|---:|---:|---:|---:|
| sgemv | 99,545 | 98,608 | 103,358 | 105,677 |
| conv3 | 140,254 | 147,492 | 143,532 | 143,365 |
| vecadd | 782 | 782 | 766 | 772 |

## 5. Cost (ASAP7, FIFO + scoreboard block, 800 MHz netlist, nominal I/O)

Data: `cost/cost_matrix.csv` and `cost/results/`. Baseline rows come from `ooo_sweep/cost/cost_matrix.csv`.

| design | area µm² | cells | FFs | Fmax SS / TT / FF (MHz) | TT setup slack @800 |
|---|---:|---:|---:|---:|---:|
| 4 warps, W=4, baseline | 4,895.1 | 50,017 | 4,946 | 1036 / 1568 / 2177 | +0.600 ns |
| 4 warps, W=4, knob off (this branch) | 4,895.1 (hash-identical) | 50,017 | 4,946 | 1036 / 1568 / 2177 | +0.600 ns |
| 4 warps, W=4, **fallback** | 4,897.2 (+0.04%) | 50,294 | 4,946 | **965 / 1453 / 2010** (−6.9 / −7.3 / −7.7%) | +0.551 ns |
| 8 warps, W=4, baseline | 10,263.2 | 107,221 | 9,750 | 863 / 1294 / 1798 | +0.468 ns |
| 8 warps, W=4, **fallback** | 10,142.3 (−1.2%) | 106,634 | 9,750 | **809 / 1212 / 1670** (−6.3 / −6.3 / −7.1%) | +0.417 ns |

- Area is unchanged within mapping noise, and the flop count is identical. The 8-warp design comes out 1.2%
  *smaller*, which is ABC variance.
- The worst register-to-register path gets about 50 ps longer at both sizes, and Fmax drops 6–8% at every corner.
- Both designs still close at 800 MHz SS. (8 warps, W=4) is left with 14 ps of SS slack and now falls below
  the baseline (8 warps, W=1) SS Fmax of 824 MHz.
- The netlist is flattened and its wires are anonymized, so we can't prove the extra delay comes from the new
  request mask. A plausible mechanism is the OR-reduce plus mux in front of `out_arb`: the grant drives the
  window's hold/fire select (§2.3 of the architecture note).
- If this mattered, the fix would be to register `|inorder_req` one cycle early, at the price of a one-cycle-stale
  priority.

## 6. Verdict

**In-order-first priority doesn't fix the 8-warp losses, and its single big gain looks like a scheduling
artifact.**

- Across 60 runs it is performance-neutral. The 8-app geomean vs baseline at the same W is
  0.997–1.002 at every (warps, W) point except (4 warps, W=4). That point gains 1.4%, all from sgemv
  (122,635 vs 136,794 cycles, 1.115×). Without sgemv every point is within ±0.3%.
- The targeted cases don't improve:
  - sgemv at 8 warps gets *worse*: 0.995× at W=2, 0.978× at W=4 (SimX agrees: 0.986×).
  - conv3 at 8 warps is unchanged at W=4 (1.001×) and up only 0.8% at W=2.
- The reason the hypothesis fails is that the fallback rarely changes who issues. issue_ooo for the apps drops
  only 1–9% (stencil3d 8 warps excepted: −30%, with no change in cycles).
  - So in these apps OoO picks almost always happen in cycles with no in-order candidate, and they weren't
    displacing other warps.
  - Streaming m0 at 8 warps does see 70% of its OoO issues removed (5276 → 1581) and a lower load latency,
    yet throughput is identical. Those OoO issues were redundant with warp switching, but also harmless.
- The diagnostic points elsewhere for the remaining losses:
  - conv3's 8-warp slowdown is reproduced, and made worse (0.95×), by adding buffering alone: in-order W=1
    with IBUF=8. It's a buffering and fetch effect, not OoO contention.
  - sgemv's slowdown is not explained by buffering (IBUF=8 is 1% faster) or by arbitration priority.
- The cost is a 6–8% Fmax loss for this block, for no area change.

We don't recommend the knob. The "allow OoO only when ≤ k warps are ready" variant wasn't tried: k=0 (this
design) already barely changes the issue stream, so any k > 0 would land between it and the baseline.
