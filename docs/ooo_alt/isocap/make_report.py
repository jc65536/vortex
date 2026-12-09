#!/usr/bin/env python3
"""Join perf_rtlsim.csv (parse.py) with cost_matrix.csv (cost_flow.py collect) -> combined.csv,
and print the markdown tables used in summary.md."""
import csv, math, os
HERE = os.path.dirname(os.path.abspath(__file__))
APPS = ['vecadd', 'sgemm', 'sgemv', 'dotproduct', 'conv3', 'relu', 'madmax']   # stencil3d can't launch at 1 warp
CFGS = [(4, 1), (2, 1), (2, 2), (2, 3), (1, 4), (4, 2), (2, 4), (4, 4)]
perf = {}
for r in csv.DictReader(open(os.path.join(HERE, 'perf_rtlsim.csv'))):
    if r['passed'] == 'True' and r['cycles']:
        perf[(int(r['warps']), int(r['ibuf']), int(r['window']), r['workload'])] = int(r['cycles'])
cost = {(int(r['warps']), int(r['ibuf']), int(r['window'])): r for r in csv.DictReader(open(os.path.join(HERE, 'cost_matrix.csv')))}
gm = lambda xs: math.exp(sum(map(math.log, xs)) / len(xs))

def metrics(n, ib, w):
    b = lambda wl: perf.get((n, 4, 1, wl))
    c = lambda wl: perf.get((n, ib, w, wl))
    s = {}
    for wl in ('m0', 'm2', 'stencil3d'):
        s[wl] = b(wl) / c(wl) if b(wl) and c(wl) else None
    ok = all(b(a) and c(a) for a in APPS)
    s['apps'] = gm([b(a) / c(a) for a in APPS]) if ok else None
    s['sgemv'] = b('sgemv') / c('sgemv') if b('sgemv') and c('sgemv') else None
    # absolute, normalized to 1 warp (4,1): throughput for bench, geomean speedup for apps
    s['m0_abs'] = n * perf[(1, 4, 1, 'm0')] / c('m0') if c('m0') else None
    s['apps_abs'] = gm([perf[(1, 4, 1, a)] / c(a) for a in APPS]) if ok else None
    k = cost.get((n, ib, w))
    s['area'] = float(k['cell_area_um2']) if k else None
    s['fmax_tt'] = int(k['fmax_tt_mhz']) if k else None
    s['fmax_ss'] = int(k['fmax_ss_mhz']) if k else None
    a0 = cost.get((n, 4, 1))
    s['area_rel'] = s['area'] / float(a0['cell_area_um2']) if k and a0 else None
    return s

rows = []
for n in (1, 2, 4):
    for ib, w in CFGS:
        s = metrics(n, ib, w)
        rows.append(dict(warps=n, ibuf=ib, window=w, capacity=ib + w, **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in s.items()}))
with open(os.path.join(HERE, 'combined.csv'), 'w', newline='') as f:
    wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)

f2 = lambda v, d=2: '–' if v is None else f'{v:.{d}f}'
pct = lambda v: '–' if v is None else f'{(v - 1) * 100:+.1f}%'
lab = lambda r: f"({r['ibuf']},{r['window']})"
print('\n### Performance vs (4,1) at the same warp count\n')
print('| warps | (IBUF,W) | cap | stream m0 | sync m2 | apps geomean (7) | sgemv | stencil3d |')
print('|---:|---|---:|---:|---:|---:|---:|---:|')
for r in rows:
    print(f"| {r['warps']} | {lab(r)} | {r['capacity']} | {f2(r['m0'],3)} | {f2(r['m2'],3)} | {f2(r['apps'],3)} | {f2(r['sgemv'],3)} | {f2(r['stencil3d'],3)} |")
print('\n### Area and Fmax (FIFO + scoreboard block)\n')
print('| warps | (IBUF,W) | cap | area µm² | vs (4,1) | Fmax TT | Fmax SS |')
print('|---:|---|---:|---:|---:|---:|---:|')
for r in rows:
    print(f"| {r['warps']} | {lab(r)} | {r['capacity']} | {f2(r['area'],0) if r['area'] else '–'} | {pct(r['area_rel'])} | {r['fmax_tt'] or '–'} | {r['fmax_ss'] or '–'} |")
print('\n### Performance per area, relative to (4,1) at the same warp count (speedup / area ratio)\n')
print('| warps | (IBUF,W) | stream m0 | sync m2 | apps geomean |')
print('|---:|---|---:|---:|---:|')
for r in rows:
    pa = lambda k: f2(r[k] / r['area_rel'], 3) if r[k] and r['area_rel'] else '–'
    print(f"| {r['warps']} | {lab(r)} | {pa('m0')} | {pa('m2')} | {pa('apps')} |")

def pareto(key):
    pts = [r for r in rows if r[key] and r['area']]
    keep = [r for r in pts if not any((o['area'] <= r['area'] and o[key] >= r[key]) and
                                      (o['area'] < r['area'] or o[key] > r[key]) for o in pts)]
    return sorted(keep, key=lambda r: r['area'])
for key, name in (('m0_abs', 'stream throughput (×1 warp (4,1))'), ('apps_abs', 'apps geomean (×1 warp (4,1))')):
    print(f'\n### Pareto set, area vs {name}, all warps\n')
    print('| warps | (IBUF,W) | area µm² | value |')
    print('|---:|---|---:|---:|')
    for r in pareto(key):
        print(f"| {r['warps']} | {lab(r)} | {r['area']:.0f} | {r[key]:.3f} |")
for key, name in (('m0', 'stream'), ('m2', 'sync'), ('apps', 'apps')):
    print(f'\nPareto within warp count ({name}): ' + '; '.join(
        f"{n}w: " + ', '.join(lab(r) for r in sorted([r for r in rows if r['warps'] == n and r[key] and r['area']
            and not any(o['warps'] == n and o[key] and o['area'] and o['area'] <= r['area'] and o[key] >= r[key]
                        and (o['area'] < r['area'] or o[key] > r[key]) for o in rows)], key=lambda r: r['area']))
        for n in (1, 2, 4)))
