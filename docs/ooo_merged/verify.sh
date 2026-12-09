#!/bin/bash
# Step 1: merge verification (inside vortex-dev). Default-config vecadd 4w was run by hand (logs/verify_default_vecadd_n4.log).
D=/vortex/.ignore/ooo_merge_wt; R=$D/docs/ooo_merged; L=$R/logs; B=$D/build_rtl
$R/run_bench.sh $B $L/verify_bench "m0" "1" "1" "0" "4"
$R/run_apps.sh  $B $L/verify "4" "2" "2" "1" "vecadd ooo_hazard"
$R/run_apps.sh  $B $L/verify "4" "2" "2" "2" "sgemm conv3"
$R/run_apps.sh  $B $L/verify "4" "2" "2" "4" "sgemv ooo_hazard"
$R/run_bench.sh $B $L/verify_bench "m0 m2" "1 4" "2" "2" "4"
$R/run_apps.sh  $B $L/verify "2" "2" "2" "1 4" "ooo_hazard"
echo VERIFY_DONE
