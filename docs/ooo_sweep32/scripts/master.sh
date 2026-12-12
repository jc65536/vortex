#!/bin/bash
# Overnight sweep (inside vortex-dev): SimX -> rtlsim -> cost flow, each phase after the previous one.
# Latest design, IBUF_SIZE 4, early fetch unlock off. warps {1,2,4,8,16,32} x W {1,2,4,8,12}.
#
# Usage (inside the container, TOOLDIR set, e.g. /opt/vortex-tools):
#   nohup docs/ooo_sweep32/scripts/master.sh &
# Env: OUT = log/progress directory (default <repo>/.ignore/sweep32/out, not committed).
# Creates build dirs <repo>/build_s32_{simx,rtlsim}_<i> and <repo>/build_cost/sweep32.
# Writes cost results to docs/ooo_sweep32/cost/{results,cost_matrix.csv}. Then run ../tabulate.py.
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$S/../../.." && pwd)
OUT=${OUT:-$ROOT/.ignore/sweep32/out}; mkdir -p $OUT
log() { echo "$(date -Is) $*" >> $OUT/master.log; }
WARPS="1 2 4 8 16 32"

setup_build() { # <dir>
  mkdir -p $1 && (cd $1 && ../configure --xlen=32 --tooldir=$TOOLDIR > $1.configure.log 2>&1 && make -s -j8 > $1.make.log 2>&1)
}

# Round-robin the config list over N workers; ascending warps so big builds are spread out.
split_cfgs() { # <nworkers> <idx> <specs>
  local n=$1 i=$2 k=0 out=""
  for nw in $WARPS; do for sp in $3; do
    [ $((k % n)) -eq $i ] && out="$out $nw:$sp"; k=$((k+1))
  done; done
  echo $out
}

phase() { # <driver> <nworkers> <specs>
  local drv=$1 n=$2 specs=$3 i pids=""
  log "PHASE $drv start ($n workers)"
  for i in $(seq 0 $((n-1))); do
    local b=$ROOT/build_s32_${drv}_$i
    setup_build $b || { log "build setup failed: $b (retrying)"; setup_build $b || log "build setup FAILED: $b"; }
  done
  for i in $(seq 0 $((n-1))); do
    $S/worker.sh $drv $ROOT/build_s32_${drv}_$i $OUT "$(split_cfgs $n $i "$specs")" &
    pids="$pids $!"
  done
  wait $pids
  log "PHASE $drv done: $(grep -c ' OK ' $OUT/progress.txt) ok, $(grep ' FAIL ' $OUT/progress.txt | grep -c "try=3") jobs failed after 3 tries (all drivers so far)"
}

log "MASTER start"
phase simx 4 "1 2 4 8 12 1i5 1i7 1i11 1i15"
phase rtlsim 3 "1 2 4 8 12 1i8 1i16"

log "PHASE cost start (32 warps skipped: flow models one issue slice)"
C=$ROOT/docs/ooo_sweep32/cost; export COST_BUILD=$ROOT/build_cost/sweep32; mkdir -p $COST_BUILD/logs
for nw in 1 2 4 8 16; do for w in 1 2 4 8 12; do
  for t in 1 2 3; do
    while [ "$(free -g | awk '/Mem:/{print $7}')" -lt 8 ]; do sleep 30; done
    s=$(date +%s)
    (cd $C && python3 cost_flow.py design --warps $nw --ibuf 4 --window $w) > $COST_BUILD/logs/n${nw}_w${w}.try$t.log 2>&1
    rc=$?
    if [ $rc -eq 0 ] && [ -f $C/results/n${nw}_i4_w${w}/metrics.json ]; then
      echo "$(date -Is) OK   cost n=$nw w=$w try=$t t=$(( $(date +%s) - s ))s" >> $OUT/progress.txt; break
    fi
    echo "$(date -Is) FAIL cost n=$nw w=$w try=$t rc=$rc" >> $OUT/progress.txt
  done
done; done
(cd $C && python3 cost_flow.py collect) >> $OUT/master.log 2>&1
log "PHASE cost done"
log "MASTER ALL DONE"
