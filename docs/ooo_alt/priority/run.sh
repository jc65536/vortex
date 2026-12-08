#!/bin/bash
# Usage (inside vortex-dev): run.sh <tag> "<W list>" "<warps list>" ["<jobs>"] [FALLBACK]
# Serial rtlsim runner. A job is an app name (vecadd, sgemm, ...) or an ooo_bench
# mode (m0, m2). FALLBACK (default 1) sets VX_CFG_ISSUE_OOO_FALLBACK; EXTRA_CONFIGS
# (env) is appended to CONFIGS.
# Logs: logs/<tag>/w<W>/<job>_warps<N>.log
WT=/vortex/.ignore/alt-priority_wt
BUILD=$WT/build_rtl
OUT=$WT/docs/ooo_alt/priority/logs/$1; WS=$2; WARPS=$3
JOBS=${4:-"m0 m2 vecadd sgemm sgemv dotproduct conv3 stencil3d relu madmax"}
FB=${5:-1}
TMO=${TMO:-3600}
export THREADS=${THREADS:-4}
cd "$BUILD" || exit 1
for w in $WS; do
  for nw in $WARPS; do
    mkdir -p "$OUT/w$w"
    for job in $JOBS; do
      log="$OUT/w$w/${job}_warps${nw}.log"
      if [ -f "$log" ] && grep -q '^### EXIT: 0' "$log"; then echo "skip $log"; continue; fi
      while [ "$(free -g | awk '/Mem:/{print $7}')" -lt 3 ]; do sleep 30; done
      args=(--driver=rtlsim --warps=$nw --perf=1 --nohup)
      case $job in
        m[0-9]*) args+=(--app=ooo_bench "--args=-${job} -s32 -c1") ;;
        sgemm) args+=(--app=sgemm "--args=-n32") ;;
        *) args+=(--app=$job) ;;
      esac
      export CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=$w -DVX_CFG_ISSUE_OOO_FALLBACK=$FB${EXTRA_CONFIGS:+ $EXTRA_CONFIGS}"
      { echo "### CMD: CONFIGS=\"$CONFIGS\" ./ci/blackbox.sh ${args[*]}"; echo "### START: $(date -Is)"; } > "$log"
      start=$(date +%s)
      timeout --kill-after=30 $TMO ./ci/blackbox.sh "${args[@]}" >> "$log" 2>&1
      rc=$?
      end=$(date +%s)
      { echo "### EXIT: $rc"; echo "### ELAPSED_S: $((end-start))"; } >> "$log"
      echo "$(date +%T) W=$w warps=$nw $job rc=$rc t=$((end-start))s $(grep -o 'cycles=[0-9]*' "$log" | tail -1)"
    done
  done
done
echo "### SWEEP DONE"
