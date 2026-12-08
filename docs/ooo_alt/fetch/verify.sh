#!/bin/bash
D=/vortex/.ignore/alt-fetch_wt; R=$D/docs/ooo_alt/fetch; L=$R/logs
# knob-off spot checks vs baseline
$R/run_apps.sh $D/build_rtl $L/verify "0" "1" "1" "vecadd"
$R/run_bench.sh $D/build_rtl $L/bench "m2" "2" "2" "0"
$R/run_bench.sh $D/build_rtl $L/bench "m1" "4" "1" "0"
# hazard + divergence/control tests, knob on
$R/run_apps.sh $D/build_rtl $L/verify "2 1" "1 2" "1" "ooo_hazard"
$R/run_apps.sh $D/build_rtl $L/verify "2" "1 2" "4" "ooo_hazard diverge diverge_loop wsync async_barrier"
$R/run_apps.sh $D/build_rtl $L/verify "2" "2" "1" "diverge diverge_loop"
echo VERIFY_DONE
