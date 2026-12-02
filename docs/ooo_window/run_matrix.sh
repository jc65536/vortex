#!/bin/bash
# Usage (inside container): run_matrix.sh <build_dir> <out_dir> <driver>
# Runs serially for one driver: all apps x {default, warps1}.
BUILD=$1; OUT=$2; DRV=$3
APPS="vecadd sgemm sgemv dotproduct conv3 stencil3d relu madmax"
TMO=${TMO:-1200}
mkdir -p "$OUT/$DRV"
cd "$BUILD" || exit 1
for cfg in default warps1; do
  for app in $APPS; do
    args=(--driver=$DRV --app=$app --perf=1 --nohup)
    [ "$app" = sgemm ] && args+=("--args=-n32")
    [ "$cfg" = warps1 ] && args+=(--warps=1)
    log="$OUT/$DRV/${app}_${cfg}.log"
    {
      echo "### CMD: ./ci/blackbox.sh ${args[*]}"
      echo "### START: $(date -Is)"
    } > "$log"
    start=$(date +%s)
    timeout --kill-after=30 $TMO ./ci/blackbox.sh "${args[@]}" >> "$log" 2>&1
    rc=$?
    end=$(date +%s)
    { echo "### EXIT: $rc"; echo "### ELAPSED_S: $((end-start))"; } >> "$log"
    echo "$DRV $app $cfg rc=$rc t=$((end-start))s"
  done
done
