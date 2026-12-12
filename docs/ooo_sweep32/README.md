# OoO Issue Window: Warps × W Sweep of the Latest Design (1–32 warps)

CS254A Project #3. This sweep repeats [../ooo_sweep/README.md](../ooo_sweep/README.md) ("pre-opt") on the
latest merged design and extends it to 16 and 32 warps.

- **Design**: the merged branch ([../ooo_merged/summary.md](../ooo_merged/summary.md)) with the
  **area-reduced `VX_issue_window`**, `VX_CFG_IBUF_SIZE=4`, early fetch unlock **off** (`VX_CFG_FETCH_EARLY_UNLOCK=0`).
  The only hardware difference from pre-opt is the area-reduced window.
- **warps** ∈ {1, 2, 4, 8, 16, 32} × **W** ∈ {1, 2, 4, 8, 12}. `ISSUE_WIDTH = up(warps/16)`, so 32 warps
  has 2 issue slices of 16 warps; every other point has one slice.
- **Equal-buffering in-order controls** (W=1, larger IBUF):
  - SimX: 1i5 / 1i7 / 1i11 / 1i15, the exact capacity of W = 2 / 4 / 8 / 12 (IBUF 4 + W − 1);
  - rtlsim: 1i8 and 1i16, since RTL needs a power of 2. W=2,4 are paired with 1i8; W=8,12 with 1i16.
- **Workloads**:
  - ooo_bench (`-s32`) in modes stream (m0), chase (m1), sync (m2), and hetero with compute multiplier 1 and 2
    (m3 `-c1`/`-c2`, no 1-warp point);
  - regression apps vecadd, sgemm (`-n32`), sgemv, dotproduct, conv3, stencil3d, relu, madmax.
- 1 core, 4 threads per warp, L1 only, `--perf=1`. Cost: ASAP7, Yosys/ABC + OpenSTA, FIFO + scoreboard block,
  same flow as pre-opt.

| Part | Runs | Result |
|---|---:|---|
| SimX (bench + apps) | 492 | 487 pass; 5 = stencil3d at 1 warp (known launch limit, every W) |
| rtlsim (bench + apps) | 436 | 431 pass; same 5 stencil3d failures |
| Cost designs (warps 1–16 × 5 W) | 25 | 25/25. RTL testbench passes in every design |

**Checks**
- Retired instructions are identical across every W and control for all 75 (workload, warps) groups, on both
  drivers. SimX and rtlsim also retire identical counts in all 375 shared runs.
- **Every overlapping point (warps 1–8) reproduces pre-opt cycle for cycle.** This holds for all 281 rtlsim
  configs and all 317 SimX configs ([preopt_cmp.csv](preopt_cmp.csv)).
  - This is expected. The area-reduced window changes only how readiness is stored: per-entry busy bits, payload in
    fixed slots. Its issue decisions are unchanged ([../ooo_alt/README.md](../ooo_alt/README.md): "cycle-identical").
  - So all of the latest design's benefit at warps ≤ 8 is area.
- The W=1 netlists are byte-identical to pre-opt at 1–8 warps, since W=1 has no window.
- (4 warps, W=2) reproduces the recorded `ooo_alt/area` netlist hash (`25769c0e…`).

Performance below is rtlsim (the reference). SimX agreement is in §5.

## 1. Headline

1. **The area-reduced window cuts the window's area by 14–24% of the block, with no change in cycles.**
   - Savings vs pre-opt: 14–15% at W=2, 18–20% at W=4, 22–24% at W=8–12.
   - The window now costs about 100–120 µm² per warp at W=2 (pre-opt ~240) and ~810–830 at W=8.
2. **W=2 still captures almost all of the window's gain, and W>4 buys nothing.**
   - Stream: 1.16× / 1.37× / 1.29× / 1.08× / 1.11× at 1 / 2 / 4 / 8 / 16 warps.
   - Regression apps: only +0.5–1.6% geomean.
3. **At 32 warps (2 slices × 16 warps) the window hurts.**
   - Stream reaches 0.97× at W=2 and 0.79× at W=12; sync 0.82× → 0.72×.
   - SimX shows the same direction for stream and sync, at a different magnitude.
   - Apps are flat (0.996–1.000×).
