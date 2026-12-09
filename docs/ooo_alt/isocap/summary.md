# Iso-capacity issue window: trading instruction-buffer depth for window slots

CS254A Project #3, alternative configuration study (branch `alt-isocap`, based on `ooo-sweep` 791ce0a45).
Question: instead of adding W window slots *on top of* the 4-entry instruction buffer, keep per-warp buffering
fixed (≈ IBUF_SIZE + W = 5, as in the baseline) and convert FIFO entries into window slots. Does that keep the
window's gains at lower area?

**Short answer: it keeps the gains, but not at lower area.** (2,3) and (1,4) perform like (4,2)/(4,4), but they are
29% and 45% larger than the baseline (4,1). A window slot costs about 1.4–2.4× as much as a FIFO entry, so trading
entries one for one adds area. The useful finding is the **smaller** design **(IBUF 2, W 2)**, with capacity 4. It gets
the full benchmark gain of (4,2)/(4,4) at 1–2 warps and 99% of it at 4 warps, for +4–5% area over (4,1) instead
of +36%. A second finding: **(2,1)** is 30–33% smaller than (4,1) and loses only 0.3% on the apps. The default
4-deep FIFO buys the apps almost nothing.

Notation: (IBUF, W) = (`VX_CFG_IBUF_SIZE`, `VX_CFG_ISSUE_WINDOW_SIZE`). Capacity = IBUF + W = number of decoded
instructions a warp can hold before decode is backpressured. This matches the cost README's count (5 for w1, 8 for
w4) and is checked exactly by the RTL testbench (§2).

## 1. Legal configurations and RTL changes

* **IBUF_SIZE must be 1, 2 or a power of 2 ≥ 4. Its minimum is 1.**
  * `VX_ibuffer` instantiates `VX_elastic_buffer(SIZE=IBUF, OUT_REG=1)`.
  * SIZE=1 becomes a 1-entry `VX_pipe_buffer`, and SIZE=2 a 2-entry `VX_stream_buffer` (skid buffer).
  * SIZE ≥ 3 uses `VX_fifo_queue`, which has `STATIC_ASSERT(IS_POW2(DEPTH))`, so IBUF=3 is illegal.
  * IBUF=0 is a combinational passthrough in the elastic buffer, but it breaks the scheduler's fetch-credit counter:
    `IBUF_CW = $clog2(IBUF+1)` = 0 bits, and `full` would always be asserted. So 1 is the minimum.
* **W=3 is legal.** The scoreboard accepts 1 ≤ W ≤ 16, and `VX_issue_window` has no power-of-2 requirement
  (W=6 and W=12 were already verified).
* All requested points are legal: (4,1), (2,2), (2,3), (1,4), (2,4), (4,2). I also added **(2,1)**, an in-order point
  with a smaller FIFO, and (4,4) from the baseline sweep as references.
* **No RTL change is needed.**
  * The scheduler's per-warp fetch credit counts fetches against `VX_CFG_IBUF_SIZE` and is returned on
    `ibuf_pop`, the pop out of the FIFO into the uop sequencer and window.
  * Window slots therefore never hold credits, and the accounting is correct for any IBUF.
  * The credit is also only a preference: with L1 on, an all-full condition falls back to `ready_warps`.
  * `ooo_hazard` and the testbench's exact-capacity check pass at every new point (§2).
  * This branch contains no RTL edits.

## 2. Verification

| Check | Result |
|---|---|
| `ooo_hazard`, rtlsim, (2,2) (2,3) (1,4) (2,4) (2,1) × warps 1, 2, 4 | **15/15 PASSED** (issue_ooo 9–53 for W>1) |
| (4,1) and (4,2) rerun with explicit `-DVX_CFG_IBUF_SIZE=4`: m0, m2, sgemv and vecadd at warps 1 and 4 | **16/16 cycle- and instruction-identical** to the baseline CSVs |
| Retired instructions | identical across all (IBUF, W) for every (warps, workload) |
| Regression apps + ooo_bench, all new points | 176/181 pass. The 5 failures are stencil3d at 1 warp (`vx_enqueue_launch` returns 3), the same known launch limit as the baseline |
| Cost flow with `--ibuf 4`: (warps 1, 2, 4) × W (1, 2, 4), 9 designs | **every column identical** to the baseline `cost_matrix.csv`, including the netlist SHA-256 |
| Package RTL testbench (9 cases) with `TOTAL_CAPACITY = IBUF + W` | 24/24 designs pass. Case 7 confirms that exactly IBUF+W blocked entries are accepted and the next one is backpressured |

