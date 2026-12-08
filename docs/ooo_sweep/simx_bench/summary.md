# SimX ooo_bench sweep: W = 1/2/4/8/12 with equal-buffering in-order controls

Setup: driver `simx`, 1 core, 4 threads per warp, `-s32`, branch `ooo-sweep` (commit 769690fa6, W cap 16).
Build dir is `build_simx_bench`. Runner: `docs/ooo_bench/sweep.sh`. Logs: `logs/simx/<mode>_n<warps>_w<window>.log`.
Parser: `tabulate_simx.py` (the `docs/ooo_bench/tabulate.py` regexes, extended to W=12 and 1i15). It writes `ooo_bench_simx.csv`.

- Runs: **162/162 passed** (every log contains `PASSED!` and `### EXIT: 0`). There were no timeouts. `issue_ooo` is printed in every run.
- Controls: W=1 with `VX_CFG_IBUF_SIZE` = 5/7/11/15, which matches the buffering of W = 2/4/8/12.
- **total** = cyc(W=1)/cyc(W). **OoO-only** = cyc(control)/cyc(W). **thr** = warps·cyc(1 warp, W=1)/cyc. Hetero has no 1-warp point, so its thr uses (warps/2)·cyc(2 warps, W=1)/cyc. That normalizes 2 warps at W=1 to 1.000.
- W ≤ 8 cycle counts are identical to `docs/ooo_bench/README.md` §4.1 at every point.
- Smoke test (m0, 4 warps, W=12) passed, with cycles=14715 and issue_ooo=5212. The sweep run gave the same numbers.

## Observations (data only)

- **W=12 vs W=8:** cycles are identical at 1–2 warps in every mode. At 4 warps they are identical except for chase (below).
  At 8 warps W=12 differs from W=8 by −0.8% to +5.3% in cycles: m0 30081 vs 30320, m1 29344 vs 27866, m2 32106 vs 32092, m3c1 29596 vs 29303, m3c2 45891 vs 46112.
- **Anomaly, chase (m1), 4 warps:** W=12 takes 14737 cycles, against 17655 at W=8 and 17405 for the 1i15 control. That gives OoO-only = 1.181, while issue_ooo is only 493 (480 at W=8). load_lat is 59.6 vs 85.7 at W=8, and instrs are identical (5732). This is the only W=12 point that differs from W=8 by more than 6%. The cause has not been investigated.
- 1i15 equals 1i11 (within 0.2%) at every point except m3c1 8w (+1.1%). Added in-order buffering beyond 11 has no effect.
- At 8 warps, every mode except sync has OoO-only < 1 for W ≥ 4 (0.87–0.97). For sync, OoO-only stays at 1.06–1.15.

## Tables

### m0 (stream)

Cycles:

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | 1i5 | 1i7 | 1i11 | 1i15 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 18504 | 14372 | 14372 | 14372 | 14372 | 17333 | 15074 | 14372 | 14372 |
| 2 | 18588 | 14439 | 14439 | 14439 | 14439 | 17445 | 15280 | 14629 | 14629 |
| 4 | 19353 | 14929 | 14715 | 14715 | 14715 | 19217 | 18926 | 16349 | 16349 |
| 8 | 27623 | 28203 | 29326 | 30320 | 30081 | 27157 | 26779 | 26731 | 26743 |

Speedups — total = cyc(W1)/cyc(W); OoO-only = cyc(ctrl)/cyc(W); thr = warps·cyc(1w or 2w,W1)/cyc:

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only | W=4 OoO-only | W=8 OoO-only | W=12 OoO-only | thr W=1 | thr W=2 | thr W=4 | thr W=8 | thr W=12 | W=2 issue_ooo | W=4 issue_ooo | W=8 issue_ooo | W=12 issue_ooo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1.288 | 1.288 | 1.288 | 1.288 | 1.206 | 1.049 | 1.000 | 1.000 | 1.000 | 1.288 | 1.288 | 1.288 | 1.288 | 754 | 754 | 754 | 754 |
| 2 | 1.287 | 1.287 | 1.287 | 1.287 | 1.208 | 1.058 | 1.013 | 1.013 | 1.991 | 2.563 | 2.563 | 2.563 | 2.563 | 1917 | 1917 | 1917 | 1917 |
| 4 | 1.296 | 1.315 | 1.315 | 1.315 | 1.287 | 1.286 | 1.111 | 1.111 | 3.825 | 4.958 | 5.030 | 5.030 | 5.030 | 4415 | 5212 | 5212 | 5212 |
| 8 | 0.979 | 0.942 | 0.911 | 0.918 | 0.963 | 0.913 | 0.882 | 0.889 | 5.359 | 5.249 | 5.048 | 4.882 | 4.921 | 5353 | 6561 | 6054 | 6266 |

