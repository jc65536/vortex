# Alternative front end: non-speculative early fetch unlock

CS254A, per-warp OoO issue project. Branch `alt-fetch` (based on `ooo-sweep`). RTL only; SimX is unchanged.

**Problem.** At 1–2 warps a warp is fetch-bound. After each fetch the scheduler stalls the warp until decode
unlocks it, so the warp gets at most one instruction every ~9 cycles. Below 4 warps, the issue window helped
only because it added buffer space. Its OoO-specific gain at 1 warp was 1.00×.

**Result.** Fetch can predecode the I-cache word and unlock the warp itself for opcodes that are never control
instructions. This stays non-speculative and costs about 2 µm² (under 0.2% of scheduler + fetch). It removes
2 of the 9 cycles per fetch. On its own (W=1) it beats the W=2 window on the regression apps (geomean
1.12× vs 1.015× at 1 warp), but not on the synthetic streaming benchmark (1.095× vs 1.163×). Combined with the
window, the gains multiply: stream at 1 warp reaches 1.47×, against 1.16× for the window alone. It also turns
the window's 1-warp OoO-specific gain from 1.00× into 1.17–1.18×.

## 1. Mechanism

### 1.1 The loop being shortened (measured)

Traced with `--debug=1` on ooo_bench m0, 1 warp, W=1 (rtlsim; `fetch_loop.py`, output in `fetch_loop.txt`).
Trace timestamps are half-cycles. Only back-to-back sequential fetches are counted.

| step (baseline) | cycles |
|---|---:|
| scheduler picks warp → `out_buf` (registered) → fetch request accepted | 1 |
| fetch `req_buf` (registered) + I-cache hit | 6 (req → rsp) |
| response → decode's registered `decode_sched_if.unlock` | 1 |
| `stalled_warps` register → next pick | 1 |
| **loop** | **9** |

| `VX_CFG_FETCH_EARLY_UNLOCK` | loop (mode) | rsp → next pick | mean incl. misses/stalls |
|---|---:|---:|---:|
| 0 (baseline) | 9 | 2 | 10.74 |
| 1: unlock from fetch, through the `stalled_warps` register | **8** | 1 | 10.26 |
| 2: also bypass into the same-cycle warp select | **7** | 0 | 9.77 |

Level 1 removes only the decode register, 1 cycle (11% of the loop). That is the "obvious candidate", and it is
small. So level 2 also feeds the unlock straight into `ready_warps`, removing the `stalled_warps` register from
the loop. What is left (2 pipeline registers + a 5-cycle I-cache) is the floor for any scheme that waits for the
instruction word. Going below it means fetching PC+4 before the word for PC has come back. That is speculation:
the PC+4 request would be wrong-path whenever PC turns out to be a branch. A "second fetch slot used only when
predecode says non-control" is equivalent to level 1/2, because the predecode result only exists once the word
returns. So level 2 is the cheapest non-speculative option that gains more than level 1, and it is the
configuration used for the sweep. Level 1 is kept as an ablation.

### 1.2 Predecode and correctness argument

`fetch_predecode_safe(instr)` in `VX_gpu_pkg.sv` is a whitelist on `instr[6:0]`: LUI, AUIPC, loads/stores (int
and FP), OP/OP-IMM(/W), FENCE, AMO, all FP compute opcodes, and SYSTEM with `funct3 != 0` (CSR ops). Each of
these has `is_wstall = 0` in every `VX_decode` path. Everything else stays on the baseline path, including:

- branches, JAL, JALR, and ECALL/EBREAK/MRET;
- every custom opcode (EXT1–4: TMC, WSPAWN, SPLIT, JOIN, BAR, PRED, WSYNC, the RTU ops, and also non-stalling
  ones such as VOTE/SHFL).

So the whitelist is a *subset* of the non-control set, which makes the scheme safe in both directions:

- **Non-speculative:** the warp is never released before a control instruction resolves. Any instruction with
  `is_wstall = 1` fails predecode, so it waits for execute exactly as before.
