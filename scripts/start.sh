#!/usr/bin/env bash
# Starts ERPNext + X POS installed by scripts/install.sh on http://localhost:8000
export BENCH_DIR="${BENCH_DIR:-$HOME/xpos-bench}"
exec bash "$(dirname "$0")/../.devcontainer/start.sh"