### m1 (chase (control))

Cycles:

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | 1i5 | 1i7 | 1i11 | 1i15 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 17635 | 16464 | 14205 | 13503 | 13503 | 16464 | 14205 | 13503 | 13503 |
| 2 | 17719 | 16577 | 14547 | 14051 | 14051 | 16577 | 14547 | 13791 | 13791 |
| 4 | 18498 | 18417 | 17848 | 17655 | 14737 | 18417 | 17848 | 17405 | 17405 |
| 8 | 26327 | 26626 | 26675 | 27866 | 29344 | 26564 | 26341 | 26350 | 26384 |

Speedups — total = cyc(W1)/cyc(W); OoO-only = cyc(ctrl)/cyc(W); thr = warps·cyc(1w or 2w,W1)/cyc:

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only | W=4 OoO-only | W=8 OoO-only | W=12 OoO-only | thr W=1 | thr W=2 | thr W=4 | thr W=8 | thr W=12 | W=2 issue_ooo | W=4 issue_ooo | W=8 issue_ooo | W=12 issue_ooo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1.071 | 1.241 | 1.306 | 1.306 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.071 | 1.241 | 1.306 | 1.306 | 0 | 0 | 0 | 0 |
| 2 | 1.069 | 1.218 | 1.261 | 1.261 | 1.000 | 1.000 | 0.981 | 0.981 | 1.991 | 2.128 | 2.425 | 2.510 | 2.510 | 0 | 0 | 134 | 134 |
| 4 | 1.004 | 1.036 | 1.048 | 1.255 | 1.000 | 1.000 | 0.986 | 1.181 | 3.813 | 3.830 | 3.952 | 3.995 | 4.787 | 2 | 7 | 480 | 493 |
| 8 | 0.989 | 0.987 | 0.945 | 0.897 | 0.998 | 0.987 | 0.946 | 0.899 | 5.359 | 5.299 | 5.289 | 5.063 | 4.808 | 229 | 501 | 1014 | 1171 |

### m2 (sync)

Cycles:

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | 1i5 | 1i7 | 1i11 | 1i15 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 19059 | 14941 | 14941 | 14941 | 14941 | 17916 | 15643 | 14941 | 14941 |
| 2 | 20008 | 15039 | 15039 | 15039 | 15039 | 18856 | 16612 | 15482 | 15482 |
| 4 | 22469 | 19633 | 19617 | 19617 | 19617 | 22233 | 21567 | 20993 | 20993 |
| 8 | 35686 | 32180 | 29907 | 32092 | 32106 | 35267 | 34405 | 33945 | 33945 |

Speedups — total = cyc(W1)/cyc(W); OoO-only = cyc(ctrl)/cyc(W); thr = warps·cyc(1w or 2w,W1)/cyc:

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only | W=4 OoO-only | W=8 OoO-only | W=12 OoO-only | thr W=1 | thr W=2 | thr W=4 | thr W=8 | thr W=12 | W=2 issue_ooo | W=4 issue_ooo | W=8 issue_ooo | W=12 issue_ooo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1.276 | 1.276 | 1.276 | 1.276 | 1.199 | 1.047 | 1.000 | 1.000 | 1.000 | 1.276 | 1.276 | 1.276 | 1.276 | 753 | 753 | 753 | 753 |
| 2 | 1.330 | 1.330 | 1.330 | 1.330 | 1.254 | 1.105 | 1.029 | 1.029 | 1.905 | 2.535 | 2.535 | 2.535 | 2.535 | 1916 | 1916 | 1916 | 1916 |
| 4 | 1.144 | 1.145 | 1.145 | 1.145 | 1.132 | 1.099 | 1.070 | 1.070 | 3.393 | 3.883 | 3.886 | 3.886 | 3.886 | 4734 | 4743 | 4743 | 4743 |
| 8 | 1.109 | 1.193 | 1.112 | 1.112 | 1.096 | 1.150 | 1.058 | 1.057 | 4.273 | 4.738 | 5.098 | 4.751 | 4.749 | 9157 | 8706 | 8975 | 8820 |

