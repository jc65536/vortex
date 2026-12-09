#!/usr/bin/env python3
"""Parse <root>/logs/simx/*.log (from docs/ooo_bench/sweep.sh) into ooo_bench_simx.csv and
print markdown tables: cycles, total speedup, OoO-only speedup, normalized throughput.
Same regexes as docs/ooo_bench/tabulate.py, extended to W=12 and the 1i15 control."""
import csv, glob, os, re, sys

root = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
rows = {}
for path in glob.glob(os.path.join(root, 'logs', 'simx', '*.log')):
    m = re.match(r'(m\d(?:c\d)?)_n(\d+)_w(\w+)\.log', os.path.basename(path))
    if not m:
        continue
    text = open(path, errors='replace').read()
    get = lambda pat: (re.findall(pat, text) or [None])[-1]
    ooo = get(r'issue_ooo=(\d+)')
    ex = get(r'### EXIT: (\d+)')
    rows[(m.group(1), int(m.group(2)), m.group(3))] = dict(
        passed='PASSED!' in text, exit=ex, cycles=int(get(r'cycles=(\d+)') or 0),
        instrs=int(get(r'PERF: instrs=(\d+)') or 0), ooo=int(ooo) if ooo else 0,
        load_lat=float(get(r'load_lat=([\d.]+)') or 0), scrb=int(get(r'scrb=(\d+)%') or 0))

MODES = ['m0', 'm1', 'm2', 'm3c1', 'm3c2']
NAMES = {'m0': 'stream', 'm1': 'chase (control)', 'm2': 'sync', 'm3c1': 'hetero -c1', 'm3c2': 'hetero -c2'}
WINS = ['1', '2', '4', '8', '12', '1i5', '1i7', '1i11', '1i15']
OOO = ['2', '4', '8', '12']
CTRL = {'2': '1i5', '4': '1i7', '8': '1i11', '12': '1i15'}
wkey = lambda w: WINS.index(w) if w in WINS else 99

with open(os.path.join(root, 'ooo_bench_simx.csv'), 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(['mode', 'warps', 'window', 'passed', 'instrs', 'cycles', 'issue_ooo', 'load_lat', 'scrb_pct'])
    for k in sorted(rows, key=lambda k: (MODES.index(k[0]), k[1], wkey(k[2]))):
        r = rows[k]
        w.writerow([*k, r['passed'], r['instrs'], r['cycles'], r['ooo'], r['load_lat'], r['scrb']])

def cyc(m, n, w):
    r = rows.get((m, n, w))
    return r['cycles'] if r and r['passed'] and r['cycles'] else None

def fmt(x):
    return f'{x:.3f}' if x is not None else '–'

def div(a, b):
    return a / b if a and b else None

out = []
for mode in MODES:
    ns = [n for n in (1, 2, 4, 8) if any((mode, n, w) in rows for w in WINS)]
    if not ns:
        continue
    out.append(f'\n### {mode} ({NAMES[mode]})\n')
    out.append('Cycles:\n')
    out.append('| warps | ' + ' | '.join(f'W={w}' if 'i' not in w else w for w in WINS) + ' |')
    out.append('|---|' + '---|' * len(WINS))
    for n in ns:
        out.append(f'| {n} | ' + ' | '.join(str(cyc(mode, n, w) or 'FAIL' if (mode, n, w) in rows else '–') for w in WINS) + ' |')
    out.append('\nSpeedups — total = cyc(W1)/cyc(W); OoO-only = cyc(ctrl)/cyc(W); thr = warps·cyc(1w or 2w,W1)/cyc:\n')
    base_n = ns[0]
    out.append('| warps | ' + ' | '.join(f'W={w} total' for w in OOO) + ' | ' + ' | '.join(f'W={w} OoO-only' for w in OOO)
               + ' | ' + ' | '.join(f'thr W={w}' for w in ['1'] + OOO) + ' | ' + ' | '.join(f'W={w} issue_ooo' for w in OOO) + ' |')
    out.append('|---|' + '---|' * (4 * len(OOO) + 1))
    b0 = cyc(mode, base_n, '1')
    for n in ns:
        c1 = cyc(mode, n, '1')
        tot = [fmt(div(c1, cyc(mode, n, w))) for w in OOO]
        oo = [fmt(div(cyc(mode, n, CTRL[w]), cyc(mode, n, w))) for w in OOO]
        thr = [fmt(div(n / base_n * b0, cyc(mode, n, w)) if b0 else None) for w in ['1'] + OOO]
        io = [str(rows[(mode, n, w)]['ooo']) if cyc(mode, n, w) else '–' for w in OOO]
        out.append(f'| {n} | ' + ' | '.join(tot + oo + thr + io) + ' |')
print('\n'.join(out))
bad = [k for k, r in rows.items() if not r['passed']]
print('\nruns:', len(rows), 'passed:', len(rows) - len(bad), 'failed:', sorted(bad))