4. **Adding warps still beats adding a window at equal area, up to 8 warps.** It no longer holds from 8 to 16 warps on memory-bound kernels.

   | ≈ equal area (µm²) | stream | sync | apps (7) |
   |---|---:|---:|---:|
   | 1 warp W=8 (1,496) vs 2 warps W=1 (1,286) | 1.16 vs **1.69** | 1.16 vs **1.68** | 1.01 vs **1.93** |
   | 2 warps W=8 (2,929) vs 4 warps W=1 (2,634) | 2.31 vs **3.47** | 2.30 vs **3.08** | 1.97 vs **3.46** |
   | 4 warps W=8 (5,867) vs 8 warps W=1 (5,555) | 4.51 vs **4.72** | 3.50 vs **3.71** | 3.56 vs **4.90** |
   | 8 warps W=8 (12,183) vs 16 warps W=1 (11,179) | **5.21** vs 4.67 | 4.28 vs **4.53** | 4.90 vs **5.50** |

   Values are throughput (bench, ×1 warp W=1) or geomean speedup (7 apps) vs 1 warp W=1.
   - 16 warps W=1 streams no faster than 8 warps W=1 (4.67 vs 4.72). Memory bandwidth saturates, so the window's
     extra memory-level parallelism (8 warps W=4: 5.21) wins there.
5. **The cheaper W=2 is now on the performance/area Pareto front at 1–8 warps** (and at 16 warps for apps and sync) ([figs/perf_vs_area](figs/perf_vs_area.pdf)).
   - Stream front: (1,1) (1,2) (2,1) (2,2) (4,1) (4,2) (4,4) (8,1) (8,2) (8,4) (16,4).
   - Apps front: (1,1) (1,2) (2,1) (2,2) (2,4) (4,1) (4,2) (8,1) (8,2) (16,1) (16,2). The W=2 gains there are ≤ 2%.
   - Stream throughput per area is now ≥ 1.0 at W=2 for 1–4 warps (1.01 / 1.06 / 1.01 ×(1,1)); pre-opt it was 0.86 at 1 warp.
6. **The area saving costs Fmax at W ≥ 4.**
   - SS Fmax is below pre-opt at every W ≥ 4. At 4 warps W=4: 939 vs 1036 MHz.
   - These designs miss 800 MHz at SS: 8 warps W=4 / 8 / 12 (797 / 791 / 700 MHz) and 16 warps W=4 / 8 / 12 (799 / 778 / 762).
   - W=2 meets 800 MHz SS at every warp count (lowest 804 MHz, 16 warps). TT and FF meet everywhere.

## 2. Performance tables (rtlsim)

**Speedup vs the same warp count at W=1**

| warps | stream W=2/4/8/12 | sync W=2/4/8/12 | chase W=2/4/8/12 | apps (8) W=2/4/8/12 |
|---|---|---|---|---|
| 1 | 1.16 / 1.16 / 1.16 / 1.16 | 1.16 / 1.16 / 1.16 / 1.16 | 1.08 / 1.17 / 1.17 / 1.17 | 1.015 / 1.015 / 1.015 / 1.015 (7 apps) |
| 2 | 1.37 / 1.37 / 1.37 / 1.37 | 1.37 / 1.37 / 1.37 / 1.37 | 1.06 / 1.37 / 1.34 / 1.34 | 1.015 / 1.018 / 1.018 / 1.018 |
| 4 | 1.29 / 1.30 / 1.30 / 1.30 | 1.14 / 1.14 / 1.14 / 1.14 | 1.00 / 1.04 / 1.09 / 1.27 | 1.016 / 1.012 / 1.025 / 1.023 |
| 8 | 1.08 / 1.10 / 1.10 / 1.08 | 1.15 / 1.15 / 1.15 / 1.15 | 1.02 / 1.04 / 1.05 / 1.05 | 1.006 / 1.006 / 1.005 / 1.006 |
| 16 | 1.11 / 1.13 / 1.13 / 1.12 | 1.15 / 1.17 / 1.17 / 1.17 | 1.01 / 1.01 / 1.01 / 1.02 | 1.005 / 1.002 / 1.000 / 0.996 |
| 32 | 0.97 / 0.92 / 0.83 / 0.79 | 0.82 / 0.72 / 0.72 / 0.72 | 1.00 / 1.00 / 1.00 / 1.00 | 1.000 / 0.999 / 0.996 / 0.996 |

