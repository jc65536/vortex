#!/usr/bin/env python3
"""Parse rtl_bench logs (logs/opt/rtlsim/<spec>_n<warps>_w<win>.log) into
ooo_bench_rtlsim.csv and print markdown tables for summary.md."""
import csv, glob, os, re, sys

here = os.path.dirname(os.path.abspath(__file__))
logdir = os.path.join(here, 'logs', 'opt', 'rtlsim')
rows = {}
for path in glob.glob(os.path.join(logdir, '*.log')):
    m = re.match(r'(m\d(?:c\d)?)_n(\d+)_w(\w+)\.log', os.path.basename(path))
    if not m:
        continue
    text = open(path, errors='replace').read()
    get = lambda pat: (re.findall(pat, text) or [None])[-1]
    ooo = get(r'issue_ooo=(\d+)')
    ex = get(r'### EXIT: (\d+)')
    rows[(m.group(1), int(m.group(2)), m.group(3))] = dict(
        passed='PASSED!' in text and ex == '0', exit=ex,
        cycles=int(get(r'cycles=(\d+)') or 0),
        instrs=int(get(r'PERF: instrs=(\d+)') or 0), ooo=int(ooo) if ooo else 0,
        load_lat=float(get(r'load_lat=([\d.]+)') or 0), scrb=int(get(r'scrb=(\d+)%') or 0))

MODES = ['m0', 'm1', 'm2', 'm3c1', 'm3c2']
WINS = ['1', '2', '4', '8', '12', '1i8', '1i16']
wkey = lambda w: WINS.index(w) if w in WINS else 99
with open(os.path.join(here, 'ooo_bench_rtlsim.csv'), 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(['mode', 'warps', 'window', 'passed', 'instrs', 'cycles', 'issue_ooo', 'load_lat', 'scrb_pct'])
    for k in sorted(rows, key=lambda k: (MODES.index(k[0]), k[1], wkey(k[2]))):
        r = rows[k]
        w.writerow([*k, r['passed'], r['instrs'], r['cycles'], r['ooo'], r['load_lat'], r['scrb']])

def cyc(*k):
    r = rows.get(k)
    return r['cycles'] if r and r['passed'] and r['cycles'] else None

def ratio(a, b):
    return f'{a / b:.3f}' if a and b else '–'

names = {'m0': 'stream', 'm1': 'chase (control)', 'm2': 'sync', 'm3c1': 'hetero -c1', 'm3c2': 'hetero -c2'}
ctrl = {'2': '1i8', '4': '1i8', '8': '1i16', '12': '1i16'}
OW = ['2', '4', '8', '12']
for mode in MODES:
    if not any(k[0] == mode for k in rows):
        continue
    print(f'\n### {mode} — {names[mode]}\n')
    print('**Cycles** (and issue_ooo for W>1)\n')
    print('| warps | ' + ' | '.join(f'W={x}' if 'i' not in x else f'ctrl {x}' for x in WINS) + ' |')
    print('|' + '---|' * (1 + len(WINS)))
    ref = cyc(mode, 1, '1')
    for n in (1, 2, 4, 8):
        if not any(k[:2] == (mode, n) for k in rows):
            continue
        cells = []
        for x in WINS:
            r = rows.get((mode, n, x))
            if r is None:
                cells.append('not run')
            elif not r['passed']:
                cells.append(f'FAIL(exit {r["exit"]})')
            else:
                cells.append(f'{r["cycles"]}' + (f' ({r["ooo"]})' if x not in ('1',) and 'i' not in x else ''))
        print(f'| {n} | ' + ' | '.join(cells) + ' |')
    print('\n**Total speedup** cycles(W=1)/cycles(W) | **OoO-only** cycles(ctrl)/cycles(W) | **Throughput** warps·cycles(1w,W=1)/cycles\n')
    print('| warps | ' + ' | '.join(f'W={x} total' for x in OW) + ' | '
          + ' | '.join(f'W={x} OoO-only (vs {ctrl[x]})' for x in OW) + ' | '
          + ' | '.join(f'thru W={x}' for x in ['1'] + OW) + ' |')
    print('|' + '---|' * (1 + 2 * len(OW) + len(OW) + 1))
    for n in (1, 2, 4, 8):
        if not any(k[:2] == (mode, n) for k in rows):
            continue
        b = cyc(mode, n, '1')
        tot = [ratio(b, cyc(mode, n, x)) for x in OW]
        oo = [ratio(cyc(mode, n, ctrl[x]), cyc(mode, n, x)) for x in OW]
        th = [ratio(n * ref, cyc(mode, n, x)) if ref else '–' for x in ['1'] + OW]
        print(f'| {n} | ' + ' | '.join(tot + oo + th) + ' |')

npass = sum(r['passed'] for r in rows.values())
print(f'\nruns: {len(rows)}, passed: {npass}, failed: {len(rows) - npass}')
for k, r in sorted(rows.items()):
    if not r['passed']:
        print('FAILED:', k, 'exit', r['exit'])
