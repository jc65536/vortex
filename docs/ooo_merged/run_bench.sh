#!/bin/bash
# Usage (inside vortex-dev): run_bench.sh <build_dir> <out_dir> "<modes>" "<warps>" "<W list>" "<unlock list>" "<ibuf list>"
# ooo_bench on rtlsim (from docs/ooo_alt/fetch/run_bench.sh, plus the VX_CFG_IBUF_SIZE knob).
# Log: <out>/<mode>_n<warps>_i<IB>_w<W>_u<unlock>.log
BUILD=$1; OUT=$2; MODES=$3; WARPS=$4; WS=$5; US=$6; IBS=$7; STEPS=${STEPS:-32}
export THREADS=${THREADS:-4} MAKEFLAGS=${MAKEFLAGS:--j4}
mkdir -p "$OUT"; cd "$BUILD" || exit 1
for ib in $IBS; do for u in $US; do for w in $WS; do for nw in $WARPS; do for spec in $MODES; do
  m=${spec#m}; m=${m%%c*}; c=1; [[ $spec == *c* ]] && c=${spec##*c}
  log="$OUT/${spec}_n${nw}_i${ib}_w${w}_u${u}.log"
  if [ -f "$log" ] && grep -q '^### EXIT: 0' "$log"; then echo "skip $log"; continue; fi
  export CONFIGS="-DVX_CFG_IBUF_SIZE=$ib -DVX_CFG_ISSUE_WINDOW_SIZE=$w -DVX_CFG_FETCH_EARLY_UNLOCK=$u"
  echo "### CMD: CONFIGS=\"$CONFIGS\" ./ci/blackbox.sh --driver=rtlsim --app=ooo_bench --args=-m$m -s$STEPS -c$c --warps=$nw --perf=1" > "$log"
  timeout 1800 ./ci/blackbox.sh --driver=rtlsim --app=ooo_bench --args="-m$m -s$STEPS -c$c" --warps=$nw --perf=1 --nohup >> "$log" 2>&1
  echo "### EXIT: $?" >> "$log"
  echo "$(date +%T) $spec n=$nw ib=$ib w=$w u=$u $(grep -o 'cycles=[0-9]*' "$log" | tail -1) $(grep -c PASSED "$log")"
done; done; done; done; done
echo "### BENCH DONE"