hetero: `-c1` gives 1.24 / 1.26 / 1.08–1.09 / 1.02 / 1.04–1.05 at 2 / 4 / 8 / 16 / 32 warps (W ≥ 2).
`-c2` stays within 0.994–1.008 everywhere.

**Throughput relative to 1 warp, W=1** (stream / sync; apps = 7-app geomean speedup, fixed problem size)

| warps | stream W=1/2/4/8/12 | sync W=1/2/4/8/12 | apps W=1/2/4/8/12 |
|---|---|---|---|
| 1 | 1.00 / 1.16 / 1.16 / 1.16 / 1.16 | 1.00 / 1.16 / 1.16 / 1.16 / 1.16 | 1.00 / 1.01 / 1.01 / 1.01 / 1.01 |
| 2 | 1.69 / 2.31 / 2.31 / 2.31 / 2.31 | 1.68 / 2.30 / 2.30 / 2.30 / 2.30 | 1.93 / 1.97 / 1.97 / 1.97 / 1.97 |
| 4 | 3.47 / 4.49 / 4.50 / 4.51 / 4.51 | 3.08 / 3.50 / 3.50 / 3.50 / 3.50 | 3.46 / 3.52 / 3.51 / 3.56 / 3.55 |
| 8 | 4.72 / 5.10 / 5.21 / 5.21 / 5.11 | 3.71 / 4.27 / 4.28 / 4.28 / 4.29 | 4.90 / 4.92 / 4.91 / 4.90 / 4.91 |
| 16 | 4.67 / 5.20 / 5.29 / 5.29 / 5.24 | 4.53 / 5.21 / 5.29 / 5.29 / 5.29 | 5.50 / 5.51 / 5.48 / 5.46 / 5.44 |
| 32 | 7.75 / 7.50 / 7.10 / 6.39 / 6.14 | 6.34 / 5.22 / 4.56 / 4.59 / 4.59 | 6.59 / 6.59 / 6.58 / 6.56 / 6.56 |

**OoO vs the equal-buffering in-order control**, rtlsim. OoO-only = cycles(control) / cycles(W).
RTL controls hold ≥ the window's capacity, so these ratios are conservative.

| warps | stream W=2/4/8/12 | sync W=2/4/8/12 |
|---|---|---|
| 1 | 1.000 / 1.000 / 1.000 / 1.000 | 1.000 / 1.000 / 1.000 / 1.000 |
| 2 | 1.012 / 1.012 / 1.012 / 1.012 | 1.040 / 1.040 / 1.032 / 1.032 |
| 4 | 1.114 / 1.118 / 1.118 / 1.118 | 1.069 / 1.069 / 1.067 / 1.067 |
| 8 | 1.026 / 1.047 / 1.077 / 1.058 | 1.090 / 1.094 / 1.093 / 1.094 |
| 16 | 1.143 / 1.164 / 1.097 / 1.087 | 1.075 / 1.091 / 1.067 / 1.066 |
| 32 | 0.965 / 0.913 / 0.824 / 0.792 | 0.834 / 0.728 / 0.788 / 0.788 |

- At 1 warp on rtlsim, the whole window gain is extra buffering: the in-order control matches or beats W in every mode.
- The reordering itself is worth 1–16% at 2–16 warps.
- The SimX controls have exact capacity. Its OoO-only stream values are 1.21 / 1.05 / 1.00 / 1.00 at 1 warp for W = 2 / 4 / 8 / 12, with the same 32-warp collapse (0.58–0.80). See [tables.md](tables.md).

## 3. Cost tables (FIFO + scoreboard, ASAP7; no 32-warp data, the flow models one issue slice)

**Area, µm²: latest (pre-opt) and saving**

