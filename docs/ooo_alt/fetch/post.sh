#!/bin/bash
# Knob-off controls for the control-flow verification apps, and unlock=1 apps at W=1.
D=/vortex/.ignore/alt-fetch_wt; R=$D/docs/ooo_alt/fetch; L=$R/logs
while pgrep -f "fetch/sweep.sh" >/dev/null; do sleep 15; done
$R/run_apps.sh $D/build_rtl $L/verify "0" "1 2" "4" "ooo_hazard diverge diverge_loop wsync async_barrier"
$R/run_apps.sh $D/build_rtl $L/verify "0" "1 2" "1" "ooo_hazard"
$R/run_apps.sh $D/build_rtl $L/verify "0" "2" "1" "diverge diverge_loop"
$R/run_apps.sh $D/build_rtl $L/apps "1" "1" "1 2 4"
echo POST_DONE
