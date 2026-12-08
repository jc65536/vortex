#!/usr/bin/env python3
"""Per-fetch loop timing from an rtlsim --debug trace (1 warp).

For each fetch, measures (in cycles; trace timestamps are half-cycles):
  loop   = scheduler dispatch(i) -> scheduler dispatch(i+1)
  icache = fetch req(i) -> fetch rsp(i)
  unlock = fetch rsp(i) -> dispatch(i+1)
Only consecutive, sequential (PC+4) fetches are counted, so branch resolution
waits are excluded. Usage: fetch_loop.py <trace.log> [label]
"""
import re, sys, collections
pat = re.compile(r'^\s*(\d+): \S+-(scheduler dispatch|fetch req|fetch rsp): wid=(\d+).*?PC=0x([0-9a-f]+).*\(#(\d+)\)')
by = collections.defaultdict(dict)   # uuid -> {d,q,r,pc}
for line in open(sys.argv[1], errors='replace'):
    m = pat.match(line)
    if not m: continue
    t, k, pc, u = int(m.group(1)), m.group(2), int(m.group(4), 16), int(m.group(5))
    e = by[u]; e['pc'] = pc
    e[{'scheduler dispatch': 'd', 'fetch req': 'q', 'fetch rsp': 'r'}[k]] = t
fetches = [by[u] for u in sorted(by) if all(x in by[u] for x in 'dqr')]
loops, ic, ul = [], [], []
for a, b in zip(fetches, fetches[1:]):
    if b['pc'] != a['pc'] + 4: continue
    loops.append((b['d'] - a['d']) // 2); ic.append((a['r'] - a['q']) // 2); ul.append((b['d'] - a['r']) // 2)
def hist(x): return dict(sorted(collections.Counter(x).items()))
lab = sys.argv[2] if len(sys.argv) > 2 else sys.argv[1]
mode = lambda x: collections.Counter(x).most_common(1)[0][0]
print(f"{lab}: n={len(loops)} loop mode={mode(loops)} mean={sum(loops)/len(loops):.2f} | "
      f"req->rsp mode={mode(ic)} | rsp->next dispatch mode={mode(ul)} mean={sum(ul)/len(ul):.2f}")
print("  loop histogram (<=12):", {k: v for k, v in hist(loops).items() if k <= 12}, " >12:", sum(v for k, v in hist(loops).items() if k > 12))