### m3c1 (hetero -c1)

Cycles:

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | 1i5 | 1i7 | 1i11 | 1i15 |
|---|---|---|---|---|---|---|---|---|---|
| 2 | 18797 | 14469 | 14469 | 14469 | 14469 | 17651 | 15356 | 14480 | 14480 |
| 4 | 19127 | 14559 | 14559 | 14559 | 14559 | 18056 | 15967 | 15263 | 15252 |
| 8 | 28218 | 26969 | 28483 | 29303 | 29596 | 28288 | 27541 | 27259 | 27560 |

Speedups — total = cyc(W1)/cyc(W); OoO-only = cyc(ctrl)/cyc(W); thr = warps·cyc(1w or 2w,W1)/cyc:

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only | W=4 OoO-only | W=8 OoO-only | W=12 OoO-only | thr W=1 | thr W=2 | thr W=4 | thr W=8 | thr W=12 | W=2 issue_ooo | W=4 issue_ooo | W=8 issue_ooo | W=12 issue_ooo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | 1.299 | 1.299 | 1.299 | 1.299 | 1.220 | 1.061 | 1.001 | 1.001 | 1.000 | 1.299 | 1.299 | 1.299 | 1.299 | 782 | 782 | 782 | 782 |
| 4 | 1.314 | 1.314 | 1.314 | 1.314 | 1.240 | 1.097 | 1.048 | 1.048 | 1.965 | 2.582 | 2.582 | 2.582 | 2.582 | 1852 | 1852 | 1852 | 1852 |
| 8 | 1.046 | 0.991 | 0.963 | 0.953 | 1.049 | 0.967 | 0.930 | 0.931 | 2.665 | 2.788 | 2.640 | 2.566 | 2.540 | 2578 | 3116 | 3042 | 3006 |

### m3c2 (hetero -c2)

Cycles:

| warps | W=1 | W=2 | W=4 | W=8 | W=12 | 1i5 | 1i7 | 1i11 | 1i15 |
|---|---|---|---|---|---|---|---|---|---|
| 2 | 25752 | 25701 | 25701 | 25701 | 25701 | 25739 | 25763 | 25754 | 25754 |
| 4 | 25860 | 25794 | 25794 | 25794 | 25794 | 25888 | 25968 | 26022 | 26009 |
| 8 | 40793 | 41325 | 43764 | 46112 | 45891 | 39818 | 40242 | 40173 | 40224 |

Speedups — total = cyc(W1)/cyc(W); OoO-only = cyc(ctrl)/cyc(W); thr = warps·cyc(1w or 2w,W1)/cyc:

| warps | W=2 total | W=4 total | W=8 total | W=12 total | W=2 OoO-only | W=4 OoO-only | W=8 OoO-only | W=12 OoO-only | thr W=1 | thr W=2 | thr W=4 | thr W=8 | thr W=12 | W=2 issue_ooo | W=4 issue_ooo | W=8 issue_ooo | W=12 issue_ooo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | 1.002 | 1.002 | 1.002 | 1.002 | 1.001 | 1.002 | 1.002 | 1.002 | 1.000 | 1.002 | 1.002 | 1.002 | 1.002 | 782 | 782 | 782 | 782 |
| 4 | 1.003 | 1.003 | 1.003 | 1.003 | 1.004 | 1.007 | 1.009 | 1.008 | 1.992 | 1.997 | 1.997 | 1.997 | 1.997 | 1850 | 1850 | 1850 | 1850 |
| 8 | 0.987 | 0.932 | 0.885 | 0.889 | 0.964 | 0.920 | 0.871 | 0.877 | 2.525 | 2.493 | 2.354 | 2.234 | 2.245 | 2574 | 3536 | 3378 | 3446 |

runs: 162 passed: 162 failed: []
