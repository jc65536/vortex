# Area-Reduced Issue Window

Goal: shrink `VX_issue_window` without changing cycle behavior. The new design matches the baseline cycle for cycle
and saves about 130 µm² per warp at W=2 and about 235 µm² per warp at W=4. At W=4 with 4–8 warps it costs
clock speed (see §4).

## 1. Where the window's area goes

I synthesized `VX_issue_window` on its own (`standalone/VX_issue_window_cost_top.sv`, same mapping settings as the
cost flow) at the 4-warp configuration, then removed one part at a time. The difference in area is that part's cost
(`ablation/`, `breakdown.csv`).

| Part | W=2 µm² | % | W=4 µm² | % |
|---|---:|---:|---:|---:|
| **Register-busy check** (see note 1) | **154.2** | **43.0** | **252.7** | **36.5** |
| Dependency bits between entries (compares, bits, shifting, rsv) | 16.9 | 4.7 | 33.0 | 4.8 |
| Serial / LSU-order / fu_goingfull terms | 5.9 | 1.6 | 8.4 | 1.2 |
| Overlap between the hazard parts | −4.3 | −1.2 | −1.4 | −0.2 |
| Pass-through payload (68 b/entry): flops | 39.7 | 11.1 | 79.3 | 11.5 |
| Pass-through payload: output mux | 11.7 | 3.3 | 20.6 | 3.0 |
| **Pass-through payload: insert/shift muxes** | **59.5** | **16.6** | **135.8** | **19.6** |
| Fields the window reads (40 b/entry): flops | 23.3 | 6.5 | 46.7 | 6.7 |
| valid / ready / dependency-bit flops | 1.7 | 0.5 | 5.8 | 0.8 |
| Shifting of the read fields, queue control, oldest-ready pick | 50.2 | 14.0 | 111.4 | 16.1 |
| **Total window** | **358.9** | | **692.2** | |

Notes:
1. Register-busy check: each entry, plus the incoming instruction, ANDs its 4 decoded registers against the 64-bit
   `wb_inuse_regs` every cycle. That is about 51 µm² per copy.
2. Pass-through payload, never read before issue: `uuid`, `cta_id`, `tmask`, `PC`, `op_args`, `bytesel`.
3. Fields the window reads: `ex_type`, `op_type`, `wb`, the special-register masks, `used_rs`, `rd`/`rs1`–`rs3`,
   `fu_lock`/`fu_unlock`.

The two largest costs are the register-busy check (37–43%) and shifting the pass-through payload (17–20%).
Replacing the queue with fixed slots and an age matrix would mainly save the 14–16% "queue control" row, so I didn't do it.

## 2. What changed

Two files changed: `hw/rtl/core/VX_issue_window.sv` (+123/−23 lines, about 35 of them simulation-only assertions)
and `VX_scoreboard.sv` (+2 lines for two new ports). There is no config knob; the old implementation is replaced.

- **R1: busy bits stored per entry.**
  - Each entry keeps 4 busy bits, one per operand (rd, rs1–rs3), looked up once when the instruction enters.
  - A bit is set when this warp's issuing instruction reserves the register, and cleared when this warp's
    writeback releases it (new ports `wb_rel_valid`, `wb_rel_rd`).
  - A warp's in-use registers change only through those two events, so the stored bits always equal the old full
    lookup.
  - A simulation assertion checks that every valid entry's bits match the full lookup on every cycle.
- **R2: pass-through payload in fixed slots.**
  - The 68 pass-through bits are written once into `pay_r[W]` and stay there until the instruction issues.
  - Only a small slot index moves through the collapsing queue. Free slots are tracked in `used_r`, and when the
    window is full the incoming instruction takes the slot of the one issuing.
  - Ages, selection and hazard logic are unchanged, so issue order can't change.
  - Simulation assertions check that the slot map stays consistent.

On its own the window shrinks from 358.9 to 233.3 µm² at W=2 (−35%) and from 692.2 to 460.3 µm² at W=4 (−33%).

## 3. Equivalence (rtlsim)

All 16 runs give identical cycles and `issue_ooo`, and no assertion fired (`equivalence.csv`).

