#!/bin/bash
# Usage (inside vortex-dev): run_rtl.sh "<cfgs>" "<warps>" "<workloads>"
#   cfg = <IBUF>i<W>, e.g. 2i3 -> CONFIGS="-DVX_CFG_IBUF_SIZE=2 -DVX_CFG_ISSUE_WINDOW_SIZE=3"
#   workloads: hazard m0 m2 vecadd sgemm sgemv dotproduct conv3 stencil3d relu madmax
# Serial rtlsim runs, config-outer so each (cfg, warps) shares one Verilator model.
# Logs: logs/rtl/<cfg>/<workload>_n<warps>.log  (skips logs that already exited 0)
HERE=$(cd "$(dirname "$0")" && pwd)
BUILD=${BUILD:-$HERE/../../../build_rtl}
CFGS=$1; WARPS=$2
WL=${3:-"hazard m0 m2 vecadd sgemm sgemv dotproduct conv3 stencil3d relu madmax"}
export THREADS=4 MAKEFLAGS=-j4
cd "$BUILD" || exit 1
for cfg in $CFGS; do
  ib=${cfg%%i*}; w=${cfg##*i}
  for nw in $WARPS; do
    out=$HERE/logs/rtl/$cfg; mkdir -p "$out"
    for wl in $WL; do
      log=$out/${wl}_n${nw}.log
      if [ -f "$log" ] && grep -q '^### EXIT: 0' "$log"; then echo "skip $log"; continue; fi
      while [ "$(free -g | awk '/Mem:/{print $7}')" -lt 3 ]; do sleep 30; done
      case $wl in
        hazard) args=(--app=ooo_hazard) ;;
        m0|m2)  args=(--app=ooo_bench "--args=-${wl} -s32 -c1") ;;
        sgemm)  args=(--app=sgemm "--args=-n32") ;;
        *)      args=(--app=$wl) ;;
      esac
      export CONFIGS="-DVX_CFG_IBUF_SIZE=$ib -DVX_CFG_ISSUE_WINDOW_SIZE=$w"
      { echo "### CMD: CONFIGS=\"$CONFIGS\" ./ci/blackbox.sh --driver=rtlsim ${args[*]} --warps=$nw --perf=1 --nohup"; echo "### START: $(date -Is)"; } > "$log"
      s=$(date +%s)
      timeout --kill-after=30 3600 ./ci/blackbox.sh --driver=rtlsim "${args[@]}" --warps=$nw --perf=1 --nohup >> "$log" 2>&1
      rc=$?
      { echo "### EXIT: $rc"; echo "### ELAPSED_S: $(( $(date +%s)-s ))"; } >> "$log"
      echo "$(date +%T) cfg=$cfg warps=$nw $wl rc=$rc $(grep -o 'cycles=[0-9]*' "$log" | tail -1) t=$(( $(date +%s)-s ))s"
    done
  done
done
echo "### RUN DONE"
