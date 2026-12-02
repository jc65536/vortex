#!/bin/bash
# Usage (inside vortex-dev, from any dir): sweep.sh <build_dir> <out_dir> <driver> "<modes>" "<warps>" "<windows>" [steps]
# Mode spec: m0 m1 m2 or m3c1 / m3c2 (hetero with compute multiplier).
BUILD=$1; OUT=$2; DRV=$3; MODES=$4; WARPS=$5; WINS=$6; STEPS=${7:-32}
mkdir -p "$OUT/$DRV"
cd "$BUILD" || exit 1
for spec in $MODES; do
  m=${spec#m}; m=${m%%c*}; c=1; [[ $spec == *c* ]] && c=${spec##*c}
  for nw in $WARPS; do
    [ "$m" = 3 ] && [ "$nw" = 1 ] && continue
    for w in $WINS; do
      log="$OUT/$DRV/${spec}_n${nw}_w${w}.log"
      echo "### CMD: spec=$w ./ci/blackbox.sh --driver=$DRV --app=ooo_bench --args=-m$m -s$STEPS -c$c --warps=$nw --perf=1 --nohup" > "$log"
      # Window spec: base (pristine, no flag), N (window N), or NiM (window N, IBUF_SIZE M).
      if [ "$w" = base ]; then cfg=""
      elif [[ $w == *i* ]]; then cfg="-DVX_CFG_ISSUE_WINDOW_SIZE=${w%%i*} -DVX_CFG_IBUF_SIZE=${w##*i}"
      else cfg="-DVX_CFG_ISSUE_WINDOW_SIZE=$w"; fi
      CONFIGS="$cfg" timeout 1800 ./ci/blackbox.sh --driver=$DRV --app=ooo_bench --args="-m$m -s$STEPS -c$c" --warps=$nw --perf=1 --nohup >> "$log" 2>&1
      echo "### EXIT: $?" >> "$log"
      echo "$DRV $spec n=$nw w=$w $(grep -o 'cycles=[0-9]*' "$log" | tail -1) $(grep -c PASSED "$log")"
    done
  done
done
