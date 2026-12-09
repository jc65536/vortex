#!/bin/bash
# Full short sweep (inside vortex-dev). Waits for the verification batch first.
D=/vortex/.ignore/alt-fetch_wt; R=$D/docs/ooo_alt/fetch; L=$R/logs
while pgrep -f "fetch/verify.sh" >/dev/null; do sleep 15; done
$R/run_bench.sh $D/build_rtl $L/bench "m0 m2 m1" "1 2 4" "1 2 4" "2"
$R/run_bench.sh $D/build_rtl $L/bench "m0 m2 m1" "1 2 4" "1 2" "1"
$R/run_apps.sh  $D/build_rtl $L/apps "2" "1 2" "1 2 4"
echo SWEEP_ALL_DONE
