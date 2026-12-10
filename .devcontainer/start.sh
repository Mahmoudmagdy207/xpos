#!/usr/bin/env bash
# Starts ERPNext / X POS on port 8000. Runs every time you open the codespace.
BENCH_DIR="${BENCH_DIR:-$HOME/frappe-bench}"
export PATH="$HOME/.local/bin:$PATH" NVM_DIR="$HOME/.nvm"
# shellcheck disable=SC1091
[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh"

if [ ! -f "$BENCH_DIR/sites/currentsite.txt" ]; then
	echo "Setup has not finished yet. Watch it with: tail -f /tmp/setup.log  (or run: bash .devcontainer/setup.sh)"
	exit 0
fi
if curl -s -o /dev/null http://127.0.0.1:8000/api/method/ping; then
	echo "ERPNext is already running on port 8000"
	exit 0
fi
bash "$(dirname "$0")/services.sh"
cd "$BENCH_DIR" || exit 1
echo "Starting ERPNext on port 8000 — open the Ports tab and click the globe next to 8000."
echo "Login: Administrator / admin    (stop with Ctrl+C, start again with: bash .devcontainer/start.sh)"
exec bench start
