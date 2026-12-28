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

# Extra apps (scripts/extra-apps.txt) still to install; they go in at night only (02-06 Cairo).
night=0
hour="$(TZ=Africa/Cairo date +%-H)"
{ [ "$hour" -ge 2 ] && [ "$hour" -lt 6 ]; } && night=1
[ "${XPOS_FORCE_APPS:-0}" = "1" ] && night=1
needs_apps=0
if [ -f "$BENCH/apps/xpos/scripts/extra-apps.txt" ]; then
	for entry in $(grep -v '^#' "$BENCH/apps/xpos/scripts/extra-apps.txt"); do
		[ -d "$BENCH/apps/${entry%%@*}" ] || needs_apps=1
	done
fi

[ "$remote" != "$local_head" ] || [ "${XPOS_FORCE:-0}" = "1" ] || { [ "$needs_apps" = 1 ] && [ "$night" = 1 ]; } || exit 0

exec >>"$HOME/xpos-update.log" 2>&1
echo "==> $(date '+%F %T') updating ${local_head:0:7} -> ${remote:0:7}"
git fetch -q "$REPO" "$BRANCH"
git reset -q --hard FETCH_HEAD
cd "$BENCH"
"$BENCH/env/bin/pip" install -q -e apps/xpos || true
# The owner can ask for it now (nobody on the till): commit scripts/install-apps-now.
[ -f apps/xpos/scripts/install-apps-now ] && night=1
if [ "$night" = 1 ] && [ -f apps/xpos/scripts/extra-apps.txt ]; then
	for entry in $(grep -v '^#' apps/xpos/scripts/extra-apps.txt); do
		app="${entry%%@*}"; branch="${entry#*@}"
		if [ ! -d "apps/$app" ]; then
			echo "==> installing $app ($branch)"
			bench get-app --branch "$branch" "https://github.com/frappe/$app" || { echo "get-app $app failed"; continue; }
		fi
		for site in $(ls sites); do
			[ -f "sites/$site/site_config.json" ] || continue
			bench --site "$site" list-apps 2>/dev/null | grep -q "^$app" || bench --site "$site" install-app "$app" || echo "install-app $app failed on $site"
		done
	done
fi
for site in $(ls sites); do
	[ -f "sites/$site/site_config.json" ] || continue
	bench --site "$site" migrate
done
bench build
for site in $(ls sites); do
	[ -f "sites/$site/site_config.json" ] && bench --site "$site" clear-cache
done
# WhatsApp numbers linked by QR: a small service next to the bench (supervisor keeps it up).
WA="$BENCH/apps/xpos/whatsapp-web"
if [ -f "$WA/package-lock.json" ] && command -v node >/dev/null 2>&1; then
	lock="$(sha1sum "$WA/package-lock.json" | cut -d' ' -f1)"
	if [ "$(cat "$WA/node_modules/.xpos-lock" 2>/dev/null)" != "$lock" ]; then
		if (cd "$WA" && npm ci --omit=dev --no-audit --no-fund); then echo "$lock" > "$WA/node_modules/.xpos-lock"; else echo "whatsapp-web: npm ci failed"; fi
	fi
	conf="$BENCH/config/supervisor.conf"
	if [ -f "$conf" ] && ! grep -q "program:xpos-whatsapp" "$conf"; then
		cat >> "$conf" <<SUP

[program:xpos-whatsapp]
command=$(command -v node) $WA/service.mjs
directory=$WA
environment=XPOS_BENCH="$BENCH"
user=$(whoami)
autostart=true
autorestart=true
stopwaitsecs=10
stdout_logfile=$BENCH/logs/xpos-whatsapp.log
redirect_stderr=true
SUP
		sudo /usr/bin/supervisorctl reread || true
		sudo /usr/bin/supervisorctl update || true
	fi
fi
sudo /usr/bin/supervisorctl restart all
echo "==> $(date '+%F %T') done"
