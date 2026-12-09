#!/bin/bash
# Run inside vortex-dev. Sequential (one synthesis at a time); waits for >= 8 GB free before each design.
# Order: sanity checks (4,4,2) (4,4,1), then the recommended design (IBUF 2, W 2) at 1/2/4 warps.
set -u
cd "$(dirname "$0")"
LOG=/vortex/.ignore/ooo_merge_wt/build_cost/merged/logs; mkdir -p $LOG
for d in "4 4 2" "4 4 1" "1 2 2" "2 2 2" "4 2 2"; do
  set -- $d
  while [ "$(free -g | awk '/^Mem:/{print $7}')" -lt 8 ]; do echo "waiting for memory"; sleep 30; done
  echo "$(date +%T) start n$1_i$2_w$3"
  python3 cost_flow.py design --warps $1 --ibuf $2 --window $3 > $LOG/n$1_i$2_w$3.log 2>&1
  rc=$?; echo "$(date +%T) done n$1_i$2_w$3 rc=$rc"
done
python3 cost_flow.py collect
echo ALLDONE
