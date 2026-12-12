#!/bin/bash
# Run every job of one hardware config in one build dir, so the simulator is built once.
# Usage: run_cfg.sh <driver> <build_dir> <out_dir> <warps> <spec>
#   spec: N (window N) or NiM (window N, IBUF_SIZE M). Apps run only for plain N.
DRV=$1; B=$2; OUT=$3; NW=$4; SPEC=$5
TMO=$([ "$DRV" = rtlsim ] && echo 5400 || echo 2400)
MAX_TRIES=3
if [[ $SPEC == *i* ]]; then CFG="-DVX_CFG_ISSUE_WINDOW_SIZE=${SPEC%%i*} -DVX_CFG_IBUF_SIZE=${SPEC##*i}"
else CFG="-DVX_CFG_ISSUE_WINDOW_SIZE=$SPEC"; fi

run_job() { # <log> <blackbox args...>
  local log=$1; shift
  if [ -f "$log" ] && grep -q '^### EXIT: 0' "$log" && grep -q 'PASSED!' "$log"; then return 0; fi
  local t rc
  for t in $(seq 1 $MAX_TRIES); do
    { echo "### CMD: CONFIGS=\"$CFG\" ./ci/blackbox.sh $*"; echo "### ATTEMPT: $t"; echo "### START: $(date -Is)"; } > "$log"
    local s=$(date +%s)
    (cd "$B" && CONFIGS="$CFG" timeout --kill-after=30 $TMO ./ci/blackbox.sh "$@") >> "$log" 2>&1
    rc=$?
    { echo "### EXIT: $rc"; echo "### ELAPSED_S: $(( $(date +%s) - s ))"; } >> "$log"
    if [ $rc -eq 0 ] && grep -q 'PASSED!' "$log"; then
      echo "$(date -Is) OK   $DRV n=$NW w=$SPEC $(basename $log .log) try=$t t=$(( $(date +%s) - s ))s" >> "$OUT/progress.txt"; return 0
    fi
    cp "$log" "$log.fail$t"
    echo "$(date -Is) FAIL $DRV n=$NW w=$SPEC $(basename $log .log) try=$t rc=$rc" >> "$OUT/progress.txt"
  done
  return 1
}

mkdir -p "$OUT/bench/$DRV" "$OUT/apps/$DRV"
for spec in m0 m1 m2 m3c1 m3c2; do
  m=${spec#m}; m=${m%%c*}; c=2; [[ $spec == *c* ]] && c=${spec##*c}
  [ "$m" = 3 ] && [ "$NW" = 1 ] && continue
  run_job "$OUT/bench/$DRV/${spec}_n${NW}_w${SPEC}.log" --driver=$DRV --app=ooo_bench "--args=-m$m -s32 -c$c" --warps=$NW --perf=1
done
if [[ $SPEC != *i* ]]; then
  for app in vecadd sgemm sgemv dotproduct conv3 stencil3d relu madmax; do
    args=(--driver=$DRV --app=$app --warps=$NW --perf=1)
    [ $app = sgemm ] && args+=("--args=-n32")
    run_job "$OUT/apps/$DRV/${app}_n${NW}_w${SPEC}.log" "${args[@]}"
  done
fi
echo "$(date -Is) CFG_DONE $DRV n=$NW w=$SPEC" >> "$OUT/progress.txt"
