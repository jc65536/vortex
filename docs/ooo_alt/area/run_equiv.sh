#!/bin/bash
# Usage (inside vortex-dev): run_equiv.sh <build_dir> <log_dir> <list>
# <list> items: bench:<mode>:<warps>:<W> | app:<name>:<warps>:<W> | hazard:<warps>:<W>
# Serial; one blackbox run at a time. Logs <log_dir>/<item with : -> _>.log
BUILD=$1; OUT=$2; shift 2
export THREADS=4 MAKEFLAGS=-j4
mkdir -p "$OUT"; cd "$BUILD" || exit 1
for it in "$@"; do
  IFS=: read -r kind a b c d <<< "$it"
  log="$OUT/${it//:/_}.log"
  if [ -f "$log" ] && grep -q '^### EXIT: 0' "$log"; then echo "skip $it"; continue; fi
  while [ "$(free -g | awk '/Mem:/{print $7}')" -lt 4 ]; do sleep 30; done
  case $kind in
    bench)  args=(--driver=rtlsim --app=ooo_bench "--args=-m${a#m} -s32 -c1" --warps=$b --perf=1 --nohup); W=$c ;;
    app)    args=(--driver=rtlsim --app=$a --warps=$b --perf=1 --nohup); [ "$a" = sgemm ] && args+=("--args=-n32"); W=$c ;;
    hazard) args=(--driver=rtlsim --app=ooo_hazard --warps=$a --perf=1 --nohup); W=$b ;;
  esac
  export CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=$W"
  echo "### CMD: CONFIGS=\"$CONFIGS\" ./ci/blackbox.sh ${args[*]}" > "$log"
  s=$(date +%s)
  timeout --kill-after=30 3600 ./ci/blackbox.sh "${args[@]}" >> "$log" 2>&1
  rc=$?
  echo "### EXIT: $rc" >> "$log"
  echo "$(date +%T) $it rc=$rc t=$(( $(date +%s)-s ))s $(grep -o 'cycles=[0-9]*' "$log" | tail -1) $(grep -o 'issue_ooo=[0-9]*' "$log" | tail -1)"
done
echo "### DONE"