| warps | W=1 | W=2 | W=4 | W=8 | W=12 |
|---|---:|---:|---:|---:|---:|
| 1 | 688 (688) | 795 (928) −14.3% | 1,012 (1,252) −19.2% | 1,496 (1,959) −23.6% | 2,086 (2,735) −23.7% |
| 2 | 1,286 (1,286) | 1,504 (1,771) −15.1% | 1,950 (2,434) −19.9% | 2,929 (3,832) −23.6% | 4,121 (5,405) −23.8% |
| 4 | 2,634 (2,634) | 3,054 (3,574) −14.6% | 3,942 (4,895) −19.5% | 5,867 (7,721) −24.0% | 8,324 (10,881) −23.5% |
| 8 | 5,555 (5,555) | 6,518 (7,555) −13.7% | 8,413 (10,263) −18.0% | 12,183 (15,825) −23.0% | 17,094 (21,980) −22.2% |
| 16 | 11,179 | 12,770 | 16,846 | 24,280 | 34,067 |

Block growth over W=1 is now +14–17% at W=2, +47–52% at W=4, +117–128% at W=8 and +203–220% at W=12.
Pre-opt it was +36% / +86% / +190% / +300%.

**Fmax at SS, MHz: latest (pre-opt)**. 800 MHz is the mapping target.

| warps | W=1 | W=2 | W=4 | W=8 | W=12 |
|---|---:|---:|---:|---:|---:|
| 1 | 1136 (1136) | 1244 (1128) | 1099 (1109) | 1018 (1064) | 960 (1048) |
| 2 | 1154 (1154) | 1138 (1152) | 959 (1049) | 944 (1056) | 923 (983) |
| 4 | 936 (936) | 1058 (1091) | 939 (1036) | 848 (1010) | 913 (954) |
| 8 | 824 (824) | 865 (872) | **797** (863) | **791** (847) | **700** (832) |
| 16 | 812 | 804 | **799** | **778** | **762** |

TT Fmax ranges from 1065 to 1881 MHz. FF ranges from 1489 to 2613 MHz. All 25 designs meet 800 MHz at both
corners; see [combined.csv](combined.csv).

## 4. Latest vs pre-opt

- **Performance is identical.** All 598 overlapping runs (warps 1–8, every W, control and workload, both drivers)
  have the same cycle and instruction counts as `docs/ooo_sweep`.
  - So every pre-opt speedup table still holds for warps 1–8.
  - The latest-vs-pre-opt difference is purely cost.
- **Area**: −14% to −24% of the whole block for W ≥ 2, and unchanged at W=1 (identical netlists).
- **Fmax**: about the same at W=2 (−33 to +116 MHz). Lower at W ≥ 4 (up to −162 MHz at 4 warps W=8 and −132 MHz at
  8 warps W=12). The cause is the new writeback-`rd`-to-ready path ([../ooo_alt/README.md](../ooo_alt/README.md)).
- **Perf per area improves 16–32% for every W ≥ 2 point**, because cycles are unchanged and area drops.
  - At 1 warp W=2, stream throughput per area goes from 0.86 to 1.01 ×(1,1); see `stream_thr_per_area` in
    [combined.csv](combined.csv).
  - The equal-area conclusion (§1.4) still holds up to 8 warps. The window got cheaper, but not cheap enough to
    beat doubling the warps.

## 5. SimX vs rtlsim agreement (caveat)

The RTL warp arbiter in `VX_scoreboard` is a sticky matrix arbiter (`TYPE "M"`) when an issue slice has more than
8 warps; otherwise it is round-robin. SimX always models GTO. So the models diverge at 16 and 32 warps.
rtlsim is the reference above.

Each cell is the mean / max of |cycles(SimX)/cycles(rtlsim) − 1| over all runs at that warp count.

| warps | ooo_bench mean / max | apps mean / max | worst run |
|---|---|---|---|
| 1 | 3.6% / 12.6% | 0.2% / 0.5% | chase W=2 (+12.6%) |
| 2 | 1.4% / 6.1% | 0.6% / 2.4% | chase W=2 (−6.1%) |
| 4 | 1.0% / 5.0% | 1.3% / 4.5% | chase W=8 (+5.0%) |
| 8 | 8.3% / 19.4% | 2.4% / 6.6% | hetero -c2 W=8 (+19.4%) |
| 16 | 15.0% / 20.8% | 8.3% / 25.0% | vecadd W=12 (+25.0%) |
| 32 | 11.5% / 57.9% | 3.7% / 12.3% | stream W=4 (+57.9%; W=12 +35%) |

