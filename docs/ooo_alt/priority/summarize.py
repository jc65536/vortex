#!/usr/bin/env python3
"""Parse logs/<tag>/w<W>/<job>_warps<N>.log (run.sh) and join with the ooo-sweep
baseline CSVs. Writes priority_rtlsim.csv and prints the markdown tables.
Usage: summarize.py [tag=on] [baseline_dir]"""
import csv, glob, math, os, re, sys

here = os.path.dirname(os.path.abspath(__file__))
tag = sys.argv[1] if len(sys.argv) > 1 else 'on'
bdir = sys.argv[2] if len(sys.argv) > 2 else '/home/jason/projects/vortex/.ignore/ooo_sweep_wt/docs/ooo_sweep'
if not os.path.isdir(bdir):
    bdir = '/vortex/.ignore/ooo_sweep_wt/docs/ooo_sweep'
APPS = ['vecadd', 'sgemm', 'sgemv', 'dotproduct', 'conv3', 'stencil3d', 'relu', 'madmax']
MODES = ['m0', 'm2']

base = {}
for r in csv.DictReader(open(f'{bdir}/rtl_bench/ooo_bench_rtlsim.csv')):
    if r['window'].isdigit():
        base[(r['mode'], int(r['warps']), int(r['window']))] = dict(
            cycles=int(r['cycles']), instrs=int(r['instrs']), ooo=int(r['issue_ooo']), load_lat=float(r['load_lat']))
for r in csv.DictReader(open(f'{bdir}/rtl_apps/apps_rtlsim.csv')):
    if r['status'] == 'PASS':
        base[(r['app'], int(r['warps']), int(r['W']))] = dict(
            cycles=int(r['cycles']), instrs=int(r['instrs']), ooo=int(r['issue_ooo'] or 0),
            load_lat=float(r['perf_memory_load_lat'] or 0))

rows = {}
for path in glob.glob(os.path.join(here, 'logs', tag, 'w*', '*.log')):
    m = re.match(r'(\w+)_warps(\d+)\.log', os.path.basename(path))
    w = int(os.path.basename(os.path.dirname(path))[1:])
    text = open(path, errors='replace').read()
    get = lambda pat: (re.findall(pat, text) or [None])[-1]
    ex = get(r'### EXIT: (-?\d+)')
    fb = get(r'VX_CFG_ISSUE_OOO_FALLBACK=(\d+)')
    ooo = get(r'issue_ooo=(\d+)')
    rows[(m.group(1), int(m.group(2)), w)] = dict(
        fallback=int(fb) if fb else 0, passed=('PASSED' in text and ex == '0'),
        cycles=int(get(r'cycles=(\d+)') or 0), instrs=int(get(r'PERF: instrs=(\d+)') or 0),
        ooo=int(ooo) if ooo else 0, load_lat=float(get(r'load_lat=([\d.]+)') or 0))

out = os.path.join(here, f'priority_rtlsim.csv' if tag == 'on' else f'priority_rtlsim_{tag}.csv')
with open(out, 'w', newline='') as f:
    wr = csv.writer(f)
    wr.writerow(['job', 'warps', 'W', 'fallback', 'passed', 'instrs', 'cycles', 'issue_ooo', 'load_lat',
                 'base_w1_cycles', 'base_sameW_cycles', 'base_sameW_issue_ooo', 'base_sameW_load_lat',
                 'instrs_match_base', 'speedup_vs_w1', 'speedup_vs_base_sameW'])
    for k in sorted(rows, key=lambda k: ((APPS + MODES).index(k[0]) if k[0] in APPS + MODES else 99, k[1], k[2])):
        r = rows[k]; b1 = base.get((k[0], k[1], 1)); bw = base.get(k)
        wr.writerow([*k, r['fallback'], r['passed'], r['instrs'], r['cycles'], r['ooo'], r['load_lat'],
                     b1 and b1['cycles'], bw and bw['cycles'], bw and bw['ooo'], bw and bw['load_lat'],
                     bw and bw['instrs'] == r['instrs'],
                     b1 and r['cycles'] and round(b1['cycles'] / r['cycles'], 4), bw and r['cycles'] and round(bw['cycles'] / r['cycles'], 4)])
print(f'wrote {out} ({len(rows)} rows, {sum(r["passed"] for r in rows.values())} passed)\n')

warps = sorted({k[1] for k in rows}); wins = sorted({k[2] for k in rows})
def cell(job, n, w):
    r = rows.get((job, n, w)); b1 = base.get((job, n, 1)); bw = base.get((job, n, w))
    if not (r and r['passed'] and b1 and bw):
        return 'n/a'
    return f"{b1['cycles']/bw['cycles']:.3f} → **{b1['cycles']/r['cycles']:.3f}** ({bw['cycles']/r['cycles']:.3f})"
hdr = '| job | warps | ' + ' | '.join(f'W={w}' for w in wins) + ' |'
print('Speedup vs baseline W=1: baseline-window → **fallback** (fallback vs baseline same W)\n')
print(hdr); print('|---|---:|' + '---:|' * len(wins))
for job in MODES + APPS:
    for n in warps:
        if any((job, n, w) in rows for w in wins):
            print(f'| {job} | {n} | ' + ' | '.join(cell(job, n, w) for w in wins) + ' |')

def gm(xs):
    return math.exp(sum(map(math.log, xs)) / len(xs)) if xs else float('nan')
print('\nGeomean over the 8 apps (speedup vs baseline W=1)\n')
print('| warps | W | baseline window | fallback | fallback / baseline same W |')
print('|---:|---:|---:|---:|---:|')
for n in warps:
    for w in wins:
        ks = [(a, n, w) for a in APPS if (a, n, w) in rows and rows[(a, n, w)]['passed'] and (a, n, 1) in base and (a, n, w) in base]
        if not ks:
            continue
        bwin = gm([base[(a, n, 1)]['cycles'] / base[(a, n, w)]['cycles'] for a, n, w in ks])
        fbk = gm([base[(a, n, 1)]['cycles'] / rows[(a, n, w)]['cycles'] for a, n, w in ks])
        rel = gm([base[(a, n, w)]['cycles'] / rows[(a, n, w)]['cycles'] for a, n, w in ks])
        print(f'| {n} | {w} | {bwin:.4f} | {fbk:.4f} | {rel:.4f} ({len(ks)} apps) |')

print('\nissue_ooo and avg load latency (baseline same W → fallback)\n')
print('| job | warps | W | issue_ooo | load_lat |')
print('|---|---:|---:|---:|---:|')
for job in MODES + APPS:
    for n in warps:
        for w in wins:
            r = rows.get((job, n, w)); bw = base.get((job, n, w))
            if r and bw:
                print(f"| {job} | {n} | {w} | {bw['ooo']} → {r['ooo']} | {bw['load_lat']:.1f} → {r['load_lat']:.1f} |")
