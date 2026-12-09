# Alternative Designs for the OoO Issue Window

This follows up the warps × W sweep ([../ooo_sweep/README.md](../ooo_sweep/README.md)). That sweep found three
problems with the current window:

1. **Fetch limits 1–2 warps.** A warp can't be fetched again until its previous instruction is decoded (about
   1 instruction every 9 cycles). So at 1 warp the whole window gain is extra buffering.
2. **The window can hurt at 8 warps.** On rtlsim, sgemv runs at 0.96–0.98× and conv3 at about 0.98×.
3. **Area grows linearly with W** (about 240 µm² per warp at W=2, 570 at W=4), while the gain stops growing at W=2–4.

We tested one alternative per problem, plus one change to the buffer split, each on its own branch based on `ooo-sweep`.
All runs are rtlsim. All area numbers use the same ASAP7 cost flow. W ≥ 8, pointer-chase and busy-other-warps were
dropped from these sweeps, because the earlier sweep showed they never benefit; chase was kept only for the fetch
study.

| Branch | Idea | Targets | Change | Verdict |
|---|---|---|---|---|
| `alt-fetch` | **Early fetch unlock**: predecode the opcode at the I-cache response and re-enable fetch for non-control instructions there (non-speculative) | problem 1 | knob `VX_CFG_FETCH_EARLY_UNLOCK`, ~95 RTL lines | **Adopt.** Best result |
| `alt-isocap` | **Equal-capacity split**: move instruction-buffer entries into window slots (IBUF, W) | problems 1, 3 | config only | **Adopt (IBUF 2, W 2)** |
| `alt-area` | **Area-reduced window**: per-entry busy bits, payload kept in fixed slots | problem 3 | replaces `VX_issue_window`, cycle-identical | **Adopt at W=2**; W=4 costs Fmax |
| `alt-priority` | **In-order-first arbitration**: reordered picks issue only when no warp has an in-order pick | problem 2 | knob `VX_CFG_ISSUE_OOO_FALLBACK` | **Reject.** No gain, −6–7% Fmax |

Each branch has `docs/ooo_alt/<name>/summary.md` with method, verification, tables and data.

## Results

### Early fetch unlock (`alt-fetch`)

Speedups are relative to baseline (IBUF 4, W=1). The fetch loop shrinks from 9 to 7 cycles per instruction, the
minimum without speculation.

| | baseline W=2 | unlock, W=1 | unlock + W=2 |
|---|---:|---:|---:|
| stream, 1 / 2 / 4 warps | 1.16 / 1.37 / 1.29 | 1.10 / 1.06 / 1.03 | **1.47 / 1.72 / 1.46** |
| sync, 1 / 2 / 4 warps | 1.16 / 1.37 / 1.14 | 1.09 / 1.10 / 1.02 | **1.45 / 1.70 / 1.15** |
| apps geomean, 1 / 2 / 4 warps | 1.015 / 1.017 / 1.018 | **1.119 / 1.113 / 1.068** | **1.147 / 1.143 / 1.103** |

- **Area.** Unlock adds about 2–4 µm² per core, about 1% of a W=2 window.
- **The two combine better than either alone.** With faster fetch, reordering itself beats an in-order core with more
  buffer slots by 1.17–1.25× at 1–2 warps. Before, that gain was 1.00×.
- **Caution.** The swept variant ("level 2") adds a path from the I-cache response to warp select, so it needs a real
  timing check at ≥ 8 warps. "Level 1" is timing-safe and keeps about half the gain.
- **Not yet done.** SimX was not updated.

### Equal-capacity split (`alt-isocap`)

Each cell is stream / sync / apps speedup vs (4,1) at 4 warps. Area changes are vs (4,1) over 1–4 warps.

| (IBUF, W) | capacity | 4-warp speedup | area vs (4,1) |
|---|---:|---|---:|
| (4,1) baseline | 5 | 1 / 1 / 1 | 0 |
| (2,1) | 3 | 0.95 / 0.93 / 0.997 | −30 to −33% |
| **(2,2)** | 4 | 1.28 / 1.135 / 1.019 | **+4 to +5%** |
| (4,2) | 6 | 1.29 / 1.135 / 1.018 | +35 to +38% |
| (2,3), (1,4) | 5 | 1.30 / 1.135 / 1.01–1.02 | +29 to +48% |

- **Gains match at low warp counts.** At 1–2 warps, every window configuration gives the same gain: 1.16× and 1.37× on
  stream.
- **Why (2,2) wins.** One window slot holds the blocked instruction, so fetch never stalls. A window slot costs about
  1.4–2.4× as much area as a buffer entry, so swapping entries one-for-one doesn't save area. Using fewer slots does.
- **(4,2) never makes the Pareto set.**
- **Caveat.** The 4-entry buffer barely helps in-order apps: (2,1) loses only 0–0.3%.

### Area-reduced window (`alt-area`)

Results are cycle-identical on all 16 equivalence runs.

| | W=2 | W=4 |
|---|---:|---:|
| window cost per warp, before → after (µm²) | ~240 → ~105–120 | ~570 → ~325–360 |
| Fmax SS change, 4 / 8 warps | −33 / −7 MHz | −97 / −66 MHz (8 warps misses 800 MHz SS by 3.6 ps) |

- **Where the window's area went.** Nearly half went to checking every entry against the 64-bit busy-register map each
  cycle; about a fifth went to shifting payload bits the window never reads.
- **Fixes.** Each entry now stores its own busy bits, and the payload stays in fixed slots.
- **Timing cost at W=4.** The new path from writeback `rd` to ready costs Fmax at W=4. At W=2 it doesn't matter.

### In-order-first arbitration (`alt-priority`)

- **Performance.** Excluding sgemv, app geomeans stay within ±0.3% of the baseline window. At 8 warps, sgemv gets
  slightly worse (0.978×) and conv3 is flat.
- **Cost.** Area is unchanged, and Fmax drops 6–7%.
- **What it disproved.** Reordered issues were filling idle cycles; they weren't taking slots from other warps. That
  disproves problem 2's hypothesis.
- **What does explain part of it.** conv3's 8-warp slowdown comes from extra buffering: an in-order run with an
  8-entry buffer is slower still. sgemv's is still unexplained.

## Recommended design

> **Update:** the combination has since been built and measured in [../ooo_merged/summary.md](../ooo_merged/summary.md).
> IBUF 2 + W=2 + the area-reduced window + early unlock (level 2) is 14.5–15.5% smaller than the in-order
> baseline block. It is 1.11–1.15× faster on the apps and 1.42–1.72× faster on stream at 1–4 warps, with no
> regressions. The projection below was written before that run.

The three adopted changes are independent, so the natural next design combines them. Combined behavior and area have
not been simulated or synthesized; this is the next experiment to run, not a result:

- early fetch unlock, level 1 or 2 (depending on timing);
- IBUF 2, W 2;
- the area-reduced window.

At 4 warps, (IBUF 2, W 2) measured 2751 µm² vs 2634 for the baseline. The area-reduced window saved about 130 µm² per
warp at W=2 under IBUF 4. If that saving carries over to IBUF 2, the combined design would be smaller than today's
in-order baseline. It would also keep the window and fetch gains measured above (apps 1.10–1.15×, stream
1.46–1.72× at 1–4 warps). For comparison, adding warps still delivers more: 2 baseline warps reach 1.69× on stream and
1.93× on the apps, relative to 1 warp (../ooo_sweep/README.md §1). Early unlock would also speed up those
larger-warp designs. An equal-area comparison of warps vs window with early unlock enabled has not been run.
