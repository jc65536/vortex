# Per-Warp OoO Issue Window — Scenario Benchmarks

CS254A Project #3: Out-of-Order Execution

This document covers the hypothesis we tested, the benchmark suite we built for it
(`tests/regression/ooo_bench`), and the measured results on SimX and rtlsim. The window under
test adds a per-warp out-of-order issue window of 1–8 entries, set by `VX_CFG_ISSUE_WINDOW_SIZE`
(W). W=1 is the original in-order Vortex issue stage. Design: [../ooo_window/architecture.md](../ooo_window/architecture.md).

## 1. Hypothesis

A GPU hides latency mainly by **switching warps**: while one warp waits on a cache miss, another
issues. An in-order issue window per warp can only add value when warp switching *can't* hide the
stall. We expected:

| # | Scenario | Prediction |
|---|---|---|
| H1 | Other warps have independent work to issue while one warp stalls | Little or no gain; warp switching already hides the stall |
| H2 | All warps stall at the same moment (e.g. right after a barrier) | Large gain; there is nobody to switch to |
| H3 | Very few warps are active | Large gain; there is nobody to switch to |
| H4 | Control: the code behind a stall depends on it | No gain; there is nothing to reorder |

## 2. Summary of results

| # | Result |
|---|---|
| H1 | **Confirmed.** When compute-only warps keep the issue slot busy (`hetero -c2`), OoO gives 1.00× at 2–4 warps. At 8 warps, OoO is slower (0.87–0.96×) because extra outstanding misses overload memory. |
| H2 | **Confirmed.** With a barrier before every round of loads (`sync`), OoO still gains 1.06–1.15× at 8 warps, while the same work without the barrier (`stream`) loses 4–12%. |
| H3 | **Partly.** At 1–2 warps the window is 1.29× faster, but an in-order core with the same amount of instruction buffering is just as fast. One Vortex warp is limited by fetch, not by memory latency (§5.2). OoO-specific gains peak at **4 warps** (1.11–1.29×). |
| H4 | **Confirmed.** Pointer chasing (`chase`): OoO-specific gain 0.95–1.00×, and `issue_ooo` ≈ 0. |

W=1 matches the unmodified Vortex v3.0 cycle-for-cycle on all 16 points we checked. W=2 already
captures almost all of the benefit.

## 3. Benchmark suite: `tests/regression/ooo_bench`

Each warp walks through memory in **steps** of 4 loads. Every load touches a new 64-byte line, and
the footprint (64–512 KB) is far larger than the 16 KB D-cache, so **every load misses**.

The loop body is one inline-asm block, so the compiler can't reorder it. The issue stage sees
exactly this order:

```
stream / sync / hetero:               chase (control):
  lw   v0, 0(p0)    <- miss              lw   v0, 0(q)       <- miss
  add  a0, a0, v0   <- blocked           add  a0, a0, v0     <- blocked
  addi c0..c3  x8   <- independent       add  c0..c3, v0 x8  <- all blocked on v0
  lw   v1, 0(p1)    <- independent       lw   v1, 0(v0)      <- address comes from v0
  ...  (4 loads per step)                ...  (4 loads per step)
```

| `-m` | Mode | What each warp does | Tests |
|---|---|---|---|
| 0 | stream | The code above; load addresses don't depend on earlier loads | H3 (vary warps), H1 at 8 warps |
| 1 | chase | Same lines in the same order, but each address is the previous load's value, and all shadow work depends on the load | H4 |
| 2 | sync | `stream` with a block-wide `__syncthreads()` before every step | H2 |
| 3 | hetero | Even warps run `stream`. Odd warps run the same instruction mix with loads replaced by `addi`, for `-c` times as many steps | H1 (`-c2`: compute warps outlast memory warps; `-c1`: they finish early) |

Other flags:
- `-s` sets the number of steps (32 in all runs).
- `blackbox.sh --warps=N` sets the warp count.

The machine is 1 core with 4 threads per warp, and the kernel runs as a single block. The host
checks every accumulator; all 166 runs passed.

### 3.1 Methodology: separating OoO from extra buffering

The window does two things at once:
1. it issues instructions out of order;
2. each window entry is also one more decoded instruction the warp can hold, so it adds buffer slots.

The second effect alone can produce large speedups (§5.2). So every window size is paired with an
**in-order control**: W=1, with the instruction buffer enlarged to the same total capacity.

| Window | SimX control (`VX_CFG_IBUF_SIZE`) | rtlsim control |
|---|---|---|
| W=2 | 5 | – |
| W=4 | 7 | 8 (RTL needs a power of 2, so the in-order core gets one *extra* slot; the comparison is conservative) |
| W=8 | 11 | – |

Each result is reported two ways:
- **total** = cycles(W=1) / cycles(W): what the window delivers as built.
- **OoO-only** = cycles(control) / cycles(W): the gain from out-of-order issue itself, with
  buffering equal.

`issue_ooo` counts instructions issued ahead of an older, still-waiting instruction.