Caveat: the testbench's log line prints `W=TOTAL_CAPACITY-4`, which is a cosmetic mislabel when IBUF ≠ 4. The checks
themselves use `TOTAL_CAPACITY` and `EXPECT_OOO` only.

## 3. Method

* **Performance.**
  * rtlsim on the same base commit: 1 core, 4 threads, L1 only, ISSUE_WIDTH 1.
  * Workloads: ooo_bench m0 (stream) and m2 (sync), `-s32`, plus the 8 regression apps (sgemm `-n32`).
  * Warps {1, 2, 4}.
  * New points run with `run_rtl.sh`. IBUF=4 points with W ∈ {1, 2, 4} come from the baseline CSVs, after the
    spot checks above confirmed them.
  * Apps geomean = 7 apps without stencil3d, which can't launch at 1 warp, so the same set is used at every warp count.
* **Cost.**
  * `cost_flow.py` is a copy of the ooo-sweep flow with one added knob, `--ibuf`, which substitutes
    `-DVX_CFG_IBUF_SIZE` in the frozen define list.
  * Same boundary (FIFO + scoreboard), same ASAP7 Yosys/ABC mapping at 800 MHz.
  * Same OpenSTA nominal-I/O Fmax sweeps at TT/SS/FF.
  * 24 designs: warps {1, 2, 4} × 8 (IBUF, W) points.
* `parse.py` produces `perf_rtlsim.csv`. `make_report.py` produces `combined.csv` and the tables below.

## 4. Results

Speedups are cycles(4,1) / cycles(config) at the same warp count. "cap" = IBUF + W.

### Performance vs (4,1) at the same warp count

| warps | (IBUF,W) | cap | stream m0 | sync m2 | apps geomean (7) | sgemv | stencil3d |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | (4,1) | 5 | 1.000 | 1.000 | 1.000 | 1.000 | – |
| 1 | (2,1) | 3 | 0.878 | 0.883 | 1.000 | 1.000 | – |
| 1 | (2,2) | 4 | 1.163 | 1.157 | 1.015 | 1.068 | – |
| 1 | (2,3) | 5 | 1.163 | 1.157 | 1.015 | 1.069 | – |
| 1 | (1,4) | 5 | 1.163 | 1.157 | 1.015 | 1.069 | – |
| 1 | (4,2) | 6 | 1.163 | 1.157 | 1.015 | 1.068 | – |
| 1 | (2,4) | 6 | 1.163 | 1.157 | 1.015 | 1.069 | – |
| 1 | (4,4) | 8 | 1.163 | 1.157 | 1.015 | 1.069 | – |
| 2 | (4,1) | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| 2 | (2,1) | 3 | 0.895 | 0.898 | 0.998 | 1.000 | 0.985 |
| 2 | (2,2) | 4 | 1.367 | 1.365 | 1.017 | 1.069 | 1.000 |
| 2 | (2,3) | 5 | 1.367 | 1.365 | 1.020 | 1.090 | 1.000 |
| 2 | (1,4) | 5 | 1.367 | 1.365 | 1.021 | 1.098 | 1.000 |
| 2 | (4,2) | 6 | 1.367 | 1.365 | 1.017 | 1.069 | 1.000 |
| 2 | (2,4) | 6 | 1.367 | 1.365 | 1.021 | 1.098 | 1.000 |
| 2 | (4,4) | 8 | 1.367 | 1.365 | 1.021 | 1.098 | 1.000 |
| 4 | (4,1) | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| 4 | (2,1) | 3 | 0.947 | 0.928 | 0.997 | 1.000 | 0.980 |
| 4 | (2,2) | 4 | 1.280 | 1.135 | 1.019 | 1.035 | 1.005 |
| 4 | (2,3) | 5 | 1.297 | 1.136 | 1.014 | 1.008 | 1.007 |
| 4 | (1,4) | 5 | 1.297 | 1.135 | 1.016 | 1.026 | 1.003 |
| 4 | (4,2) | 6 | 1.293 | 1.135 | 1.018 | 1.035 | 1.003 |
| 4 | (2,4) | 6 | 1.297 | 1.135 | 1.015 | 1.020 | 0.998 |
| 4 | (4,4) | 8 | 1.297 | 1.135 | 1.015 | 1.020 | 0.991 |