- **No deadlock / double unlock:** decode now sends `unlock = ~is_wstall & ~predecode_safe`, recomputed from
  the same `fetch_if.data.instr`. Each non-control instruction is therefore unlocked exactly once:
  - by fetch, if it is on the whitelist;
  - by decode, if it is not (for example VOTE).

  Without this suppression, at level 2 decode's late unlock would release a warp whose next fetch is already in
  flight. The negative test below shows the checker catching this.
- **One request in flight per warp is preserved:**
  - The unlock fires only on response *fire* (`rsp_valid && rsp_ready`). A back-pressured response therefore
    never lets a second request alias the per-warp `tag_store` entry.
  - At level 2, a warp picked in the same cycle is re-stalled by `schedule_fire`, which is applied last in the
    next-state logic.
  - A simulation-only checker in `VX_fetch` (`dbg_inflight`) asserts that no warp ever has two requests
    outstanding.
- **Scope:** the knob is forced to 0 when `VX_CFG_EXT_C_ENABLE` is set. With compressed instructions the
  decompressor can return half an instruction, and PC advance moves to decode.

### 1.3 Diff summary (`git diff ooo-sweep -- hw VX_config.toml`, about 95 lines)

| file | change |
|---|---|
| `VX_config.toml` | `VX_CFG_FETCH_EARLY_UNLOCK = 0` (0 off / 1 / 2) |
| `hw/rtl/VX_gpu_pkg.sv` | `FETCH_EARLY_UNLOCK` localparam (0 under RVC) and the `fetch_predecode_safe()` function |
| `hw/rtl/interfaces/VX_schedule_if.sv` | `unlock_valid` / `unlock_wid` from fetch back to the scheduler (tied to 0 when off) |
| `hw/rtl/core/VX_fetch.sv` | drive the unlock on response fire + predecode; simulation-only one-in-flight checker |
| `hw/rtl/core/VX_decode.sv` | suppress decode's unlock for instructions fetch already unlocked |
| `hw/rtl/core/VX_scheduler.sv` | clear `stalled_warps_n`; level 2 masks the unlocked warp out of `stalled_warps` in `ready_warps`; timeout enable |

## 2. Verification

| check | result |
|---|---|
| Knob off = baseline, cycle-exact | ooo_bench m0 1w W1 **16635**, m2 2w W2 **15036**, m1 4w W1 **18255**, vecadd 1w W1 **4244**: all identical to the `ooo-sweep` CSVs |
| `ooo_hazard`, warps 1, W=1 and W=2 | PASS at level 1 and level 2 (also 4 warps, level 2) |
| 8 regression apps, level 2, warps {1,2,4} × W {1,2} | all PASS. stencil3d at 1 warp fails to launch, the known baseline limit; it is excluded as in the baseline. Retired-instruction counts are identical to baseline in every run (ooo_bench too) |
| 8 apps, level 1, W=1, warps {1,2,4} | all PASS |
| Control-heavy apps, level 2 (4 warps, W=1 and W=2; 1 warp, W=2) | `diverge`, `diverge_loop` (split/join/tmc divergence), `wsync`, `async_barrier`: all PASS |
| One-outstanding-fetch checker (debug builds, where `RUNTIME_ASSERT` is live; NDEBUG builds compile it out) | silent on ooo_hazard 1w/4w W2, diverge_loop 4w W1, ooo_bench m0 1w W2. Cycles are identical to the non-debug runs |
| Negative test: decode suppression removed, level 2 | the checker fires on the first such fetch (`two fetches in flight for wid=0`), so it is effective. RTL restored afterwards |

Control-flow apps get faster too, because their non-branch instructions still fetch sooner (level 2 vs knob
off, same W):

| | diverge 4w | diverge_loop 4w | wsync 4w | async_barrier 4w | ooo_hazard 1w |
|---|---:|---:|---:|---:|---:|
| W=1 | 1.073 | 1.072 | 1.100 | 1.084 | 1.066 |
| W=2 | 1.089 | 1.080 | 1.100 | 1.077 | 1.069 |

