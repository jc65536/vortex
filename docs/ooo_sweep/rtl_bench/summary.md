# ooo_bench on rtlsim: W = 1/2/4/8/12 × warps 1/2/4/8, all modes

Driver `rtlsim` (Verilator), branch `ooo-sweep` @ 769690fa6 (W cap raised to 16). 1 core, 4 threads/warp,
`-s32`, `--perf=1`, ISSUE_WIDTH=1 for all warp counts. Build dir `build_rtl_bench` (THIRD_PARTY_DIR pointed
at the main checkout's prebuilt `/vortex/third_party`; same submodule commits). Raw logs:
`logs/opt/rtlsim/<mode>_n<warps>_w<window>.log`. CSV: `ooo_bench_rtlsim.csv`. Regenerate the tables
with `python3 summarize.py`; rerun the sweep with `run_all.sh` (inside `vortex-dev`).

**Coverage: 126 / 126 runs passed, 0 failed, nothing skipped.** (m0/m1/m2 × 4 warp counts × 7 window specs = 84;
hetero m3c1/m3c2 × 2/4/8 warps × 7 = 42; hetero has no 1-warp point by design.) W=12 builds and passes
in every mode/warp count. Both in-order controls (1i8, 1i16) built and passed. Instruction counts are
identical across all windows for each (mode, warps).

Cross-check: W=1 and W=4 points reproduce `docs/ooo_bench/README.md` §4.2 exactly (e.g. stream 1w W=1
16635, 4w W=1 19158, 4w W=4 = 1.297×).

## Definitions

- **total** = cycles(W=1) / cycles(W).
- **OoO-only** = cycles(control) / cycles(W). Controls are W=1 with IBUF_SIZE 8 or 16 (RTL needs a power of 2).
  Capacity of W=N is ≈ N+3 slots (IBUF 4 + N−1). Pairings: W=2→1i8, W=4→1i8, W=8→1i16, W=12→1i16. The control
  always has ≥ the window's capacity (W=2: 8 vs 5; W=4: 8 vs 7; W=8: 16 vs 11; W=12: 16 vs 15), so OoO-only is
  conservative — most so for W=2 and W=8.
- **throughput** = warps · cycles(1 warp, W=1) / cycles, i.e. work rate relative to one warp in-order (each warp does
  the same work). Not defined for hetero (no 1-warp run); shown as –.
- `issue_ooo` = last RTL scoreboard trace line (running total; ISSUE_WIDTH=1 so one slice).

## Notable observations (data only)

1. **W=12 vs W=8.** Identical cycles at 1–2 warps in every mode, and within 0.1% for stream/sync at 4 warps. Differences:
   - **chase 4 warps: W=12 = 14351 vs W=8 = 16817 cycles (−14.7%)**; total 1.272× vs 1.086×, OoO-only 1.208× vs 1.031×
     (issue_ooo 539 vs 445; avg load latency 57.4 vs 77.8 cycles). This is the only large W=12 effect.
   - stream 8 warps: W=12 is 1.8% slower than W=8 (26031 vs 25564); W=4 is the best (25539).
   - hetero 8 warps: W=12 vs W=8 −0.7% (c1) / +0.2% (c2); sync 8 warps: −0.05%.
2. **Saturation.** stream/sync/hetero-c1 reach their final cycle count at W=2 (≤ 0.3–0.5% further change except
   8 warps). At 1 warp, every W>1 and both controls give the same cycles (OoO-only = 1.000 in all modes).
3. **Chase (no reorderable work) still benefits from capacity:** 1 warp W≥4 = 1.173× with issue_ooo = 0, equal to both controls.
   At 2 warps W=8/12 (14046) are 2.5% slower than W=4 (13709) and the controls (≈13771).
4. **Bigger in-order buffer can hurt at 8 warps:** stream 1i16 = 27531 vs 1i8 = 26745 (load latency 86.5 vs 76.1).
   This makes W=8/12 OoO-only vs 1i16 look better than vs 1i8 (W=8: 1.077 vs 1.046).
5. **stream 8 warps:** issue_ooo drops from 5276 (W=4) to 3672 (W=8) / 3976 (W=12); load latency 93.7 → 81.2 → 74.8.
6. **hetero -c2** is 0.994–1.008 everywhere (H1). **sync** keeps OoO-only 1.067–1.094 at 4–8 warps for every W≥2.
7. Unlike SimX (README §4.1), rtlsim stream at 8 warps is *faster* with the window (1.08–1.10× total, 1.03–1.08 OoO-only).

## Per-mode tables

### m0 — stream

**Cycles** (and issue_ooo for W>1)

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | ctrl 1i8 | ctrl 1i16 |
|---|---|---|---|---|---|---|---|
| 1 | 16635 | 14305 (754) | 14305 (754) | 14305 (754) | 14305 (754) | 14305 | 14305 |
| 2 | 19642 | 14372 (1917) | 14372 (1917) | 14372 (1917) | 14372 (1917) | 14544 | 14549 |
| 4 | 19158 | 14821 (4454) | 14775 (5300) | 14770 (5300) | 14770 (5300) | 16515 | 16515 |
| 8 | 28201 | 26073 (5153) | 25539 (5276) | 25564 (3672) | 26031 (3976) | 26745 | 27531 |

**Total speedup** cycles(W=1)/cycles(W) | **OoO-only** cycles(ctrl)/cycles(W) | **Throughput** warps·cycles(1w,W=1)/cycles

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only (vs 1i8) | W=4 OoO-only (vs 1i8) | W=8 OoO-only (vs 1i16) | W=12 OoO-only (vs 1i16) | thru W=1 | thru W=2 | thru W=4 | thru W=8 | thru W=12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1.163 | 1.163 | 1.163 | 1.163 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.163 | 1.163 | 1.163 | 1.163 |
| 2 | 1.367 | 1.367 | 1.367 | 1.367 | 1.012 | 1.012 | 1.012 | 1.012 | 1.694 | 2.315 | 2.315 | 2.315 | 2.315 |
| 4 | 1.293 | 1.297 | 1.297 | 1.297 | 1.114 | 1.118 | 1.118 | 1.118 | 3.473 | 4.490 | 4.504 | 4.505 | 4.505 |
| 8 | 1.082 | 1.104 | 1.103 | 1.083 | 1.026 | 1.047 | 1.077 | 1.058 | 4.719 | 5.104 | 5.211 | 5.206 | 5.112 |

### m1 — chase (control)

**Cycles** (and issue_ooo for W>1)

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | ctrl 1i8 | ctrl 1i16 |
|---|---|---|---|---|---|---|---|
| 1 | 15767 | 14623 (0) | 13437 (0) | 13437 (0) | 13437 (0) | 13437 | 13437 |
| 2 | 18774 | 17658 (0) | 13709 (0) | 14046 (126) | 14046 (126) | 13771 | 13772 |
| 4 | 18255 | 18236 (3) | 17550 (38) | 16817 (445) | 14351 (539) | 17338 | 17338 |
| 8 | 26905 | 26266 (231) | 25759 (665) | 25703 (1114) | 25573 (1359) | 25710 | 25836 |

**Total speedup** cycles(W=1)/cycles(W) | **OoO-only** cycles(ctrl)/cycles(W) | **Throughput** warps·cycles(1w,W=1)/cycles

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only (vs 1i8) | W=4 OoO-only (vs 1i8) | W=8 OoO-only (vs 1i16) | W=12 OoO-only (vs 1i16) | thru W=1 | thru W=2 | thru W=4 | thru W=8 | thru W=12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1.078 | 1.173 | 1.173 | 1.173 | 0.919 | 1.000 | 1.000 | 1.000 | 1.000 | 1.078 | 1.173 | 1.173 | 1.173 |
| 2 | 1.063 | 1.369 | 1.337 | 1.337 | 0.780 | 1.005 | 0.980 | 0.980 | 1.680 | 1.786 | 2.300 | 2.245 | 2.245 |
| 4 | 1.001 | 1.040 | 1.086 | 1.272 | 0.951 | 0.988 | 1.031 | 1.208 | 3.455 | 3.458 | 3.594 | 3.750 | 4.395 |
| 8 | 1.024 | 1.044 | 1.047 | 1.052 | 0.979 | 0.998 | 1.005 | 1.010 | 4.688 | 4.802 | 4.897 | 4.907 | 4.932 |

### m2 — sync

**Cycles** (and issue_ooo for W>1)

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | ctrl 1i8 | ctrl 1i16 |
|---|---|---|---|---|---|---|---|
| 1 | 17279 | 14938 (753) | 14938 (753) | 14938 (753) | 14938 (753) | 14938 | 14938 |
| 2 | 20518 | 15036 (1916) | 15036 (1916) | 15036 (1916) | 15036 (1916) | 15640 | 15510 |
| 4 | 22446 | 19768 (4734) | 19767 (4738) | 19767 (4739) | 19767 (4739) | 21129 | 21099 |
| 8 | 37221 | 32370 (9384) | 32268 (9476) | 32275 (9479) | 32259 (9547) | 35294 | 35293 |

**Total speedup** cycles(W=1)/cycles(W) | **OoO-only** cycles(ctrl)/cycles(W) | **Throughput** warps·cycles(1w,W=1)/cycles

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only (vs 1i8) | W=4 OoO-only (vs 1i8) | W=8 OoO-only (vs 1i16) | W=12 OoO-only (vs 1i16) | thru W=1 | thru W=2 | thru W=4 | thru W=8 | thru W=12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1.157 | 1.157 | 1.157 | 1.157 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.157 | 1.157 | 1.157 | 1.157 |
| 2 | 1.365 | 1.365 | 1.365 | 1.365 | 1.040 | 1.040 | 1.032 | 1.032 | 1.684 | 2.298 | 2.298 | 2.298 | 2.298 |
| 4 | 1.135 | 1.136 | 1.136 | 1.136 | 1.069 | 1.069 | 1.067 | 1.067 | 3.079 | 3.496 | 3.497 | 3.497 | 3.497 |
| 8 | 1.150 | 1.153 | 1.153 | 1.154 | 1.090 | 1.094 | 1.094 | 1.094 | 3.714 | 4.270 | 4.284 | 4.283 | 4.285 |

### m3c1 — hetero -c1

**Cycles** (and issue_ooo for W>1)

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | ctrl 1i8 | ctrl 1i16 |
|---|---|---|---|---|---|---|---|
| 2 | 17855 | 14405 (784) | 14405 (784) | 14405 (784) | 14405 (784) | 14411 | 14406 |
| 4 | 18296 | 14510 (1972) | 14502 (1971) | 14502 (1971) | 14502 (1971) | 15235 | 15279 |
| 8 | 28251 | 26244 (3031) | 25977 (3564) | 26119 (3234) | 25924 (2763) | 27489 | 27407 |

**Total speedup** cycles(W=1)/cycles(W) | **OoO-only** cycles(ctrl)/cycles(W) | **Throughput** warps·cycles(1w,W=1)/cycles

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only (vs 1i8) | W=4 OoO-only (vs 1i8) | W=8 OoO-only (vs 1i16) | W=12 OoO-only (vs 1i16) | thru W=1 | thru W=2 | thru W=4 | thru W=8 | thru W=12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | 1.240 | 1.240 | 1.240 | 1.240 | 1.000 | 1.000 | 1.000 | 1.000 | – | – | – | – | – |
| 4 | 1.261 | 1.262 | 1.262 | 1.262 | 1.050 | 1.051 | 1.054 | 1.054 | – | – | – | – | – |
| 8 | 1.076 | 1.088 | 1.082 | 1.090 | 1.047 | 1.058 | 1.049 | 1.057 | – | – | – | – | – |

### m3c2 — hetero -c2

**Cycles** (and issue_ooo for W>1)

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | ctrl 1i8 | ctrl 1i16 |
|---|---|---|---|---|---|---|---|
| 2 | 25665 | 25640 (782) | 25640 (782) | 25640 (782) | 25640 (782) | 25713 | 25708 |
| 4 | 25818 | 25756 (1966) | 25748 (1966) | 25748 (1966) | 25748 (1966) | 25962 | 25906 |
| 8 | 38472 | 38566 (2687) | 38453 (3136) | 38626 (3139) | 38690 (2801) | 38499 | 38538 |

**Total speedup** cycles(W=1)/cycles(W) | **OoO-only** cycles(ctrl)/cycles(W) | **Throughput** warps·cycles(1w,W=1)/cycles

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only (vs 1i8) | W=4 OoO-only (vs 1i8) | W=8 OoO-only (vs 1i16) | W=12 OoO-only (vs 1i16) | thru W=1 | thru W=2 | thru W=4 | thru W=8 | thru W=12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | 1.001 | 1.001 | 1.001 | 1.001 | 1.003 | 1.003 | 1.003 | 1.003 | – | – | – | – | – |
| 4 | 1.002 | 1.003 | 1.003 | 1.003 | 1.008 | 1.008 | 1.006 | 1.006 | – | – | – | – | – |
| 8 | 0.998 | 1.000 | 0.996 | 0.994 | 0.998 | 1.001 | 0.998 | 0.996 | – | – | – | – | – |