| Test | (warps, W) | Cycles | issue_ooo |
|---|---|---:|---:|
| ooo_bench m0 | 4, 4 | 14775 | 5300 |
| ooo_bench m2 | 4, 4 | 19767 | 4738 |
| ooo_bench m0 | 2, 2 | 14372 | 1917 |
| ooo_bench m2 | 2, 2 | 15036 | 1916 |
| ooo_hazard | 1, 2 / 4, 2 / 1, 4 / 4, 4 | 1510 / 2499 / 1507 / 2495 | 9 / 46 / 10 / 52 |
| vecadd, sgemm -n32, sgemv, dotproduct | 4, 4 | 1161 / 115404 / 136794 / 12137 | 48 / 4087 / 4608 / 40 |
| conv3, stencil3d, relu, madmax | 4, 4 | 210248 / 4215092 / 1489 / 1342235 | 6516 / 320884 / 0 / 33216 |

The ooo_bench and app baselines come from the `ooo_sweep` CSVs. There was no recorded rtlsim baseline for
`ooo_hazard` at W=2/4, so I re-ran it on an unmodified copy of the base commit. That copy also reproduced ooo_bench m0
at (4, 4): 14775 cycles, issue_ooo 5300. The cost package's functional testbench passes on all 6 new designs.

## 4. Cost (FIFO + scoreboard block, ASAP7, 800 MHz netlist)

| warps | W | area µm² (base → new) | saved per warp | window cost per warp (base → new) | Fmax TT | Fmax SS |
|---:|---:|---|---:|---|---|---|
| 1 | 2 | 928.0 → 795.0 | 133.0 | 239.6 → 106.7 | 1691 → 1881 | 1128 → 1244 |
| 1 | 4 | 1251.8 → 1011.5 | 240.2 | 563.4 → 323.2 | 1675 → 1666 | 1109 → 1099 |
| 4 | 2 | 3574.2 → 3053.8 | 130.1 | 235.1 → 105.0 | 1643 → 1618 | 1091 → 1058 |
| 4 | 4 | 4895.1 → 3942.4 | 238.2 | 565.3 → 327.2 | 1568 → 1440 | 1036 → 939 |
| 8 | 2 | 7555.0 → 6518.0 | 129.6 | 250.0 → 120.4 | 1317 → 1302 | 872 → 865 |
| 8 | 4 | 10263.2 → 8412.7 | 231.3 | 588.5 → 357.2 | 1294 → 1215 | 863 → **797** |

- **Area.** The window's cost drops by about 55% at W=2 and about 40% at W=4. The whole block is 13–14% smaller at
  W=2 and 18–19% smaller at W=4. R1 gives about 73% of the W=4 saving.
- **Timing at W=4.**
  - 4 warps: Fmax drops 128 MHz at TT and 97 MHz at SS.
  - 8 warps: Fmax drops 79 MHz at TT and 66 MHz at SS, and the design misses 800 MHz at SS by 3.6 ps.
  - Every other design meets 800 MHz at SS, TT and FF, with no hold or electrical violations.
- **Cause of the W=4 slowdown.** The new worst path starts at the writeback `rd` input and runs through R1's release
  compares into the ready flops. An R1-only build (`results/r1only_n{4,8}_w4/`) shows the same path, with SS Fmax 942
  and 811 MHz.
- **Possible fix (not tried).** Register the writeback release by one cycle, which would delay ready by a cycle and
  break exact equivalence.
- **Noise.** Each number comes from a single mapping at a fixed 1250 ps target, so differences of tens of MHz are
  within noise.

## 5. Verdict

At W=2, the size the sweep recommends, the window now costs about 105–120 µm² per warp with essentially no clock
penalty. That is about 1/6 of one warp's share of this block. At W=4, R1 adds a writeback-to-ready path that costs
66–97 MHz at SS for 4–8 warps.

## Files

| Path | Contents |
|---|---|
| `cost_flow.py` | Adds a `window` (standalone) mode and `--rtl` / `--tag` options |
| `run_equiv.sh`, `equiv.py` | Equivalence runs |
| `compare.py` | Comparison tables |
| `ablation/make_variants.py`, `ablation/breakdown.py` | Ablation variants and the breakdown |
| `standalone/VX_issue_window_cost_top.sv` | Wrapper for standalone synthesis |
| `breakdown.csv`, `equivalence.csv`, `comparison.csv`, `cost_matrix.csv`, `standalone_runs.csv` | Data |
| `results/` | Per-design reports |

Raw logs, scratch builds and netlists are not committed.