## 3. Results (rtlsim, 1 core, 4 threads, L1 only)

Baseline numbers are `ooo_sweep_wt/docs/ooo_sweep/{rtl_bench,rtl_apps}` (same base commit). In the result
cells below, "u2" means level 2. Each u2 cell gives two speedups: **vs baseline W=1 / vs baseline same W**.

### 3.1 ooo_bench (`bench_rtlsim.csv`)

**stream (m0)**

| warps | base W=2 | base W=4 | u2 W=1 | u2 W=2 | u2 W=4 |
|---|---:|---:|---:|---:|---:|
| 1 | 1.163 | 1.163 | 1.095 / 1.095 | **1.466** / 1.261 | 1.466 / 1.261 |
| 2 | 1.367 | 1.367 | 1.056 / 1.056 | **1.718** / 1.257 | 1.718 / 1.257 |
| 4 | 1.293 | 1.297 | 1.031 / 1.031 | **1.463** / 1.132 | 1.308 / 1.009 |

**sync (m2)**

| warps | base W=2 | base W=4 | u2 W=1 | u2 W=2 | u2 W=4 |
|---|---:|---:|---:|---:|---:|
| 1 | 1.157 | 1.157 | 1.092 / 1.092 | **1.447** / 1.251 | 1.447 / 1.251 |
| 2 | 1.365 | 1.365 | 1.097 / 1.097 | **1.704** / 1.248 | 1.704 / 1.248 |
| 4 | 1.135 | 1.136 | 1.024 / 1.024 | 1.151 / 1.014 | 1.154 / 1.016 |

**chase (m1)**

| warps | base W=2 | base W=4 | u2 W=1 | u2 W=2 | u2 W=4 |
|---|---:|---:|---:|---:|---:|
| 1 | 1.078 | 1.173 | 1.082 / 1.082 | 1.154 / 1.070 | **1.286** / 1.096 |
| 2 | 1.063 | 1.369 | 1.044 / 1.044 | 1.096 / 1.031 | 1.214 / 0.886 |
| 4 | 1.001 | 1.040 | 1.019 / 1.019 | 1.029 / 1.028 | 1.112 / 1.069 |

Level 1 ablation (vs base W=1): stream 1w W1 1.045, W2 1.297; sync 1w W1 1.044, W2 1.285; chase 1w W1 1.039,
W2 1.115. The full grid is in the CSV. Level 1 captures roughly half of level 2's gain.

**OoO-specific gain with early unlock.** This uses the in-order control with *more* capacity (W=1, IBUF_SIZE=8;
W=2 has 5 slots), so the ratio is conservative.

| | base W=2 vs base 1i8 | **u2 W=2 vs u2 1i8** |
|---|---:|---:|
| stream 1 warp | 1.000 | **1.181** |
| stream 2 warps | 1.012 | **1.192** |
| sync 1 warp | 1.000 | **1.172** |
| sync 2 warps | 1.040 | **1.249** |
| chase 1 warp | 0.919 | 0.938 |
| chase 2 warps | 0.780 | 0.754 |

Chase is capacity-bound with nothing to reorder, so the 8-slot control wins there. Before this change, the
window's 1-warp gain was pure buffering. With early unlock, fetch refills the window fast enough that
reordering itself becomes worth 1.17–1.25× at 1–2 warps.

### 3.2 Regression apps (`apps_rtlsim.csv`)

Geomean over 7 apps (stencil3d excluded, as in the baseline: it cannot launch at 1 warp):

| warps | base W=2 vs base W=1 | u1 W=1 vs base W=1 | **u2 W=1 vs base W=1** | u2 W=2 vs base W=1 | u2 W=2 vs base W=2 |
|---|---:|---:|---:|---:|---:|
| 1 | 1.015 | 1.059 | **1.119** | 1.147 | 1.131 |
| 2 | 1.017 | 1.055 | **1.113** | 1.143 | 1.124 |
| 4 | 1.018 | 1.038 | **1.068** | 1.103 | 1.083 |

