#!/bin/bash
# Serial synthesis of the front-end boundary (inside vortex-dev). One design at a time,
# waits for >= 8 GB available before each.
C=/vortex/.ignore/alt-fetch_wt/docs/ooo_alt/fetch/cost
for n in ${WARPS:-1 2 4}; do for u in ${US:-0 1 2}; do
  while [ "$(free -g | awk '/Mem:/{print $7}')" -lt 8 ]; do echo "low mem, waiting"; sleep 30; done
  s=$(date +%s)
  python3 $C/frontend_cost.py design --warps $n --unlock $u > $C/../logs/cost_n${n}_u${u}.log 2>&1
  echo "n=$n u=$u rc=$? $(( $(date +%s)-s ))s"
done; done
python3 $C/frontend_cost.py collect
echo COST_DONE
