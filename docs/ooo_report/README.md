# CS254A Project #3: Per-Warp OoO Issue Window — Report and Data Guide

Authors: Jason Cheng, Yimeng Sun. Branch `ooo-issue-window` of https://github.com/jc65536/vortex (Vortex v3.0 base).

## The report

| File | Contents |
|---|---|
| [report.pdf](report.pdf) | 4-page final report: motivation and research questions, design, optimizations, results, artifact evaluation |
| [report.tex](report.tex) | LaTeX source (IEEEtran; diagrams are TikZ inside the file). Build: `pdflatex report.tex` twice |
| [figs/speedup_vs_w.pdf](figs/speedup_vs_w.pdf) | Fig. 3, copied from `docs/ooo_sweep32/figs/` |

## Sweep data (warps 1–32 × W 1–12): `docs/ooo_sweep32/`

Area-reduced window, `IBUF_SIZE`=4, early fetch unlock off. Warps {1,2,4,8,16,32} × W {1,2,4,8,12}, plus
equal-buffering in-order controls (W=1 with a larger `IBUF_SIZE`). Cost covers warps 1–16.

| File | Contents |
|---|---|
| [README.md](../ooo_sweep32/README.md) | What was run, pass/fail counts, headline findings, comparison with the original window |
| [tables.md](../ooo_sweep32/tables.md) | All generated tables: throughput, speedup vs W=1, OoO-only gains, SimX vs rtlsim |
| [perf_rtlsim.csv](../ooo_sweep32/perf_rtlsim.csv), [perf_simx.csv](../ooo_sweep32/perf_simx.csv) | One row per run: workload, warps, W, IBUF, instructions, cycles, IPC, pass |
| [combined.csv](../ooo_sweep32/combined.csv) | rtlsim performance joined with area and Fmax |
| [preopt_cmp.csv](../ooo_sweep32/preopt_cmp.csv) | Cycle-for-cycle comparison with the original (pre-optimization) window sweep |
| [cost/cost_matrix.csv](../ooo_sweep32/cost/cost_matrix.csv) | ASAP7 area, cell/FF count, Fmax at TT/SS/FF for 25 designs |
| [cost/results/](../ooo_sweep32/cost/results/) | Per-design synthesis and STA reports (`n<warps>_i4_w<W>/`) |
| [figs/](../ooo_sweep32/figs/) | `speedup_vs_w`, `cost_vs_w`, `perf_vs_area` (PDF and PNG) |
| [scripts/](../ooo_sweep32/scripts/) | `master.sh` (runs SimX → rtlsim → cost), `worker.sh`, `run_cfg.sh` |
| [tabulate.py](../ooo_sweep32/tabulate.py), [figures.py](../ooo_sweep32/figures.py) | Log parser → CSVs/tables; figure generator (needs matplotlib) |

Raw simulation logs are not committed. `master.sh` writes them to `.ignore/sweep32/out/{bench,apps}/{simx,rtlsim}/`
(override with `OUT=`), and `tabulate.py` reads them from there (override with `--logs`).

## Earlier results used in the report

| Directory | Contents |
|---|---|
| [docs/ooo_window/](../ooo_window/) | First implementation, W ∈ {1,2,4,6,8}: regression results, architecture notes |
| [docs/ooo_bench/](../ooo_bench/) | Benchmark suite (stream / chase / sync / hetero) and the SimX Q1 scenario results |
| [docs/ooo_sweep/](../ooo_sweep/) | Original-window sweep, warps 1–8 × W 1–12 (the "pre-optimization" area numbers) |
| [docs/ooo_alt/](../ooo_alt/) | The three optimizations studied separately: early fetch unlock, smaller ibuffer, area-reduced window |
| [docs/ooo_merged/](../ooo_merged/) | Optimized design (IBUF 2, W 2, area-reduced window, early unlock): verification, speedups, area |

## Reproducing

See Section IV of the report. In short, from a configured `build/`:

```bash
CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=4" ./ci/blackbox.sh --driver=rtlsim --app=ooo_hazard --warps=4
CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=4" ./ci/blackbox.sh --driver=rtlsim --app=ooo_bench "--args=-m0 -s32" --warps=4 --perf=1
```

The full sweep is `docs/ooo_sweep32/scripts/master.sh`, run from the repo root with `TOOLDIR` set. It takes about 3 h on
16 cores and peaks at about 27 GB of memory, during the 16-warp W=12 synthesis.
