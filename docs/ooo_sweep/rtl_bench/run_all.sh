#!/bin/bash
# Config-outer driver: one Verilator model per (warps, window), all modes run on it.
export THREADS=4 MAKEFLAGS=-j4
WT=/vortex/.ignore/ooo_sweep_wt
L=$WT/docs/ooo_sweep/rtl_bench/logs
MODES=${MODES:-"m0 m2 m1 m3c2 m3c1"}
for nw in ${WARPS:-1 2 4 8}; do
  for w in ${WINS:-1 2 4 8 12 1i8 1i16}; do
    while [ "$(free -g | awk '/Mem:/{print $7}')" -lt 3 ]; do echo "low mem, waiting"; sleep 30; done
    s=$(date +%s)
    $WT/docs/ooo_bench/sweep.sh $WT/build_rtl_bench $L/opt rtlsim "$MODES" "$nw" "$w"
    echo "CFG n=$nw w=$w elapsed=$(( $(date +%s)-s ))s at $(date +%T)"
  done
done
echo ALLDONE
