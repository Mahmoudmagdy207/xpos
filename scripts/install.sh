#!/usr/bin/env bash
# One-command install of ERPNext v16 + X POS (restaurant branch) on Ubuntu or WSL.
#   curl -fsSL https://raw.githubusercontent.com/Mahmoudmagdy207/xpos/restaurant/scripts/install.sh | bash
# Takes 20-60 minutes depending on the internet speed. Safe to run again if it stops.
set -euo pipefail

REPO="${XPOS_REPO:-https://github.com/Mahmoudmagdy207/xpos}"
BRANCH="${XPOS_BRANCH:-restaurant}"
SRC="${XPOS_SRC:-$HOME/xpos}"
export BENCH_DIR="${BENCH_DIR:-$HOME/xpos-bench}"
LOG="$HOME/xpos-install.log"

printf '\n\033[1;33m==> X POS install (log: %s)\033[0m\n' "$LOG"
sudo -v

if ! command -v git >/dev/null; then
	sudo apt-get update -qq && sudo apt-get install -y -qq git
fi
if [ -d "$SRC/.git" ]; then
	git -C "$SRC" fetch -q origin "$BRANCH" && git -C "$SRC" checkout -q "$BRANCH" && git -C "$SRC" pull -q --ff-only
else
	git clone -q -b "$BRANCH" "$REPO" "$SRC"
fi

bash "$SRC/.devcontainer/setup.sh" 2>&1 | tee -a "$LOG"

cat <<MSG

==> Installed. Start it any time with:
      bash ~/xpos/scripts/start.sh
    Then open http://localhost:8000  (Administrator / admin)
    POS screen: http://localhost:8000/xpos
MSG
