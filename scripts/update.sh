#!/usr/bin/env bash
# Pulls the latest restaurant branch and applies it (migrate + build).
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
BENCH_DIR="${BENCH_DIR:-$HOME/xpos-bench}"
export PATH="$HOME/.local/bin:$PATH" NVM_DIR="$HOME/.nvm"
# shellcheck disable=SC1091
[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh"
git -C "$SRC" pull --ff-only
bash "$SRC/.devcontainer/services.sh"
cd "$BENCH_DIR"
bench --site all migrate
bench build --app xpos
echo "Updated. Start with: bash ~/xpos/scripts/start.sh"
