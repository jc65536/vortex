#!/usr/bin/env python3
"""Parse Vortex blackbox.sh --perf logs into a CSV.

Layout: <root>/<variant>/<driver>/<app>_<cfg>.log
  e.g. ooo_results/baseline/simx/vecadd_default.log, ooo_results/w4/rtlsim/sgemm_warps1.log

Usage:
  parse_perf.py <root> [-o out.csv] [--variant NAME ...]

Every "PERF: <section>: k=v, ..." line is flattened to <section>_<k> columns
(numbers only; '%' stripped, "(N%)" after a value becomes <k>_pct). If a key
repeats (multi-launch apps), the last value wins and perf_lines counts lines.
"""
import argparse
import csv
import os
import re
import sys

PERF_RE = re.compile(r'^PERF:\s*(.*)$')
NUM = r'[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?'
# key=value [ (paren) ]
KV_RE = re.compile(r'([A-Za-z_][\w.]*)\s*=\s*(' + NUM + r')\s*%?(?:\s*\(([^)]*)\))?')
PAREN_PCT_RE = re.compile(r'^\s*(' + NUM + r')\s*%\s*$')
EXIT_RE = re.compile(r'^### EXIT:\s*(-?\d+)')
ELAPSED_RE = re.compile(r'^### ELAPSED_S:\s*(\d+)')
RTL_OOO_RE = re.compile(r'scoreboard perf: issue_ooo=(\d+)')
CORE_PREFIX_RE = re.compile(r'^(core\d+|socket\d+|cluster\d+)\s*:\s*(.*)$')

FIXED = ['variant', 'driver', 'app', 'cfg', 'status', 'exit_code', 'elapsed_s',
         'instrs', 'cycles', 'ipc', 'scb_stalls', 'ibuf_stalls', 'issue_ooo',
         'perf_lines', 'log']

ALIASES = {
    'instrs': ['instrs'],
    'cycles': ['cycles'],
    'ipc': ['IPC', 'ipc'],
    'scb_stalls': ['stalls_scrb', 'stalls_scb', 'stalls_scoreboard'],
    'ibuf_stalls': ['stalls_ibuf'],
}


def sanitize(s):
    return re.sub(r'[^0-9A-Za-z]+', '_', s).strip('_').lower()


def parse_perf_body(body, out):
    m = CORE_PREFIX_RE.match(body)
    core = ''
    if m:
        core, body = m.group(1) + '_', m.group(2)
    section = ''
    # "section: k=v, ..." vs bare "k=v, ..."
    head, sep, rest = body.partition(':')
    if sep and '=' not in head:
        section = sanitize(head) + '_'
        body = rest
    for km in KV_RE.finditer(body):
        key, val, paren = km.group(1), km.group(2), km.group(3)
        base = core + section + key
        out[base] = val
        if paren:
            pm = PAREN_PCT_RE.match(paren)
            if pm:
                out[base + '_pct'] = pm.group(1)
            else:
                for pk in KV_RE.finditer(paren):
                    out[base + '_' + pk.group(1)] = pk.group(2)


def parse_log(path):
    rec = {}
    perf = {}
    nperf = 0
    passed = failed = False
    exit_code = elapsed = ''
    rtl_ooo = None
    with open(path, errors='replace') as f:
        for line in f:
            line = line.rstrip('\n')
            m = RTL_OOO_RE.search(line)
            if m:
                rtl_ooo = m.group(1)
                continue
            m = PERF_RE.match(line)
            if m:
                nperf += 1
                parse_perf_body(m.group(1), perf)
                continue
            if 'PASSED' in line:
                passed = True
            if re.search(r'\bFAILED\b|Error|error:|Segmentation fault|Aborted|core dumped', line):
                failed = True
            m = EXIT_RE.match(line)
            if m:
                exit_code = m.group(1)
            m = ELAPSED_RE.match(line)
            if m:
                elapsed = m.group(1)
    if exit_code in ('124', '137'):
        status = 'TIMEOUT'
    elif passed and exit_code in ('', '0'):
        status = 'PASS'
    elif exit_code == '' and not passed and not failed:
        status = 'INCOMPLETE'
    else:
        status = 'FAIL'
    rec['status'] = status
    rec['exit_code'] = exit_code
    rec['elapsed_s'] = elapsed
    rec['perf_lines'] = nperf
    for col, keys in ALIASES.items():
        for k in keys:
            hit = next((perf[p] for p in perf if p == k or p.endswith('_' + k)), None)
            if hit is not None:
                rec[col] = hit
                break
    ooo = [k for k in perf if 'ooo' in k.lower()]
    if ooo:
        rec['issue_ooo'] = perf[next((k for k in ooo if 'issue' in k.lower()), ooo[0])]
    if rtl_ooo is not None and 'issue_ooo' not in rec:
        rec['issue_ooo'] = rtl_ooo
    return rec, perf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root')
    ap.add_argument('-o', '--output', help='CSV path (default: stdout)')
    ap.add_argument('--variant', action='append', help='only these variant dirs')
    a = ap.parse_args()

    rows, extra = [], []
    variants = a.variant or sorted(d for d in os.listdir(a.root)
                                   if os.path.isdir(os.path.join(a.root, d)))
    for var in variants:
        vdir = os.path.join(a.root, var)
        if not os.path.isdir(vdir):
            continue
        for drv in sorted(os.listdir(vdir)):
            ddir = os.path.join(vdir, drv)
            if not os.path.isdir(ddir):
                continue
            for fn in sorted(os.listdir(ddir)):
                if not fn.endswith('.log'):
                    continue
                stem = fn[:-4]
                app, _, cfg = stem.rpartition('_')
                if not app:
                    app, cfg = stem, ''
                rec, perf = parse_log(os.path.join(ddir, fn))
                rec.update(variant=var, driver=drv, app=app, cfg=cfg,
                           log=os.path.relpath(os.path.join(ddir, fn), a.root))
                for k, v in perf.items():
                    col = 'perf_' + k
                    rec[col] = v
                    if col not in extra:
                        extra.append(col)
                rows.append(rec)

    out = open(a.output, 'w', newline='') if a.output else sys.stdout
    w = csv.DictWriter(out, fieldnames=FIXED + extra, extrasaction='ignore')
    w.writeheader()
    for r in rows:
        w.writerow(r)
    if a.output:
        out.close()
        print(f'wrote {len(rows)} rows to {a.output}', file=sys.stderr)


if __name__ == '__main__':
    main()