## 4. Results

### 4.1 SimX (all modes × warps 1/2/4/8 × W 1/2/4/8, plus controls)

| mode | warps | W=1 cycles | W=2 total | W=2 **OoO-only** | W=2 issue_ooo | W=4 total | W=4 **OoO-only** | W=4 issue_ooo | W=8 total | W=8 **OoO-only** | W=8 issue_ooo |
|---|---|---|---|---|---|---|---|---|---|---|---|
| stream | 1 | 18504 | 1.288 | 1.206 | 754 | 1.288 | 1.049 | 754 | 1.288 | 1.000 | 754 |
| stream | 2 | 18588 | 1.287 | 1.208 | 1917 | 1.287 | 1.058 | 1917 | 1.287 | 1.013 | 1917 |
| stream | 4 | 19353 | 1.296 | **1.287** | 4415 | 1.315 | **1.286** | 5212 | 1.315 | 1.111 | 5212 |
| stream | 8 | 27623 | 0.979 | 0.963 | 5353 | 0.942 | 0.913 | 6561 | 0.911 | 0.882 | 6054 |
| chase (control) | 1 | 17635 | 1.071 | 1.000 | 0 | 1.241 | 1.000 | 0 | 1.306 | 1.000 | 0 |
| chase (control) | 2 | 17719 | 1.069 | 1.000 | 0 | 1.218 | 1.000 | 0 | 1.261 | 0.981 | 134 |
| chase (control) | 4 | 18498 | 1.004 | 1.000 | 2 | 1.036 | 1.000 | 7 | 1.048 | 0.986 | 480 |
| chase (control) | 8 | 26327 | 0.989 | 0.998 | 229 | 0.987 | 0.987 | 501 | 0.945 | 0.946 | 1014 |
| sync | 1 | 19059 | 1.276 | 1.199 | 753 | 1.276 | 1.047 | 753 | 1.276 | 1.000 | 753 |
| sync | 2 | 20008 | 1.330 | 1.254 | 1916 | 1.330 | 1.105 | 1916 | 1.330 | 1.029 | 1916 |
| sync | 4 | 22469 | 1.144 | 1.132 | 4734 | 1.145 | 1.099 | 4743 | 1.145 | 1.070 | 4743 |
| sync | 8 | 35686 | 1.109 | **1.096** | 9157 | 1.193 | **1.150** | 8706 | 1.112 | **1.058** | 8975 |
| hetero, -c1 | 2 | 18797 | 1.299 | 1.220 | 782 | 1.299 | 1.061 | 782 | 1.299 | 1.001 | 782 |
| hetero, -c1 | 4 | 19127 | 1.314 | 1.240 | 1852 | 1.314 | 1.097 | 1852 | 1.314 | 1.048 | 1852 |
| hetero, -c1 | 8 | 28218 | 1.046 | 1.049 | 2578 | 0.991 | 0.967 | 3116 | 0.963 | 0.930 | 3042 |
| hetero, -c2 | 2 | 25752 | 1.002 | **1.001** | 782 | 1.002 | **1.002** | 782 | 1.002 | **1.002** | 782 |
| hetero, -c2 | 4 | 25860 | 1.003 | **1.004** | 1850 | 1.003 | **1.007** | 1850 | 1.003 | **1.009** | 1850 |
| hetero, -c2 | 8 | 40793 | 0.987 | 0.964 | 2574 | 0.932 | 0.920 | 3536 | 0.885 | 0.871 | 3378 |

### 4.2 rtlsim (warps 1 and 4, W=4, control IBUF_SIZE=8)

| mode | warps | W=1 cycles | W=4 total | W=4 **OoO-only** | W=4 issue_ooo |
|---|---|---|---|---|---|
| stream | 1 | 16635 | 1.163 | 1.000 | 754 |
| stream | 4 | 19158 | 1.297 | **1.118** | 5300 |
| chase (control) | 1 | 15767 | 1.173 | 1.000 | 0 |
| chase (control) | 4 | 18255 | 1.040 | 0.988 | 38 |
| sync | 1 | 17279 | 1.157 | 1.000 | 753 |
| sync | 4 | 22446 | 1.136 | **1.069** | 4738 |
| hetero, -c1 | 4 | 18296 | 1.262 | 1.051 | 1971 |
| hetero, -c2 | 4 | 25818 | 1.003 | **1.008** | 1966 |

The RTL agrees with SimX:
- no OoO-only gain at 1 warp;
- the largest gain for `stream` at 4 warps;
- ≈1.00 for the control and for `hetero -c2`.

### 4.3 W=1 vs unmodified Vortex v3.0

We ran the benchmark on a pristine v3.0 checkout, with every mode at 1 and 4 warps (hetero at 4
only), on both SimX and rtlsim. W=1 cycle counts are **identical in all 16 of 16** cases.

## 5. Analysis

### 5.1 H1: other warps with independent work make OoO redundant

