# Merged Design: Verification and Small Sweep

This branch merges the per-warp issue window with the three alternatives adopted in
[../ooo_alt/README.md](../ooo_alt/README.md):

- **early fetch unlock**: knob `VX_CFG_FETCH_EARLY_UNLOCK`, default 0;
- **equal-capacity split**: `VX_CFG_IBUF_SIZE=2` with `VX_CFG_ISSUE_WINDOW_SIZE=2`;
- **area-reduced `VX_issue_window`**: replaces the original window for all W > 1.

The alternatives were developed on separate branches, so this run checks two things. First, that they combine
correctly. Second, how the recommended combination performs.

Configs are written (IBUF, W, unlock). Results are rtlsim unless noted. Area is in [cost/summary.md](cost/summary.md).

## 1. Merge verification: every check matches exactly

| (IBUF, W, unlock) | workload | warps | expected | got |
|---|---|---:|---:|---:|
| default (4,1,0) | vecadd | 4 | 1216 | 1216 |
| (4,1,0) | ooo_bench m0 | 1 | 16635 | 16635 |
| (4,2,2) | vecadd | 1 | 3605 | 3605 |
| (4,2,2) | sgemm -n32 | 2 | 183886 | 183886 |
| (4,2,2) | conv3 | 2 | 345924 | 345924 |
| (4,2,2) | sgemv | 4 | 131918 | 131918 |
| (4,2,2) | ooo_bench m0 | 1 / 4 | 11343 / 13097 | 11343 / 13097 |
| (4,2,2) | ooo_bench m2 | 1 / 4 | 11943 / 19498 | 11943 / 19498 |
| (4,2,2) | ooo_hazard | 1 / 4 | PASS | PASS |
| (2,2,2) | ooo_hazard | 1 / 4 | PASS | PASS |

The (4,2,2) expected values come from `alt-fetch`, which still used the original window. Getting them exactly with
the area-reduced window confirms that the two changes combine without changing timing.

The default config reproduces the baseline. The synthesis flow also reproduces the recorded netlists byte for byte
(see cost/summary.md).

## 2. Sweep

Designs:

| Name | (IBUF, W, unlock) | Notes |
|---|---|---|
| **R2** | (2,2,2) | recommended |
| **R1** | (2,2,1) | early-unlock level 1, which stays timing-safe |
| references | (4,2,0), (2,2,0), (4,2,2) | taken from the earlier sweep CSVs |

All are measured at warps {1, 2, 4} on ooo_bench m0 (stream), m2 (sync) and 8 regression apps (60 new runs).

- 58 runs pass. The other 2 are stencil3d at 1 warp, which is the known launch limit.
- Retired instructions match the baseline in every passing run.

Speedup is measured against the baseline (4,1,0). The app geomean covers 8 apps, or 7 at 1 warp.

| design | 1 warp: m0 / m2 / apps | 2 warps: m0 / m2 / apps | 4 warps: m0 / m2 / apps |
|---|---|---|---|
| window only (4,2,0) | 1.163 / 1.157 / 1.015 | 1.367 / 1.365 / 1.015 | 1.293 / 1.135 / 1.016 |
| (2,2,0) | 1.163 / 1.157 / 1.015 | 1.367 / 1.365 / 1.015 | 1.280 / 1.135 / 1.017 |
| (4,2,2) | 1.467 / 1.447 / 1.147 | 1.718 / 1.704 / 1.156 | 1.463 / 1.151 / 1.109 |
| **R1 (2,2,1)** | 1.297 / 1.285 / 1.078 | 1.523 / 1.514 / 1.082 | 1.388 / 1.146 / 1.067 |
| **R2 (2,2,2)** | **1.467 / 1.447 / 1.147** | **1.718 / 1.668 / 1.155** | **1.424 / 1.149 / 1.114** |

R2 speedup per app:

| app | 1 warp | 2 warps | 4 warps |
|---|---:|---:|---:|
| vecadd | 1.177 | 1.170 | 1.127 |
| sgemm | 1.247 | 1.248 | 1.220 |
| sgemv | 1.215 | 1.192 | 1.057 |
| dotproduct | 1.122 | 1.125 | 1.125 |
| conv3 | 1.202 | 1.195 | 1.158 |
| stencil3d | n/a | 1.241 | 1.188 |
| relu | 1.079 | 1.079 | 1.053 |
| madmax | 1.009 | 1.008 | 1.000 |

## 3. Findings

- **No regressions.** Every R1 and R2 result is at least 1.000× the baseline.
- **R2 is the best area/performance point.**
  - It is 14.5–15.5% smaller than the in-order baseline (see cost/summary.md).
  - It is 11–15% faster on the apps, and 1.42–1.72× faster on stream.
- **The smaller instruction buffer costs little.** At 1 warp, R2 matches (4,2,2) on every workload, except sgemm, which is 0.007% slower.
  At 2–4 warps it gives up a few percent on the synthetic benchmarks:
  - m0, 4 warps: 0.974×
  - m2, 2 warps: 0.979×

  The app geomean is unchanged (0.999× at 2 warps, 1.004× at 4 warps).
- **R1 keeps about half of R2's app gain** (1.07–1.08×).
  - It beats the window-only designs everywhere.
  - Its fetch-unlock path stays inside the timing-safe level, so use it if level 2 doesn't close timing.
- **Sync at 4 warps stays at about 1.15×** for every window design; early unlock doesn't help it there.

## 4. Not covered

- 8 warps
- W other than 2
- SimX: early unlock is RTL-only
- timing of the level-2 fetch path in a full core
- place-and-route

## Files

| File | Contents |
|---|---|
| `perf_rtlsim.csv` | one row per run, tagged verify or sweep, with baseline comparison |
| `tables.txt` | full per-app tables for every design |
| `verify.sh`, `sweep.sh`, `run_apps.sh`, `run_bench.sh`, `tabulate.py` | runners and parser |
| `cost/` | area and timing of the merged design |

Raw logs are not committed.
