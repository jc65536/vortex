#!/bin/bash
# Usage (inside vortex-dev): run_sweep.sh <build_dir> <out_dir> "<W list>" "<warps list>" [apps]
# Serial sweep on simx. Log: <out_dir>/w<W>/simx/<app>_n<warps>.log
# blackbox passes CONFIGS (incl. -DVX_CFG_NUM_WARPS from --warps) to the app's make,
# whose config.stamp rebuilds kernel+host when the flags change, so app and driver match.
BUILD=$1; OUT=$2; WS=$3; WARPS=$4
APPS=${5:-"vecadd sgemm sgemv dotproduct conv3 stencil3d relu madmax"}
TMO=${TMO:-1800}
cd "$BUILD" || exit 1
for W in $WS; do
  mkdir -p "$OUT/w$W/simx"
  for n in $WARPS; do
    for app in $APPS; do
      log="$OUT/w$W/simx/${app}_n${n}.log"
      if [ -n "$SKIP_DONE" ] && grep -q '^### EXIT: 0' "$log" 2>/dev/null; then continue; fi
      args=(--driver=simx --app=$app --warps=$n --perf=1 --nohup)
      [ "$app" = sgemm ] && args+=("--args=-n32")
      { echo "### CMD: CONFIGS=\"-DVX_CFG_ISSUE_WINDOW_SIZE=$W\" ./ci/blackbox.sh ${args[*]}"
        echo "### START: $(date -Is)"; } > "$log"
      start=$(date +%s)
      CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=$W" timeout --kill-after=30 $TMO ./ci/blackbox.sh "${args[@]}" >> "$log" 2>&1
      rc=$?; end=$(date +%s)
      { echo "### EXIT: $rc"; echo "### ELAPSED_S: $((end-start))"; } >> "$log"
      echo "w$W n$n $app rc=$rc t=$((end-start))s"
    done
  done
done
echo SWEEP_DONE
