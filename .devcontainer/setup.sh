#!/usr/bin/env bash
# One-time setup of a development bench with ERPNext v16 and this X POS checkout.
# Runs automatically when the codespace is created (about 15–25 minutes).
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BENCH_DIR="${BENCH_DIR:-$HOME/frappe-bench}"
SITE="${SITE:-pos.localhost}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_ROOT_PASSWORD="${DB_ROOT_PASSWORD:-root}"
REDIS_HOST="${REDIS_HOST:-127.0.0.1}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-admin}"
export ELECTRON_SKIP_BINARY_DOWNLOAD=1 CYPRESS_INSTALL_BINARY=0

log() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

if [ -f "$BENCH_DIR/sites/$SITE/site_config.json" ]; then
	log "Bench already set up at $BENCH_DIR"
	exit 0
fi

if command -v apt-get >/dev/null && [ "${SKIP_APT:-0}" != "1" ]; then
	log "System packages, MariaDB 11.8 and Redis"
	sudo apt-get update -qq
	sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
		git curl build-essential pkg-config xvfb libfontconfig redis-server >/dev/null
	curl -LsS https://r.mariadb.com/downloads/mariadb_repo_setup \
		| sudo bash -s -- --mariadb-server-version="mariadb-11.8" >/dev/null
	sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
		mariadb-server mariadb-client libmariadb-dev >/dev/null
	sudo tee /etc/mysql/mariadb.conf.d/99-frappe.cnf >/dev/null <<'CNF'
[mysqld]
character-set-server = utf8mb4
collation-server = utf8mb4_unicode_ci
[mysql]
default-character-set = utf8mb4
CNF
	bash "$APP_DIR/.devcontainer/services.sh"
	sleep 3
	# Root logs in with a password, which bench needs.
	sudo mariadb -e "ALTER USER 'root'@'localhost' IDENTIFIED VIA mysql_native_password USING PASSWORD('$DB_ROOT_PASSWORD'); FLUSH PRIVILEGES;" \
		|| true
fi

log "Python 3.14 (uv)"
if ! command -v uv >/dev/null; then
	curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"
uv python install 3.14
PYTHON="$(uv python find 3.14)"

log "Node 24 (nvm) and yarn"
if [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -lt 24 ]; then
	export NVM_DIR="$HOME/.nvm"
	if [ ! -s "$NVM_DIR/nvm.sh" ]; then
		curl -so- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
	fi
	# shellcheck disable=SC1091
	. "$NVM_DIR/nvm.sh"
	nvm install 24 >/dev/null
	nvm alias default 24 >/dev/null
fi
command -v yarn >/dev/null || npm install -g yarn >/dev/null

log "bench CLI"
uv tool install frappe-bench >/dev/null || uv tool upgrade frappe-bench >/dev/null

log "Waiting for MariaDB at $DB_HOST"
for _ in $(seq 1 60); do
	mariadb -h "$DB_HOST" -uroot -p"$DB_ROOT_PASSWORD" -e "select 1" >/dev/null 2>&1 && break
	sleep 2
done

log "Frappe v16 bench at $BENCH_DIR"
nice -n 10 bench init --frappe-branch version-16 --python "$PYTHON" \
	--skip-redis-config-generation "$BENCH_DIR"
cd "$BENCH_DIR"
bench set-config -g db_host "$DB_HOST"
bench set-config -g redis_cache "redis://$REDIS_HOST:6379"
bench set-config -g redis_queue "redis://$REDIS_HOST:6379"
bench set-config -g redis_socketio "redis://$REDIS_HOST:6379"

log "ERPNext v16"
nice -n 10 bench get-app --branch version-16 https://github.com/frappe/erpnext

log "X POS (linked to this checkout, so your edits are live)"
nice -n 10 bench get-app --soft-link "$APP_DIR"

log "Site $SITE"
bench new-site "$SITE" \
	--db-root-username root --db-root-password "$DB_ROOT_PASSWORD" \
	--admin-password "$ADMIN_PASSWORD" \
	--install-app erpnext --install-app xpos
bench use "$SITE"
bench --site "$SITE" set-config developer_mode 1
bench --site "$SITE" enable-scheduler

log "Done. ERPNext opens on port 8000 — user Administrator, password $ADMIN_PASSWORD"