- **Up to 4 warps the models agree within a few percent**, and SimX ranks the W's the same way.
- **From 8 warps, SimX is consistently slower with the window on stream:**
  - 8 warps: SimX stream throughput falls 5.36 → 4.92 as W grows, while rtlsim rises 4.72 → 5.11;
  - this 8-warp divergence predates this sweep (pre-opt README §3) and is not the arbiter;
  - at 16 warps (1 slice, matrix arbiter), SimX/RTL = 1.03 at W=1, but 1.12–1.19 for W ≥ 2 on stream and sync.
- **SimX's app geomean** vs 1 warp W=1 is 5.02–5.15 at 16 warps vs rtlsim 5.44–5.50, and 6.53–6.64 at 32 vs 6.56–6.59.

## 6. Things that look odd (not root-caused)

- **The 32-warp window regression.** Stream 0.79× and sync 0.72× at W=12 on rtlsim; SimX shows the same direction.
  - 16 warps also has 16 warps per slice and the matrix arbiter, yet gains 1.11–1.17× there. So this is not simply the arbiter.
  - The 2-slice configuration is the obvious difference. Not investigated.
- **chase, 4 warps, W=12: 1.27× vs 1.09× at W=8.** Same as pre-opt (memory-timing effect, identical instruction count).
- **sgemv slows with W at 8–32 warps** (0.96–0.99×). relu at 16 warps W=8/12 is 0.95×.
- **16 warps W=1 streams no faster than 8 warps W=1** (4.67 vs 4.72). The bench is bandwidth-bound by then.

## 7. Files

| File | Contents |
|---|---|
| `scripts/{master,worker,run_cfg}.sh` | sweep driver: SimX → rtlsim → cost flow (repo-relative copy of what ran) |
| `tabulate.py` | stdlib parser: `perf_simx.csv`, `perf_rtlsim.csv`, `combined.csv`, `preopt_cmp.csv`, `tables.md` |
| `perf_{simx,rtlsim}.csv` | one row per run: driver, kind, workload, warps, spec, window, ibuf, instrs, cycles, ipc, passed, issue_ooo, load_lat |
| `combined.csv` | rtlsim perf per (warps, W) joined with area/seq-area/Fmax (TT/SS/FF), pre-opt area/Fmax, speedups, OoO-only ratios, perf/area |
| `preopt_cmp.csv` | every overlapping run vs `docs/ooo_sweep`: cycles and instrs side by side |
| `tables.md` | all generated tables, including per-app speedups and SimX controls |
| `figures.py`, `figs/` | `speedup_vs_w`, `cost_vs_w`, `perf_vs_area` (PDF + PNG) |
| `cost/` | cost flow, `cost_matrix.csv`, per-design `results/` |

Raw logs are not committed (`.ignore/sweep32/out`).

## 8. Reproducing

Run inside `vortex-dev` (repo at `/vortex`), with the `third_party/` submodules checked out:

```bash
docker exec vortex-dev bash -lc 'cd /vortex && TOOLDIR=/opt/vortex-tools nohup docs/ooo_sweep32/scripts/master.sh &'
```

The sweep took about 3 h on this host: SimX 23 min with 4 workers, rtlsim 60 min with 3 workers, cost 100 min.

- It writes logs to `$OUT` (default `.ignore/sweep32/out`) and the cost matrix to `cost/`.
- It uses build dirs `build_s32_{simx,rtlsim}_<i>` and `build_cost/sweep32`.
- `run_cfg.sh` skips any job whose log already shows `### EXIT: 0` and `PASSED!`, so a rerun resumes.

Then, on the host or in the container:

```bash
python3 docs/ooo_sweep32/tabulate.py            # [--logs <out dir>]
docker exec vortex-dev bash -lc 'cd /vortex && python3 docs/ooo_sweep32/figures.py'
```