### Area and Fmax (FIFO + scoreboard block)

| warps | (IBUF,W) | cap | area µm² | vs (4,1) | Fmax TT | Fmax SS |
|---:|---|---:|---:|---:|---:|---:|
| 1 | (4,1) | 5 | 688 | +0.0% | 1723 | 1136 |
| 1 | (2,1) | 3 | 485 | -29.5% | 1762 | 1162 |
| 1 | (2,2) | 4 | 724 | +5.2% | 1709 | 1138 |
| 1 | (2,3) | 5 | 894 | +29.8% | 1710 | 1142 |
| 1 | (1,4) | 5 | 988 | +43.5% | 1612 | 1056 |
| 1 | (4,2) | 6 | 928 | +34.8% | 1691 | 1128 |
| 1 | (2,4) | 6 | 1048 | +52.2% | 1650 | 1080 |
| 1 | (4,4) | 8 | 1252 | +81.8% | 1675 | 1109 |
| 2 | (4,1) | 5 | 1286 | +0.0% | 1716 | 1154 |
| 2 | (2,1) | 3 | 879 | -31.6% | 1650 | 1117 |
| 2 | (2,2) | 4 | 1354 | +5.3% | 1647 | 1092 |
| 2 | (2,3) | 5 | 1687 | +31.2% | 1677 | 1115 |
| 2 | (1,4) | 5 | 1901 | +47.8% | 1626 | 1089 |
| 2 | (4,2) | 6 | 1771 | +37.8% | 1728 | 1152 |
| 2 | (2,4) | 6 | 2015 | +56.7% | 1623 | 1087 |
| 2 | (4,4) | 8 | 2434 | +89.3% | 1576 | 1049 |
| 4 | (4,1) | 5 | 2634 | +0.0% | 1392 | 936 |
| 4 | (2,1) | 3 | 1767 | -32.9% | 1444 | 957 |
| 4 | (2,2) | 4 | 2751 | +4.4% | 1640 | 1083 |
| 4 | (2,3) | 5 | 3398 | +29.0% | 1598 | 1050 |
| 4 | (1,4) | 5 | 3832 | +45.5% | 1575 | 1044 |
| 4 | (4,2) | 6 | 3574 | +35.7% | 1643 | 1091 |
| 4 | (2,4) | 6 | 4080 | +54.9% | 1579 | 1048 |
| 4 | (4,4) | 8 | 4895 | +85.9% | 1568 | 1036 |

### Performance per area, relative to (4,1) at the same warp count (speedup / area ratio)

| warps | (IBUF,W) | stream m0 | sync m2 | apps geomean |
|---:|---|---:|---:|---:|
| 1 | (4,1) | 1.000 | 1.000 | 1.000 |
| 1 | (2,1) | 1.246 | 1.253 | 1.419 |
| 1 | (2,2) | 1.106 | 1.100 | 0.965 |
| 1 | (2,3) | 0.896 | 0.891 | 0.782 |
| 1 | (1,4) | 0.810 | 0.806 | 0.707 |
| 1 | (4,2) | 0.863 | 0.858 | 0.753 |
| 1 | (2,4) | 0.764 | 0.760 | 0.667 |
| 1 | (4,4) | 0.639 | 0.636 | 0.558 |
| 2 | (4,1) | 1.000 | 1.000 | 1.000 |
| 2 | (2,1) | 1.309 | 1.314 | 1.461 |
| 2 | (2,2) | 1.298 | 1.296 | 0.966 |
| 2 | (2,3) | 1.042 | 1.040 | 0.777 |
| 2 | (1,4) | 0.925 | 0.923 | 0.691 |
| 2 | (4,2) | 0.992 | 0.991 | 0.738 |
| 2 | (2,4) | 0.872 | 0.871 | 0.651 |
| 2 | (4,4) | 0.722 | 0.721 | 0.539 |
| 4 | (4,1) | 1.000 | 1.000 | 1.000 |
| 4 | (2,1) | 1.411 | 1.384 | 1.486 |
| 4 | (2,2) | 1.225 | 1.086 | 0.975 |
| 4 | (2,3) | 1.005 | 0.880 | 0.786 |
| 4 | (1,4) | 0.891 | 0.780 | 0.698 |
| 4 | (4,2) | 0.952 | 0.837 | 0.750 |
| 4 | (2,4) | 0.837 | 0.733 | 0.655 |
| 4 | (4,4) | 0.698 | 0.611 | 0.546 |


