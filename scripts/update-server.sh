#!/usr/bin/env bash
# Keep a production server on the latest "restaurant" branch of X POS. Runs from cron as the bench
# user every 10 minutes; does nothing unless GitHub has a new commit. Log: ~/xpos-update.log
#   XPOS_FORCE=1 bash ~/frappe-bench/apps/xpos/scripts/update-server.sh   # update now
set -Eeuo pipefail
export PATH="$HOME/.local/bin:$PATH" CI=1 ELECTRON_SKIP_BINARY_DOWNLOAD=1 CYPRESS_INSTALL_BINARY=0
REPO="${XPOS_REPO:-https://github.com/Mahmoudmagdy207/xpos}"
BRANCH="${XPOS_BRANCH:-restaurant}"
BENCH="${BENCH_DIR:-$HOME/frappe-bench}"
exec 9>/tmp/xpos-update.lock
flock -n 9 || exit 0

cd "$BENCH/apps/xpos"
remote="$(git ls-remote "$REPO" "refs/heads/$BRANCH" | cut -f1)"
[ -n "$remote" ] || exit 0
local_head="$(git rev-parse HEAD)"
[ "$remote" != "$local_head" ] || [ "${XPOS_FORCE:-0}" = "1" ] || exit 0

exec >>"$HOME/xpos-update.log" 2>&1
echo "==> $(date '+%F %T') updating ${local_head:0:7} -> ${remote:0:7}"
git fetch -q "$REPO" "$BRANCH"
git reset -q --hard FETCH_HEAD
cd "$BENCH"
"$BENCH/env/bin/pip" install -q -e apps/xpos || true
for site in $(ls sites); do
	[ -f "sites/$site/site_config.json" ] || continue
	bench --site "$site" migrate
done
bench build
for site in $(ls sites); do
	[ -f "sites/$site/site_config.json" ] && bench --site "$site" clear-cache
done
sudo /usr/bin/supervisorctl restart all
echo "==> $(date '+%F %T') done"
