#!/bin/bash
# Step 2 sweep (inside vortex-dev): R2 = (IBUF 2, W 2, unlock 2), R1 = (IBUF 2, W 2, unlock 1), warps 1/2/4.
D=/vortex/.ignore/ooo_merge_wt; R=$D/docs/ooo_merged; L=$R/logs; B=$D/build_rtl
for u in 2 1; do
  $R/run_bench.sh $B $L/bench "m0 m2" "1 2 4" "2" "$u" "2"
  $R/run_apps.sh  $B $L/apps "2" "$u" "2" "1 2 4"
done
echo SWEEP_ALL_DONE
