#!/bin/bash
# Usage (inside vortex-dev): run_sweep.sh <build_dir> <out_dir> "<W list>" "<warps list>" ["<apps>"]
# Serial rtlsim sweep. Loop order: W (outer) -> warps -> app, so each (W,warps) slice
# shares one Verilator model build. Logs: <out_dir>/w<W>/rtlsim/<app>_warps<N>.log
BUILD=$1; OUT=$2; WS=$3; WARPS=$4
APPS=${5:-"vecadd sgemm sgemv dotproduct conv3 stencil3d relu madmax"}
DRV=rtlsim
TMO=${TMO:-3600}
export THREADS=${THREADS:-4}   # Verilator build parallelism
cd "$BUILD" || exit 1
for w in $WS; do
  for nw in $WARPS; do
    mkdir -p "$OUT/w$w/$DRV"
    for app in $APPS; do
      log="$OUT/w$w/$DRV/${app}_warps${nw}.log"
      if [ -f "$log" ] && grep -q '^### EXIT: 0' "$log"; then echo "skip $log"; continue; fi
      args=(--driver=$DRV --app=$app --warps=$nw --perf=1 --nohup)
      [ "$app" = sgemm ] && args+=("--args=-n32")
      export CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=$w"
      { echo "### CMD: CONFIGS=\"$CONFIGS\" ./ci/blackbox.sh ${args[*]}"; echo "### START: $(date -Is)"; } > "$log"
      start=$(date +%s)
      timeout --kill-after=30 $TMO ./ci/blackbox.sh "${args[@]}" >> "$log" 2>&1
      rc=$?
      end=$(date +%s)
      { echo "### EXIT: $rc"; echo "### ELAPSED_S: $((end-start))"; } >> "$log"
      echo "$(date +%T) W=$w warps=$nw $app rc=$rc t=$((end-start))s"
    done
  done
done
echo "### SWEEP DONE"
