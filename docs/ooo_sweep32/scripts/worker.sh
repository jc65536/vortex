#!/bin/bash
# Runs a list of hardware configs sequentially in one build dir (started by master.sh).
# Usage: worker.sh <driver> <build_dir> <out_dir> "<warps:spec> ..."
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
DRV=$1; B=$2; OUT=$3; CFGS=$4
for cfg in $CFGS; do
  while [ "$(free -g | awk '/Mem:/{print $7}')" -lt 5 ]; do sleep 30; done
  $S/run_cfg.sh $DRV $B $OUT ${cfg%%:*} ${cfg##*:}
done
