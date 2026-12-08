#!/bin/bash
# In-order equal-capacity control with early unlock: W=1, IBUF_SIZE=8, unlock=2 (1 and 2 warps).
D=/vortex/.ignore/alt-fetch_wt; L=$D/docs/ooo_alt/fetch/logs/bench
while pgrep -f "fetch/post.sh" >/dev/null; do sleep 15; done
cd $D/build_rtl; export THREADS=4 MAKEFLAGS=-j4
for nw in 1 2; do for spec in m0 m2 m1; do
  m=${spec#m}; log=$L/${spec}_n${nw}_w1i8_u2.log
  export CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=1 -DVX_CFG_IBUF_SIZE=8 -DVX_CFG_FETCH_EARLY_UNLOCK=2"
  echo "### CMD: CONFIGS=\"$CONFIGS\" ./ci/blackbox.sh --driver=rtlsim --app=ooo_bench --args=-m$m -s32 -c1 --warps=$nw --perf=1" > $log
  timeout 1800 ./ci/blackbox.sh --driver=rtlsim --app=ooo_bench --args="-m$m -s32 -c1" --warps=$nw --perf=1 --nohup >> $log 2>&1
  echo "### EXIT: $?" >> $log
  echo "$spec n=$nw 1i8 u2 $(grep -o 'cycles=[0-9]*' $log | tail -1) $(grep -c PASSED $log)"
done; done
echo CTRL_DONE
