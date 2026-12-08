#!/usr/bin/env python3
"""Parse logs/rtl/<IBUF>i<W>/<workload>_n<warps>.log into perf_rtlsim.csv and attach the
same-commit baseline cycles from the ooo-sweep worktree (bench: rtl_bench CSV, apps: rtl_apps CSV)."""
import csv, glob, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
SWEEP = os.environ.get('SWEEP', '/home/jason/projects/vortex/.ignore/ooo_sweep_wt/docs/ooo_sweep')
if not os.path.isdir(SWEEP):
    SWEEP = '/vortex/.ignore/ooo_sweep_wt/docs/ooo_sweep'

def last(pat, text, cast=int):
    m = re.findall(pat, text)
    return cast(m[-1]) if m else None

rows = []
for path in sorted(glob.glob(os.path.join(HERE, 'logs/rtl/*/*.log'))):
    cfg = os.path.basename(os.path.dirname(path))
    m = re.match(r'(\w+)_n(\d+)\.log', os.path.basename(path))
    ib, w = map(int, cfg.split('i'))
    t = open(path, errors='replace').read()
    ex = last(r'### EXIT: (-?\d+)', t)
    rows.append(dict(ibuf=ib, window=w, capacity=ib + w, warps=int(m.group(2)), workload=m.group(1),
                     passed=('PASSED' in t and ex == 0), exit=ex,
                     instrs=last(r'PERF: instrs=(\d+)', t), cycles=last(r'PERF: instrs=\d+, cycles=(\d+)', t),
                     issue_ooo=last(r'issue_ooo=(\d+)', t) or 0,
                     load_lat=last(r'load_lat=([\d.]+)', t, float)))

# baseline (same base commit): window W at IBUF 4
base = {}
for r in csv.DictReader(open(os.path.join(SWEEP, 'rtl_bench/ooo_bench_rtlsim.csv'))):
    if r['window'] in ('1', '2', '4') and r['mode'] in ('m0', 'm2'):
        base[(r['mode'], int(r['warps']), int(r['window']))] = (int(r['cycles']), int(r['instrs']))
for r in csv.DictReader(open(os.path.join(SWEEP, 'rtl_apps/apps_rtlsim.csv'))):
    if r['W'] in ('1', '2', '4') and r['status'] == 'PASS':
        base[(r['app'], int(r['warps']), int(r['W']))] = (int(r['cycles']), int(r['instrs']))

# baseline rows (IBUF 4) not rerun here are imported so tables are complete
have = {(r['ibuf'], r['window'], r['warps'], r['workload']) for r in rows}
for (wl, n, w), (cyc, ins) in base.items():
    if n in (1, 2, 4) and (4, w, n, wl) not in have:
        rows.append(dict(ibuf=4, window=w, capacity=4 + w, warps=n, workload=wl, passed=True, exit='baseline_csv',
                         instrs=ins, cycles=cyc, issue_ooo='', load_lat=''))

for r in rows:
    b = base.get((r['workload'], r['warps'], 1))
    r['base41_cycles'] = b[0] if b else ''
    r['speedup_vs_41'] = round(b[0] / r['cycles'], 4) if b and r['cycles'] and r['passed'] else ''
    ref = base.get((r['workload'], r['warps'], r['window'])) if r['ibuf'] == 4 else None
    r['matches_baseline_csv'] = ('' if ref is None or r['exit'] == 'baseline_csv'
                                 else (ref[0] == r['cycles'] and ref[1] == r['instrs']))

order = ['hazard', 'm0', 'm2', 'vecadd', 'sgemm', 'sgemv', 'dotproduct', 'conv3', 'stencil3d', 'relu', 'madmax']
rows.sort(key=lambda r: (r['warps'], r['ibuf'] != 4 or r['window'] != 1, -r['ibuf'], r['window'],
                         order.index(r['workload']) if r['workload'] in order else 99))
cols = ['warps', 'ibuf', 'window', 'capacity', 'workload', 'passed', 'exit', 'instrs', 'cycles', 'issue_ooo',
        'load_lat', 'base41_cycles', 'speedup_vs_41', 'matches_baseline_csv']
with open(os.path.join(HERE, 'perf_rtlsim.csv'), 'w', newline='') as f:
    wr = csv.DictWriter(f, fieldnames=cols); wr.writeheader(); wr.writerows(rows)
n = [r for r in rows if r['exit'] != 'baseline_csv']
print(f"{len(n)} runs parsed, {sum(r['passed'] for r in n)} passed; "
      f"{sum(1 for r in n if r['matches_baseline_csv'] is True)} match baseline, "
      f"{sum(1 for r in n if r['matches_baseline_csv'] is False)} mismatch")
for r in n:
    if not r['passed'] or r['matches_baseline_csv'] is False:
        print('CHECK', r)
