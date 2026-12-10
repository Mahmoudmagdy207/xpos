#!/usr/bin/env bash
# Starts MariaDB and Redis inside the codespace (every start; safe to run again).
if command -v mariadbd >/dev/null || command -v mysqld >/dev/null; then
	if ! mariadb-admin ping >/dev/null 2>&1 && ! sudo mariadb-admin ping >/dev/null 2>&1; then
		sudo service mariadb start >/dev/null 2>&1 || sudo service mysql start >/dev/null 2>&1 || true
	fi
fi
if command -v redis-server >/dev/null && ! redis-cli ping >/dev/null 2>&1; then
	sudo service redis-server start >/dev/null 2>&1 || redis-server --daemonize yes >/dev/null 2>&1 || true
fi
exit 0
