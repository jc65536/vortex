#!/bin/bash
# Usage (inside vortex-dev): run_cost.sh "<warps>:<ibuf>:<window> ..."
# Serial; before each design waits until no other yosys/sta job runs on the machine and >= 8 GB is free.
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"
for spec in $1; do
  IFS=: read n i w <<< "$spec"
  if [ -f "cost_results/n${n}_i${i}_w${w}/metrics.json" ] && grep -q '"all_pass": true' "cost_results/n${n}_i${i}_w${w}/metrics.json"; then echo "skip $spec"; continue; fi
  while pgrep -x yosys >/dev/null || pgrep -x sta >/dev/null || pgrep -f "yosys-abc" >/dev/null || [ "$(free -g | awk '/Mem:/{print $7}')" -lt 8 ]; do sleep 30; done
  s=$(date +%s)
  python3 cost_flow.py design --warps $n --ibuf $i --window $w > logs/cost/n${n}_i${i}_w${w}.log 2>&1
  echo "$(date +%T) $spec rc=$? t=$(( $(date +%s)-s ))s"
done
python3 cost_flow.py collect
echo "### COST DONE"
