#!/usr/bin/env python3
"""Join the rtlsim performance sweeps with the synthesis cost matrix.

Usage: python3 docs/ooo_sweep/combine.py   (writes docs/ooo_sweep/combined.csv, prints markdown tables)
"""
import csv
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
WARPS = [1, 2, 4, 8]
WINS = [1, 2, 4, 8, 12]
# Rough per-config register-file area from cost/summary.md section 5 (package sram_cost.py defaults).
# Not measured; used only as a sensitivity column.
RF_SRAM_MODEL = {1: 1219, 2: 2038, 4: 3677, 8: 7354}


def rows(path):
    with open(os.path.join(HERE, path)) as f:
        return list(csv.DictReader(f))


cost = {(int(r['warps']), int(r['window'])): r for r in rows('cost/cost_matrix.csv')}

bench = {}
for r in rows('rtl_bench/ooo_bench_rtlsim.csv'):
    if r['passed'] == 'True' and r['window'].isdigit():
        bench[(r['mode'], int(r['warps']), int(r['window']))] = int(r['cycles'])

apps = {}
for r in rows('rtl_apps/apps_rtlsim.csv'):
    if r['status'] == 'PASS':
        apps[(r['app'], int(r['warps']), int(r['W']))] = int(r['cycles'])
# stencil3d cannot launch at 1 warp, so the cross-warp geomean uses the other 7 apps.
APPS = sorted({a for a, _, _ in apps if a != 'stencil3d'})


def bench_thr(mode, n, w):
    """Work per cycle (each warp does the same work), normalized to 1 warp, W=1."""
    return n * bench[(mode, 1, 1)] / bench[(mode, n, w)]


def apps_speedup(n, w):
    """Fixed problem size: geomean of cycles(1 warp, W=1) / cycles(n, w)."""
    return math.exp(sum(math.log(apps[(a, 1, 1)] / apps[(a, n, w)]) for a in APPS) / len(APPS))


out = []
for n in WARPS:
    for w in WINS:
        c = cost[(n, w)]
        area = float(c['cell_area_um2'])
        rf_area = area + RF_SRAM_MODEL[n]
        rec = {
            'warps': n, 'window': w, 'area_um2': round(area, 1), 'area_plus_rf_model_um2': round(rf_area, 1),
            'fmax_ss_mhz': int(c['fmax_ss_mhz']), 'fmax_tt_mhz': int(c['fmax_tt_mhz']),
            'stream_thr': round(bench_thr('m0', n, w), 3), 'sync_thr': round(bench_thr('m2', n, w), 3),
            'apps_speedup': round(apps_speedup(n, w), 3),
        }
        out.append(rec)

base = out[0]
for rec in out:
    for k in ('stream_thr', 'sync_thr', 'apps_speedup'):
        rec[k + '_per_area'] = round(rec[k] / rec['area_um2'] * base['area_um2'], 3)
        rec[k + '_per_area_rf'] = round(rec[k] / rec['area_plus_rf_model_um2'] * base['area_plus_rf_model_um2'], 3)

with open(os.path.join(HERE, 'combined.csv'), 'w', newline='') as f:
    wr = csv.DictWriter(f, fieldnames=list(out[0]))
    wr.writeheader()
    wr.writerows(out)


def table(title, key, fmt='{:.2f}'):
    print(f'\n**{title}**\n')
    print('| warps | ' + ' | '.join(f'W={w}' for w in WINS) + ' |')
    print('|---|' + '---:|' * len(WINS))
    for n in WARPS:
        vals = [next(r[key] for r in out if r['warps'] == n and r['window'] == w) for w in WINS]
        print(f'| {n} | ' + ' | '.join(fmt.format(v) for v in vals) + ' |')


table('Area of FIFO + scoreboard (µm²)', 'area_um2', '{:,.0f}')
table('Fmax at SS (MHz)', 'fmax_ss_mhz', '{:d}')
table('Streaming-miss throughput (ooo_bench m0, rtlsim, ×1 warp W=1)', 'stream_thr')
table('Synchronized-stall throughput (ooo_bench m2, rtlsim)', 'sync_thr')
table(f'Regression apps, geomean speedup vs 1 warp W=1 ({len(APPS)} apps, rtlsim)', 'apps_speedup')
table('Streaming throughput per area (measured boundary only, ×(1,1))', 'stream_thr_per_area')
table('Apps speedup per area (measured boundary only)', 'apps_speedup_per_area')
table('Apps speedup per area, boundary + modeled RF (rough)', 'apps_speedup_per_area_rf')