**Marginal area per entry per warp** (from the table above, consistent across warp counts):
* FIFO entries: 2 → 4 costs about 100–110 µm² per entry. 1 → 2 costs about 60 µm².
* Window slots: the first slot (W 1 → 2) costs about 240–250 µm², and each later slot about 155–170 µm².

So moving one entry from the FIFO into the window costs roughly +50 to +140 µm² per warp, rather than nothing.

## 5. Pareto sets

Absolute performance, normalized to 1 warp (4,1). For the stream benchmark this is throughput
(warps × cycles(1w) / cycles). For the apps it is the geomean speedup.

### Pareto set, area vs stream throughput (×1 warp (4,1)), all warps

| warps | (IBUF,W) | area µm² | value |
|---:|---|---:|---:|
| 1 | (2,1) | 485 | 0.878 |
| 1 | (4,1) | 688 | 1.000 |
| 1 | (2,2) | 724 | 1.163 |
| 2 | (2,1) | 879 | 1.516 |
| 2 | (4,1) | 1286 | 1.694 |
| 2 | (2,2) | 1354 | 2.315 |
| 4 | (2,1) | 1767 | 3.288 |
| 4 | (4,1) | 2634 | 3.473 |
| 4 | (2,2) | 2751 | 4.444 |
| 4 | (2,3) | 3398 | 4.504 |

### Pareto set, area vs apps geomean (×1 warp (4,1)), all warps

| warps | (IBUF,W) | area µm² | value |
|---:|---|---:|---:|
| 1 | (2,1) | 485 | 1.000 |
| 1 | (2,2) | 724 | 1.015 |
| 2 | (2,1) | 879 | 1.929 |
| 2 | (4,1) | 1286 | 1.932 |
| 2 | (2,2) | 1354 | 1.965 |
| 2 | (2,3) | 1687 | 1.970 |
| 4 | (2,1) | 1767 | 3.446 |
| 4 | (4,1) | 2634 | 3.457 |
| 4 | (2,2) | 2751 | 3.521 |

Pareto within warp count (stream): 1w: (2,1), (4,1), (2,2); 2w: (2,1), (4,1), (2,2); 4w: (2,1), (4,1), (2,2), (2,3)

Pareto within warp count (sync): 1w: (2,1), (4,1), (2,2); 2w: (2,1), (4,1), (2,2); 4w: (2,1), (4,1), (2,2), (2,3)

Pareto within warp count (apps): 1w: (2,1), (2,2); 2w: (2,1), (4,1), (2,2), (2,3), (1,4); 4w: (2,1), (4,1), (2,2)

The equal-capacity points (2,3) and (1,4) are on the frontier in only two places:
* (2,3) at 4 warps for stream and sync, where it is +1.3% over (2,2) for +24% area;
* (2,3) and (1,4) within the 2-warp set for apps, where they are +0.3–0.4% over (2,2).

Everywhere else (2,2) dominates them. (4,2), the existing-style window, is never Pareto-optimal: (2,2) has equal
or better performance at 76–78% of its area.

## 6. Observations

1. **Equal capacity keeps the gains.**
   * At 1–2 warps, every window point gives identical stream and sync speedups: 1.163/1.157 at 1 warp and
     1.367/1.365 at 2 warps.
   * At 4 warps, (2,3) and (1,4) reach the W=4 numbers: m0 1.297 and m2 1.135–1.136.
   * The apps are within ±0.5% of (4,2)/(4,4) at all warp counts.
   * So given a window, the FIFO depth hardly matters.
