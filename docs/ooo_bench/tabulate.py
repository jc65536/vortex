#!/usr/bin/env python3
"""Build ooo_bench result tables from <root>/{opt,base}/<driver>/<spec>_n<warps>_w<window>.log."""
import csv, glob, os, re, sys

root = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
rows = {}
for path in glob.glob(os.path.join(root, '*', '*', '*.log')):
    driver = os.path.basename(os.path.dirname(path))
    m = re.match(r'(m\d(?:c\d)?)_n(\d+)_w(\w+)\.log', os.path.basename(path))
    if not m:
        continue
    text = open(path, errors='replace').read()
    get = lambda pat: (re.findall(pat, text) or [None])[-1]
    ooo = get(r'issue_ooo=(\d+)')
    rows[(driver, m.group(1), int(m.group(2)), m.group(3))] = dict(
        passed='PASSED!' in text, cycles=int(get(r'cycles=(\d+)') or 0),
        instrs=int(get(r'PERF: instrs=(\d+)') or 0), ooo=int(ooo) if ooo else 0,
        load_lat=float(get(r'load_lat=([\d.]+)') or 0), scrb=int(get(r'scrb=(\d+)%') or 0))

with open(os.path.join(root, 'ooo_bench.csv'), 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(['driver', 'mode', 'warps', 'window', 'passed', 'instrs', 'cycles', 'issue_ooo', 'load_lat', 'scrb_pct'])
    for k in sorted(rows):
        r = rows[k]
        w.writerow([*k, r['passed'], r['instrs'], r['cycles'], r['ooo'], r['load_lat'], r['scrb']])

def cyc(*k):
    r = rows.get(k)
    return r['cycles'] if r and r['passed'] else None

def ratio(a, b):
    return f'{a / b:.3f}' if a and b else '–'

names = {'m0': 'stream', 'm1': 'chase (control)', 'm2': 'sync', 'm3c1': 'hetero, -c1', 'm3c2': 'hetero, -c2'}
ctrl = {'simx': {'2': '1i5', '4': '1i7', '8': '1i11'}, 'rtlsim': {'4': '1i8'}}
for drv in ('simx', 'rtlsim'):
    wins = ['2', '4', '8'] if drv == 'simx' else ['4']
    print(f'\n### {drv}\n')
    hdr = '| mode | warps | W=1 cycles | ' + ' | '.join(f'W={x} total | W={x} OoO-only | W={x} issue_ooo' for x in wins) + ' |'
    print(hdr); print('|' + '---|' * (3 + 3 * len(wins)))
    for mode in names:
        for n in (1, 2, 4, 8):
            base = cyc(drv, mode, n, '1')
            if not base:
                continue
            cells = []
            for x in wins:
                c = cyc(drv, mode, n, x)
                cells += [ratio(base, c), ratio(cyc(drv, mode, n, ctrl[drv][x]), c),
                          str(rows[(drv, mode, n, x)]['ooo']) if c else '–']
            print(f'| {names[mode]} | {n} | {base} | ' + ' | '.join(cells) + ' |')

print('\n### W=1 vs unmodified baseline (cycles)\n')
for k in sorted(k for k in rows if k[3] == 'base'):
    print(f'{k[0]} {k[1]} n={k[2]}: base={rows[k]["cycles"]} w1={cyc(k[0], k[1], k[2], "1")} '
          f'{"MATCH" if rows[k]["cycles"] == cyc(k[0], k[1], k[2], "1") else "DIFF"}')
print('\nall passed:', all(r['passed'] for r in rows.values()), 'runs:', len(rows))
