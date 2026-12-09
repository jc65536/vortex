#!/bin/bash
# Usage (inside vortex-dev): run_apps.sh <build_dir> <out_dir> "<ibuf list>" "<unlock list>" "<W list>" "<warps list>" ["<apps>"]
# Serial rtlsim sweep (from docs/ooo_alt/fetch/run_apps.sh, plus the VX_CFG_IBUF_SIZE knob).
# Log: <out>/i<IB>/u<U>/w<W>/rtlsim/<app>_warps<N>.log
BUILD=$1; OUT=$2; IBS=$3; US=$4; WS=$5; WARPS=$6
APPS=${7:-"vecadd sgemm sgemv dotproduct conv3 stencil3d relu madmax"}
DRV=rtlsim; TMO=${TMO:-3600}
export THREADS=${THREADS:-4} MAKEFLAGS=${MAKEFLAGS:--j4}
cd "$BUILD" || exit 1
for ib in $IBS; do for u in $US; do for w in $WS; do for nw in $WARPS; do
  mkdir -p "$OUT/i$ib/u$u/w$w/$DRV"
  for app in $APPS; do
    log="$OUT/i$ib/u$u/w$w/$DRV/${app}_warps${nw}.log"
    if [ -f "$log" ] && grep -q '^### EXIT: 0' "$log"; then echo "skip $log"; continue; fi
    args=(--driver=$DRV --app=$app --warps=$nw --perf=1 --nohup)
    [ "$app" = sgemm ] && args+=("--args=-n32")
    export CONFIGS="-DVX_CFG_IBUF_SIZE=$ib -DVX_CFG_ISSUE_WINDOW_SIZE=$w -DVX_CFG_FETCH_EARLY_UNLOCK=$u"
    { echo "### CMD: CONFIGS=\"$CONFIGS\" ./ci/blackbox.sh ${args[*]}"; echo "### START: $(date -Is)"; } > "$log"
    start=$(date +%s)
    timeout --kill-after=30 $TMO ./ci/blackbox.sh "${args[@]}" >> "$log" 2>&1
    rc=$?; end=$(date +%s)
    { echo "### EXIT: $rc"; echo "### ELAPSED_S: $((end-start))"; } >> "$log"
    echo "$(date +%T) IB=$ib U=$u W=$w warps=$nw $app rc=$rc t=$((end-start))s $(grep -o 'cycles=[0-9]*' "$log" | tail -1)"
  done
done; done; done; done
echo "### SWEEP DONE"