Per app, u2 vs baseline at the same W:

| app | 1w W1 | 1w W2 | 2w W1 | 2w W2 | 4w W1 | 4w W2 |
|---|---:|---:|---:|---:|---:|---:|
| vecadd | 1.138 | 1.163 | 1.124 | 1.143 | 1.072 | 1.068 |
| sgemm -n32 | 1.246 | 1.247 | 1.246 | 1.248 | 1.137 | 1.230 |
| sgemv | 1.116 | 1.137 | 1.099 | 1.116 | 1.014 | 1.022 |
| dotproduct | 1.090 | 1.105 | 1.084 | 1.101 | 1.074 | 1.089 |
| conv3 | 1.177 | 1.202 | 1.171 | 1.198 | 1.128 | 1.139 |
| stencil3d | n/a | n/a | 1.210 | 1.251 | 1.150 | 1.152 |
| relu | 1.079 | 1.079 | 1.079 | 1.079 | 1.055 | 1.053 |
| madmax | 1.001 | 1.001 | 1.001 | 1.000 | 1.000 | 1.000 |

madmax is compute-bound on long-latency FP/SFU ops, so the front end is not its limit.

## 4. Cost

The change is outside the ibuffer + scoreboard boundary of `docs/ooo_sweep/cost`. So VX_scheduler + VX_fetch
were synthesized together (`cost/VX_frontend_cost_top.sv`, all interfaces flattened to ports) with exactly the
same Yosys/ABC + OpenSTA settings: ASAP7, TT mapping at 800 MHz, nominal I/O, STA sweep at TT/SS/FF
(`cost/frontend_cost.py`, which reuses `cost_flow.py`'s synth/STA/parse code verbatim).

| warps | knob | area µm² | Δ area | FFs | Fmax TT / SS / FF (MHz) |
|---|---|---:|---:|---:|---|
| 1 | 0 | 988.63 | – | 1744 | 1698 / 1131 / 2361 |
| 1 | 1 | 990.55 | +1.93 | 1744 | 1698 / 1131 / 2357 |
| 1 | 2 | 990.54 | +1.91 | 1744 | 1698 / 1131 / 2356 |
| 2 | 0 | 1708.25 | – | 2690 | 1393 / 863 / 1982 |
| 2 | 1 | 1708.83 | +0.58 | 2690 | 1393 / 863 / 1972 |
| 2 | 2 | 1708.59 | +0.34 | 2690 | 1393 / 863 / 1971 |
| 4 | 0 | 3323.99 | – | 4566 | 1115 / 744 / 1538 |
| 4 | 1 | 3325.12 | +1.12 | 4566 | 1110 / 739 / 1533 |
| 4 | 2 | 3326.19 | +2.20 | 4566 | 1129 / 751 / 1561 |

- **Area:** +0.3 to +2.2 µm² and zero flip-flops. The level-1 unlock reuses the existing `stalled_warps`
  register. VX_decode is outside this boundary. Its only addition is one more copy of the same 7-bit predecode
  plus an AND on an existing flop's input, estimated at ≤ 2 µm² from the deltas above. **Total ≈ 2–4 µm² per
  core**, independent of W. For comparison, the W=2 window adds 240 / 485 / 940 µm² at 1 / 2 / 4 warps
  (`ooo_sweep/cost`).
- **Fmax:** the block's critical path is unchanged; differences are ±1% mapping noise. At 4 warps the block
  already misses 800 MHz at SS with the knob off.
- **New path (`cost/rsp_path_tt.txt`)** from the I-cache response inputs, TT, 1.25 ns period, ideal 5% input
  delay:

  | warps | level 1 slack | level 2 slack |
  |---|---:|---:|
  | 1 | 0.88 ns | 0.81 ns |
  | 2 | 0.87 ns | 0.74 ns |
  | 4 | 0.82 ns | 0.52 ns |

  - Level 1 ends at the `stalled_warps` flop: about 0.3–0.4 ns of logic.
  - Level 2 runs through predecode → `ready_warps` → priority encoder → `out_buf` input: about 0.67 ns of logic
    at 4 warps.
  - Neither path is critical inside this block. In a full core, though, the I-cache data and `fetch_if.ready`
    (from the ibuffer) arrive late, so level 2 is the option that needs a real timing check at 8+ warps.
    Level 1 is timing-safe.

## 5. Verdict

On the regression apps, non-speculative early unlock at W=1 already beats the issue window: geomean 1.119× at
1 warp and 1.068× at 4 warps, against 1.015–1.018× for W=2. It does so at about 1% of the window's area.

On the synthetic miss benchmark it does *not* match W=2 alone: 1.095× vs 1.163× (stream) and 1.092× vs 1.157×
(sync) at 1 warp. There, the warp mostly waits with a full buffer behind a 44-cycle miss, and only extra
capacity hides that wait.

The two compose well beyond multiplicatively: u2 + W=2 reaches 1.466× (stream) and 1.447× (sync) at 1 warp,
against 1.163 × 1.095 = 1.27× predicted. At 2 warps it reaches 1.718× and 1.704×. The window's OoO-specific gain
at 1 warp rises from 1.00× to 1.17–1.18×, measured against an in-order control with more buffering. W=4 adds
nothing over W=2, except on chase (1.286×), which is capacity-bound.

The faster fetch is what makes the window pay off at low occupancy. The recommended design is therefore early
unlock (level 2, or level 1 if the same-cycle path is a timing concern; level 1 keeps about half the gain) plus a
W=2 window.

## 6. Caveats

- rtlsim only, at 1 core with 4 threads and L1 only. SimX does not model the knob: its fetch/decode is
  structured differently (decode latch plus ibuffer capacity check), so a mirror would need separate parity work.
- The saving is a fixed 1–2 cycles per I-cache *hit*. It shrinks with a longer I-cache, and it does nothing for
  I-cache misses or for warps waiting on a branch.
- Not measured at 8 warps (fetch is not the bottleneck there). Level 2's combinational path grows with the warp
  count.
- The odd memory-timing effects in the baseline sweep show up here too, for example chase 2w W4
  (0.886× vs base W4) and stream 4w W4 below W2. They are not root-caused.

## 7. Files and reproduction

| file | contents |
|---|---|
| `bench_rtlsim.csv` | every ooo_bench run: mode, warps, W (or `1i8`), unlock level, pass, instrs, cycles, baseline cycles, speedups |
| `apps_rtlsim.csv` | regression apps (level 2 W1/W2, level 1 W1), joined with baseline |
| `verify_rtlsim.csv` | knob-off spot check, ooo_hazard and control-flow apps (knob off and on) |
| `tables.txt` | output of `tabulate.py` |
| `fetch_loop.txt`, `fetch_loop.py` | per-fetch loop measurement from debug traces |
| `cost/frontend_cost.csv`, `cost/results/`, `cost/rsp_path_tt.txt` | synthesis/STA results |
| `run_bench.sh`, `run_apps.sh`, `verify.sh`, `sweep.sh`, `post.sh`, `ctrl.sh` | runners (inside `vortex-dev`) |
| `cost/frontend_cost.py`, `cost/VX_frontend_cost_top.sv`, `cost/run_cost.sh`, `cost/rsp_path.tcl` | cost flow |

Build: `mkdir build_rtl && cd build_rtl && ../configure --xlen=32 --tooldir=/opt/vortex-tools`, set
`THIRD_PARTY_DIR ?= /vortex/third_party` in `config.mk`, then `make -C sw/kernel && make -C sw/runtime/stub`.
Run a single point with `CONFIGS="-DVX_CFG_FETCH_EARLY_UNLOCK=2 -DVX_CFG_ISSUE_WINDOW_SIZE=2" ./ci/blackbox.sh --driver=rtlsim ...`.
Tables: `python3 tabulate.py logs <ooo_bench_rtlsim.csv> <apps_rtlsim.csv>`. Raw logs (`logs/`) aren't committed.
