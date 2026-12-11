#!/usr/bin/env bash
# Production install of ERPNext v16 + X POS (restaurant branch) on a fresh Ubuntu 22.04/24.04 server
# (x86 or ARM, e.g. Oracle Cloud Free Tier). Run as root, or paste as a cloud-init script:
#
#   #!/bin/bash
#   export ADMIN_PASSWORD='choose-a-strong-password'   # no single quote (') in it
#   curl -fsSL https://raw.githubusercontent.com/Mahmoudmagdy207/xpos/restaurant/scripts/install-server.sh | bash
#
# What you get: https://pos-<ip-with-dashes>.sslip.io (free certificate), services that start on boot,
# a daily backup, and the restaurant set up (company, cashier screen, tables, users, menu).
# Progress shows on http://<server-ip>/ while it installs. Log: /var/log/xpos-install.log
# Everything is inside { } so bash reads the whole script before running it: safe with `curl | bash`.
{
set -Eeuo pipefail
umask 022
cd /
exec </dev/null > >(tee -a /var/log/xpos-install.log) 2>&1
export CI=1 COREPACK_ENABLE_DOWNLOAD_PROMPT=0 PIP_NO_INPUT=1

# One run at a time; a cron job below retries with the latest script from GitHub until it finishes.
exec 9>/run/xpos-install.lock
flock -n 9 || { echo "another install run is active"; exit 0; }
[ -f /root/xpos-site.txt ] && [ "${XPOS_FORCE:-0}" != "1" ] && { echo "already installed"; exit 0; }

# The password comes from the cloud-init script the first time; later runs read the saved copy.
PW_FILE=/root/.xpos-admin
if [ -n "${ADMIN_PASSWORD:-}" ] && [ "$ADMIN_PASSWORD" != "PUT_PASSWORD_HERE" ]; then
	(umask 077; printf '%s' "$ADMIN_PASSWORD" > "$PW_FILE")
elif [ -f "$PW_FILE" ]; then
	ADMIN_PASSWORD="$(cat "$PW_FILE")"
fi
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
if [ "$ADMIN_PASSWORD" = "PUT_PASSWORD_HERE" ] || [ ${#ADMIN_PASSWORD} -lt 8 ]; then
	mkdir -p /var/www/html && echo '<meta charset="utf-8"><h2 style="text-align:center">لازم تكتب باسورد الأدمن (8 حروف على الأقل) في سكريبت التسطيب</h2>' > /var/www/html/index.html
	echo "ADMIN_PASSWORD not set"; exit 1
fi
cat > /etc/cron.d/xpos-install-retry <<'CRON'
*/10 * * * * root [ -f /root/xpos-site.txt ] || (curl -fsSL https://raw.githubusercontent.com/Mahmoudmagdy207/xpos/restaurant/scripts/install-server.sh -o /root/install-server.sh && bash /root/install-server.sh) >/dev/null 2>&1
CRON
REPO="${XPOS_REPO:-https://github.com/Mahmoudmagdy207/xpos}"
BRANCH="${XPOS_BRANCH:-restaurant}"
COMPANY="${XPOS_COMPANY:-KAK}"
ABBR="${XPOS_ABBR:-KAK}"
MENU="${XPOS_MENU:-kak}"
USER_DOMAIN="${XPOS_USER_DOMAIN:-kak.local}"
FRAPPE_USER=frappe
BENCH=/home/$FRAPPE_USER/frappe-bench
export DEBIAN_FRONTEND=noninteractive

STATUS=/var/www/html/index.html
STEP=""
page() {  # $1 title, $2 message
	mkdir -p /var/www/html
	local tail_html
	tail_html="$(tail -n 25 /var/log/xpos-install.log 2>/dev/null | grep -vF -- "$ADMIN_PASSWORD" \
		| sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e "s/${DB_ROOT_PASSWORD:-@@none@@}/***/g")"
	cat > "$STATUS" <<HTML
<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="20">
<title>XPOS install</title><body style="font-family:sans-serif;text-align:center;margin-top:8vh">
<h2>$1</h2><p style="font-size:1.4em">$2</p><p>$(date '+%H:%M')</p>
<pre dir="ltr" style="text-align:left;font-size:11px;background:#f4f4f4;padding:8px;max-width:95%;margin:auto;white-space:pre-wrap">$tail_html</pre></body>
HTML
}
status() { STEP="$*"; echo "==> $(date '+%H:%M:%S') $*"; page "جاري تسطيب السيستم..." "$*"; }
trap 'echo "!! failed at line $LINENO"; page "حصلت مشكلة - هيتعاد تلقائي كل 10 دقايق" "$STEP"' ERR
as_frappe() { (cd /tmp && sudo -u "$FRAPPE_USER" -H bash -lc "cd ~ && export PATH=\$HOME/.local/bin:\$PATH; $*"); }

# Repair what an earlier run under umask 077 left unreadable (apt keys, global npm, web root, configs).
chmod 755 /var/www /var/www/html 2>/dev/null || true
chmod a+r /var/www/html/* /etc/apt/sources.list.d/* /etc/apt/keyrings/* /usr/share/keyrings/* \
	/etc/apt/trusted.gpg.d/* /etc/mysql/mariadb.conf.d/* /etc/cron.d/xpos-* 2>/dev/null || true
[ -d /usr/lib/node_modules ] && chmod -R a+rX /usr/lib/node_modules
[ -d /usr/local/lib/node_modules ] && chmod -R a+rX /usr/local/lib/node_modules

status "1/8 تجهيز السيرفر"
apt-get update -qq
apt-get install -y -qq nginx curl git build-essential pkg-config libffi-dev libssl-dev cmake \
	libjpeg-dev zlib1g-dev libpq-dev libxml2-dev libxslt1-dev libcairo2-dev libfreetype-dev liblcms2-dev libwebp-dev \
	rustc cargo \
	supervisor redis-server cron fontconfig xvfb libfontconfig iptables-persistent certbot python3-certbot-nginx >/dev/null
systemctl enable --now nginx
systemctl disable --now redis-server >/dev/null 2>&1 || true  # bench runs its own redis
# Oracle images block everything but SSH in iptables.
for port in 80 443; do
	iptables -C INPUT -p tcp --dport $port -j ACCEPT 2>/dev/null || iptables -I INPUT 5 -p tcp --dport $port -j ACCEPT
done
netfilter-persistent save >/dev/null 2>&1 || true
# A little swap so builds never run out of memory on small machines.
if ! swapon --show | grep -q .; then
	fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
	echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
timedatectl set-timezone Africa/Cairo || true

status "2/8 قاعدة البيانات MariaDB"
if ! command -v mariadb >/dev/null; then
	curl -LsS https://r.mariadb.com/downloads/mariadb_repo_setup | bash -s -- --mariadb-server-version="mariadb-11.8" >/dev/null
	apt-get install -y -qq mariadb-server mariadb-client libmariadb-dev >/dev/null
fi
cat > /etc/mysql/mariadb.conf.d/99-frappe.cnf <<'CNF'
[mysqld]
character-set-server = utf8mb4
collation-server = utf8mb4_unicode_ci
innodb_buffer_pool_size = 1G
[mysql]
default-character-set = utf8mb4
CNF
systemctl restart mariadb
DB_PW_FILE=/root/.xpos-db-root
[ -f $DB_PW_FILE ] || { openssl rand -hex 24 > $DB_PW_FILE; chmod 600 $DB_PW_FILE; }
DB_ROOT_PASSWORD="$(cat $DB_PW_FILE)"
# Password login for root (bench needs it); OS root keeps socket login too. Always applied: the
# socket login alone would pass a "can I log in" check without the password ever being set.
mariadb -e "ALTER USER 'root'@'localhost' IDENTIFIED VIA mysql_native_password USING PASSWORD('$DB_ROOT_PASSWORD') OR unix_socket; FLUSH PRIVILEGES;"
mariadb -h127.0.0.1 -uroot -p"$DB_ROOT_PASSWORD" -e "select 1" >/dev/null || echo "!! root password login over TCP failed"

status "3/8 Node و Python"
if [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -lt 24 ]; then
	curl -fsSL https://deb.nodesource.com/setup_24.x | bash - >/dev/null
	apt-get install -y -qq nodejs >/dev/null
fi
command -v yarn >/dev/null || npm install -g yarn >/dev/null
id $FRAPPE_USER >/dev/null 2>&1 || useradd -m -s /bin/bash $FRAPPE_USER
chmod o+x /home/$FRAPPE_USER
# bench restarts its services through sudo; allow just those commands without a password.
cat > /etc/sudoers.d/frappe-bench <<SUDO
$FRAPPE_USER ALL=(root) NOPASSWD: /usr/bin/supervisorctl, /usr/sbin/nginx, /usr/bin/systemctl reload nginx
SUDO
chmod 440 /etc/sudoers.d/frappe-bench && visudo -cf /etc/sudoers.d/frappe-bench >/dev/null
as_frappe 'command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null'
as_frappe 'uv python install 3.14 >/dev/null && (uv tool install frappe-bench >/dev/null 2>&1 || uv tool upgrade frappe-bench >/dev/null)'

PUBLIC_IP="$(curl -fsS https://api.ipify.org || curl -fsS https://ifconfig.me)"
SITE="${XPOS_SITE:-pos-${PUBLIC_IP//./-}.sslip.io}"
export ELECTRON_SKIP_BINARY_DOWNLOAD=1 CYPRESS_INSTALL_BINARY=0

status "4/8 تنزيل ERPNext (بياخد وقت)"
if [ ! -f "$BENCH/sites/apps.txt" ] || [ ! -f "$BENCH/Procfile" ] || ! "$BENCH/env/bin/python" -c "import frappe" 2>/dev/null \
	|| [ ! -d "$BENCH/sites/assets/frappe" ]; then
	rm -rf "$BENCH"
	as_frappe "bench init --frappe-branch version-16 --python \"\$(uv python find 3.14)\" $BENCH"
fi
cd "$BENCH"
"$BENCH/env/bin/python" -c "import erpnext" 2>/dev/null || { rm -rf apps/erpnext; sed -i '/^erpnext$/d' sites/apps.txt 2>/dev/null || true; as_frappe "cd $BENCH && bench get-app --branch version-16 https://github.com/frappe/erpnext"; }

status "5/8 تنزيل X POS والتعديلات"
if [ -d apps/xpos ] && "$BENCH/env/bin/python" -c "import xpos" 2>/dev/null; then
	as_frappe "cd $BENCH/apps/xpos && git fetch -q $REPO $BRANCH && git reset -q --hard FETCH_HEAD"
else
	rm -rf apps/xpos; sed -i '/^xpos$/d' sites/apps.txt 2>/dev/null || true
	as_frappe "cd $BENCH && ELECTRON_SKIP_BINARY_DOWNLOAD=1 CYPRESS_INSTALL_BINARY=0 bench get-app --branch $BRANCH $REPO"
fi

status "6/8 تشغيل دائم"
as_frappe "cd $BENCH && bench setup supervisor --yes --user $FRAPPE_USER"
ln -sf "$BENCH/config/supervisor.conf" /etc/supervisor/conf.d/frappe-bench.conf
systemctl enable --now supervisor >/dev/null
supervisorctl reread >/dev/null && supervisorctl update >/dev/null
sleep 5

status "7/8 إنشاء الموقع وتجهيز المطعم"
if ! as_frappe "cd $BENCH && bench --site '$SITE' list-apps 2>/dev/null | grep -q xpos"; then
	as_frappe "cd $BENCH && bench new-site --force '$SITE' --db-root-username root --db-root-password '$DB_ROOT_PASSWORD' \
		--admin-password '$ADMIN_PASSWORD' --install-app erpnext --install-app xpos"
fi
as_frappe "cd $BENCH && bench use '$SITE' && bench --site '$SITE' enable-scheduler && bench --site '$SITE' set-config host_name 'https://$SITE'"
BOOT=/home/$FRAPPE_USER/.xpos-bootstrap.json
COMPANY="$COMPANY" ABBR="$ABBR" MENU="$MENU" USER_DOMAIN="$USER_DOMAIN" python3 -c '
import json, os
print(json.dumps({"company": os.environ["COMPANY"], "abbr": os.environ["ABBR"], "menu": os.environ["MENU"],
	"user_domain": os.environ["USER_DOMAIN"], "user_password": os.environ["ADMIN_PASSWORD"]}))' > "$BOOT"
chown $FRAPPE_USER "$BOOT" && chmod 600 "$BOOT"
as_frappe "cd $BENCH && bench --site '$SITE' execute xpos.xpos_restaurant.bootstrap.run --kwargs \"{'config_file':'$BOOT'}\"" | tail -1
rm -f "$BOOT"
as_frappe "cd $BENCH && CYPRESS_INSTALL_BINARY=0 ELECTRON_SKIP_BINARY_DOWNLOAD=1 bench build && bench --site '$SITE' clear-cache"
as_frappe "cd $BENCH && bench setup nginx --yes"
# bench's nginx config logs with format "main", which Ubuntu's nginx.conf does not define.
cat > /etc/nginx/conf.d/00-log-format.conf <<'NGX'
log_format main '$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent" "$http_x_forwarded_for"';
NGX
ln -sf "$BENCH/config/nginx.conf" /etc/nginx/conf.d/frappe-bench.conf
rm -f /etc/nginx/sites-enabled/default
supervisorctl restart all >/dev/null
nginx -t && (systemctl reload nginx || systemctl restart nginx)

status "8/8 شهادة https"
certbot --nginx -d "$SITE" --non-interactive --agree-tos --register-unsafely-without-email --redirect \
	|| echo "!! certificate failed; the site still works on http://$SITE"
systemctl reload nginx || systemctl restart nginx

# Pull new versions of X POS from GitHub automatically (checks every 10 minutes).
cat > /etc/cron.d/xpos-update <<CRON
*/10 * * * * $FRAPPE_USER bash $BENCH/apps/xpos/scripts/update-server.sh >/dev/null 2>&1
CRON
chmod 644 /etc/cron.d/xpos-update

# Daily backup at 04:00 (kept 7 days).
cat > /etc/cron.d/xpos-backup <<CRON
0 4 * * * $FRAPPE_USER cd $BENCH && /home/$FRAPPE_USER/.local/bin/bench --site '$SITE' backup >/dev/null 2>&1 && find $BENCH/sites/'$SITE'/private/backups -mtime +7 -delete
CRON

echo "$SITE" > /root/xpos-site.txt
rm -f /etc/cron.d/xpos-install-retry
page "السيستم جاهز ✅" "https://$SITE"
echo "==> DONE: https://$SITE"
exit 0
}