2. **It does not save area relative to the baseline.** At 4 warps, (2,3) costs +29% and (1,4) +45% over (4,1).
   * (2,3) is 4–5% smaller than (4,2) with equal or better performance, so it is the better way to build a W>1
     window of total capacity ≈ 5–6.
   * (1,4) is larger than (4,2). It also has the lowest Fmax among the 1-warp designs (SS 1056 MHz vs 1136 MHz for
     (4,1)). A plausible cause is the 1-entry pipe buffer, whose `ready_in` is combinationally coupled to the window's
     ready, but the critical path was not inspected.
3. **Fewer slots is enough: (2,2), capacity 4.**
   * At 1 warp it matches capacity 8–9. The earlier result (ooo_bench §5.2) that 1 warp is fetch-bound still holds,
     but the window fixes it differently from a deeper FIFO. With W ≥ 2, the blocked consumer parks in slot 0 while
     independent instructions keep issuing through slot 1. The FIFO then never fills, and fetch never stops on credits.
   * At 4 warps (2,2) is 1.3% behind on m0 (1.280 vs 1.297). On sync and the apps it is equal or better:
     apps 1.019 vs 1.015 for (4,4).
   * Its performance per area relative to (4,1) is 1.10–1.30 on stream and 1.09–1.30 on sync. On the apps it is
     0.97, because (4,1) and the apps are both insensitive to buffering.
4. **The 4-deep FIFO is mostly wasted for in-order issue on the apps.**
   * (2,1) loses 0–0.3% apps geomean (stencil3d −1.5% to −2%) at 30–33% less area.
   * It does lose 5–12% on the miss-heavy benchmarks.
   * On the apps it is the best perf/area point (1.42–1.49× (4,1)).
   * Against (2,1), the window in (2,2) costs +49% (1 warp) to +56% (4 warps) area for +1.5–2.2% apps,
     +32–53% stream and +22–52% sync.
5. **Fmax.**
   * At 4 warps, every point except the two in-order ones exceeds (4,1): SS 1036–1091 MHz vs 936 MHz for (4,1) and
     957 MHz for (2,1). This is the same W=1 staging-path effect seen in the baseline sweep.
   * At 1–2 warps the SS spread across points is about 105 MHz.
   * These are single pre-layout mappings and are not used for ranking.

## 7. Verdict

An equal-capacity window keeps the window's gains but does not lower the area. Per warp, window slots cost about
1.4–2.4× a FIFO entry, so (2,3) and (1,4) are +29–31% and +44–48% larger than the baseline (4,1). (2,3) is still a
cheaper way than (4,2) to get the same speedup. The configuration that changes the picture is **(IBUF 2, W 2)**:
* +4–5% area over (4,1);
* 1.16× (1 warp), 1.37× (2 warps) and 1.28× (4 warps) on streaming misses, and 1.14–1.37× on synchronized stalls;
* +1.5–1.9% apps geomean.

It dominates (4,2) and the equal-capacity points almost everywhere. If the apps are the metric, the cheapest
design is the in-order (2,1), so the window's value still depends on the workload being memory-stall bound.

## 8. Files and reproduction

| File | Content |
|---|---|
| `perf_rtlsim.csv` | All rtlsim results (new runs, spot reruns, imported baseline points), with speedup vs (4,1) and a baseline-match flag |
| `cost_matrix.csv` | 24 designs: area, cell/FF counts, Fmax TT/SS/FF, slacks, testbench pass, netlist SHA-256 |
| `combined.csv` | Per (warps, IBUF, W): speedups vs (4,1), absolute throughput, area, Fmax |
| `cost_results/n<N>_i<I>_w<W>/` | Per-design reports (stat, timing, sweep boundaries, inputs.json with exact defines) |
| `run_rtl.sh`, `run_cost.sh`, `cost_flow.py`, `parse.py`, `make_report.py` | Runners and parsers |

```bash
# inside vortex-dev; build_rtl configured with --xlen=32 --tooldir=/opt/vortex-tools, THIRD_PARTY_DIR=/vortex/third_party
D=/vortex/.ignore/alt-isocap_wt/docs/ooo_alt/isocap
$D/run_rtl.sh "2i1 2i2 2i3 1i4 2i4" "1 2 4"            # hazard m0 m2 + 8 apps per point
$D/run_cost.sh "4:2:3 1:1:4 ..."                       # warps:ibuf:window; waits for a free synth slot
cd $D && python3 cost_flow.py collect && python3 parse.py && python3 make_report.py
```
Raw logs (`logs/`) are not committed.
