# Cost of the recommended combined design (area-reduced window, IBUF 2, W 2)

Branch `ooo-merge`. The flow and settings are the frozen `ooo cost experiment` flow (ASAP7, Yosys/ABC, OpenSTA, 800 MHz
mapping, nominal I/O STA sweep at TT/SS/FF). The boundary is `VX_fifo_scoreboard_cost_top`: instruction buffer +
scoreboard/issue window. Results are pre-layout, standard cells only. The early-fetch-unlock logic is outside this
boundary; it was costed separately at about 2–4 µm² per core (`docs/ooo_alt/fetch`), and is **not** included below.

## Flow

`cost_flow.py` here is `docs/ooo_alt/isocap/cost_flow.py` (`--ibuf`) plus the `--rtl/--tag` override from
`docs/ooo_alt/area/cost_flow.py`. RTL is read from this worktree's `hw/rtl` (area-reduced `VX_issue_window.sv`).
`--rtl` was not used for any run below. One addition: this branch's `VX_config.toml` adds
`VX_CFG_FETCH_EARLY_UNLOCK`, so the regenerated `VX_config.vh` is allowed to differ from the frozen header **only** by
that macro's `ifndef/define/endif` lines (checked in `stage_common`). No module inside the boundary uses the macro.
`run_cost.sh` ran the five designs one at a time. Each run took 25–70 s.

```bash
docker exec vortex-dev bash -lc "cd /vortex/.ignore/ooo_merge_wt/docs/ooo_merged/cost && \
  python3 cost_flow.py design --warps 4 --ibuf 2 --window 2 && python3 cost_flow.py collect"
```

## Sanity checks

| design | expected | this flow | netlist SHA-256 |
|---|---|---|---|
| 4 warps, IBUF 4, W 2, area-reduced window | 3053.752 µm² (`ooo_alt/area`) | 3053.752 µm² | `25769c0e…` = recorded (also same IR hash `7a4a3fe3…`) |
| 4 warps, IBUF 4, W 1 (baseline) | 2633.687 µm² (`ooo_sweep/cost`) | 2633.687 µm² | `0d364458…` = recorded |

The netlists match byte for byte, and so do cells, FFs, slacks and Fmax. So the merge (the fetch changes to
`VX_gpu_pkg.sv` and `VX_config.vh`) does not change the hardware inside the boundary.

## Results: recommended design (IBUF 2, W 2, area-reduced window)

Package testbench: 9/9 cases pass at every warp count, `EXPECT_OOO=1`, capacity = IBUF + W = 4, extra entry
backpressured.

| warps | area µm² | seq µm² | cells | FFs | Fmax TT | Fmax SS | Fmax FF | SS setup slack @800 | 800 MHz (TT/SS/FF) | tb |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1 | 588.842 | 245.236 | 5544 | 841 | 1870 | 1235 | 2583 | +0.420 ns | pass | 9/9 |
| 2 | 1086.487 | 428.069 | 10427 | 1468 | 1729 | 1130 | 2416 | +0.340 ns | pass | 9/9 |
| 4 | 2224.514 | 798.401 | 21945 | 2738 | 1624 | 1067 | 2249 | +0.292 ns | pass | 9/9 |

Hold slack is ≥ +0.023 ns (TT) and +0.043 ns (SS). There are 0 electrical violations at 800 MHz (TT, SS).

## Comparison (area µm², Fmax TT/SS MHz)

| warps | baseline (IBUF 4, W 1) | (IBUF 2, W 1) | original window (IBUF 2, W 2) | area-reduced (IBUF 4, W 2) | **recommended (IBUF 2, W 2, area-reduced)** |
|---:|---|---|---|---|---|
| 1 | 688.351 · 1723/1136 | 485.135 · 1762/1162 | 723.882 · 1709/1138 | 795.004 · 1881/1244 | **588.842 · 1870/1235** |
| 2 | 1285.854 · 1716/1154 | 878.941 · 1650/1117 | 1354.453 · 1647/1092 | not measured | **1086.487 · 1729/1130** |
| 4 | 2633.687 · 1392/936 | 1766.702 · 1444/957 | 2750.765 · 1640/1083 | 3053.752 · 1618/1058 | **2224.514 · 1624/1067** |

The (IBUF 2, W 1) rows are taken from `docs/ooo_alt/isocap/cost_matrix.csv` and were not re-run. The area-reduced
(IBUF 4, W 2) row at 2 warps was never synthesized in `ooo_alt/area`.

### Area change of the recommended design

| warps | vs baseline (4,1) | vs original-window (2,2) | vs area-reduced (4,2) | vs (2,1) |
|---:|---:|---:|---:|---:|
| 1 | −99.5 (−14.5%) | −135.0 (−18.7%) | −206.2 (−25.9%) | +103.7 (+21.4%) |
| 2 | −199.4 (−15.5%) | −268.0 (−19.8%) | n/a | +207.5 (+23.6%) |
| 4 | −409.2 (−15.5%) | −526.3 (−19.1%) | −829.2 (−27.2%) | +457.8 (+25.9%) |

FF count change vs baseline: −200 / −413 / −833. Compared with the original-window (2,2), the FF count rises by
+12 / +24 / +48 (the per-entry busy bits), while combinational area falls.

## Observations (measured, this boundary only)

* **Smaller than the in-order baseline at every warp count.** The recommended design is 14.5–15.5% smaller than
  (IBUF 4, W 1), and 19–20% smaller than the same split with the original window.
* **Window cost.** Measured against (IBUF 2, W 1), the W=2 area-reduced window costs 103.7 / 103.8 / 114.5 µm² per
  warp. With the original window this cost was 238.7 / 237.8 / 246.0 µm² per warp. This is consistent with the
  ~105–120 µm² per warp measured at IBUF 4.
* **Timing.** All three designs meet 800 MHz at SS with ≥ 0.29 ns setup slack. SS Fmax is above baseline at 1 warp
  (+99) and 4 warps (+131) and 24 MHz below baseline at 2 warps (1130 vs 1154). Compared with the original-window
  (IBUF 2, W 2), SS Fmax changes by +97 / +38 / −16 MHz. As in the earlier sweeps, these come from single ABC
  mappings, so differences of a few tens of MHz are within mapping noise.
* **Still not measured.** The early-unlock logic is outside this boundary (+2–4 µm² per core, measured separately).
  The fetch-path timing at ≥ 8 warps, and 8-warp designs, were not run. There was no gate-level simulation and no
  place-and-route.

## Files

* `cost_matrix.csv`: the 5 designs synthesized here (2 sanity checks + 3 recommended).
* `results/n<N>_i<I>_w<W>/`: stat/timing reports, sweep `points.csv`/`boundaries.csv`, `tb_rtl.log`, `inputs.json`
  (defines, RTL and IR hashes), `metrics.json`. Netlists are not included; they are in
  `build_cost/merged/` (scratch).
* `cost_flow.py`, `run_cost.sh`: flow and driver.
