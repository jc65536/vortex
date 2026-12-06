#!/usr/bin/env bash
set -euo pipefail
ENV_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$ENV_DIR/.." && pwd)
export TOOLDIR=${TOOLDIR:-$HOME/tools}
export LD_LIBRARY_PATH="$ENV_DIR/runtime/tcl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export TCL_LIBRARY="$ENV_DIR/runtime/tcl/tcl8.6"
export YOSYS="$TOOLDIR/yosys/bin/yosys" STA="$TOOLDIR/sta/bin/sta"
export ROOT TOP=VX_fifo_scoreboard_cost_top
python3 "$ENV_DIR/workflow.py" "$@"