In `hetero -c2`, the compute-only warps occupy the single issue slot for longer than the memory
warps take. A memory warp's stall costs nothing, because another warp issues in its place. Speeding
up the memory warps can't shorten the run, so OoO-only is 1.00–1.01 at 2–4 warps.

`stream` at 8 warps is the same situation with identical warps, and here OoO is *slower*. The
window lets each warp have more misses outstanding at once, and memory is already the bottleneck:

| stream, 8 warps | W=1 | W=1, IBUF=11 | W=8 |
|---|---|---|---|
| avg load latency (cycles) | 63.8 | 69.1 | 72.3 |
| total cycles | 27,623 | 26,731 | 30,320 |

We haven't root-caused this further. A likely contributor is DRAM row locality: with the window,
one warp's 4 loads (2 KB apart) are in flight together and compete for different rows.

### 5.2 H3: few warps are fetch-bound, so buffering matters more than reordering

After Vortex fetches an instruction for a warp, it won't fetch for that warp again until the
instruction has been decoded. With an I-cache latency of ~5 cycles, one warp gets **at most about
one instruction every ~9 cycles**. The best 1-warp result is IPC 0.106 ≈ 1/9.4, right at that
ceiling.

- **In order, 5-slot buffer** (W=1, IBUF_SIZE=4): a load miss blocks issue for ~44 cycles. Fetch
  fills the remaining slots and then has to stop, because there are no free slots, i.e. no fetch
  credits. When the load returns, the buffered instructions drain in a few cycles, and the warp is
  back to waiting ~9 cycles per fetched instruction. **The miss and the fetch latency are paid one
  after the other.**
- **More slots** (either W>1 or a bigger IBUF): fetch keeps going during the miss and stores more
  instructions. The miss now overlaps with fetch, which is the real bottleneck.

The pointer-chase control shows this directly: at 1 warp, W=8 is 1.31× faster with
`issue_ooo = 0`. Nothing was reordered; the speedup is pure capacity. The in-order control with the
same capacity (IBUF_SIZE=11) gives exactly the same cycles (13,503 vs 13,503).

OoO-specific gains therefore peak at **4 warps**. There, the front end supplies enough instructions
that memory latency is the limit again, and only OoO can overlap one warp's independent misses.

**Implication:** for OoO to pay off at low occupancy, Vortex would also need to fetch ahead within a
warp, i.e. not stall the warp until decode for non-control instructions.

### 5.3 H2: synchronized stalls keep OoO useful at high occupancy

`sync` makes every warp reach its loads at the same moment, so no other warp is ready to switch to,
even with 8 warps. OoO-only stays at 1.06–1.15 at 8 warps, while the same work without the barrier
loses 4–12%. This is the clearest case where the window does something warp switching can't.

### 5.4 H4: no independent work, nothing to reorder

In `chase`, everything behind a load depends on it, and the next load needs its value. `issue_ooo`
is 0 at 1–2 warps and small elsewhere, and OoO-only is 0.95–1.00. Without the equal-buffering
control, the 1.31× from §5.2 would have been wrongly credited to OoO.

## 6. Caveats

- **Synthetic, best-case code.** Every load misses and is followed by 8 independent ALU ops in a
  fixed order. Standard regression kernels (vecadd, sgemm, ...) gain only 0–3% geomean
  ([../ooo_window/README.md](../ooo_window/README.md)) from the
  window, with sgemv the exception at up to 12%.
- **One machine config:** 1 core, 4 threads per warp, L1 only, default memory model. The 8-warp
  results depend on the memory system.
- **rtlsim coverage:** only W=4 at 1 and 4 warps. Its control has one extra buffer slot.
- **SimX controls** use IBUF_SIZE 5, 7 and 11. SimX accepts sizes that aren't powers of 2; the RTL
  doesn't.

## 7. Reproducing

Run inside the `vortex-dev` container from a configured build directory, with the issue-window
implementation present (`VX_CFG_ISSUE_WINDOW_SIZE`). Single run:

```bash
CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=4" ./ci/blackbox.sh --driver=simx --app=ooo_bench \
  --args="-m2 -s32" --warps=8 --perf=1
```

Full sweep and tables:

```bash
# window spec: N (window N), NiM (window N with IBUF_SIZE M), base (no flags)
docs/ooo_bench/sweep.sh <build_dir> <out_root>/opt simx "m0 m1 m2 m3c1 m3c2" "1 2 4 8" "1 2 4 8 1i5 1i7 1i11"
python3 docs/ooo_bench/tabulate.py <out_root>   # writes <out_root>/ooo_bench.csv, prints the tables
```

| File | Contents |
|---|---|
| `ooo_bench.csv` | Every run: driver, mode, warps, window, passed, instrs, cycles, issue_ooo, load_lat, scrb_pct |
| `sweep.sh` | Sweep runner. Writes one log per run to `<out>/<driver>/<mode>_n<warps>_w<window>.log` |
| `tabulate.py` | Parses those logs into the CSV and the tables above |

The raw logs, 166 runs, aren't committed. Regenerate them with `sweep.sh`.
