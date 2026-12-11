"""Make the web-served parts of the bench readable by the web server (nginx runs as another user).

A bench built under a restrictive umask (077) leaves sites/assets and the apps' public folders private,
so nginx answers 403/404 for CSS and JS. Runs on every full cache clear; cheap when nothing to fix.
Only the static parts become world-readable: never site_config.json or private files.
"""

import os
import stat

import frappe

_DIR_BITS = stat.S_IXGRP | stat.S_IXOTH
_READ_BITS = stat.S_IRGRP | stat.S_IROTH


def _add(path: str, bits: int) -> None:
	try:
		st = os.lstat(path)
		if stat.S_ISLNK(st.st_mode) or os.getuid() != st.st_uid:
			return
		if (st.st_mode & bits) != bits:
			os.chmod(path, st.st_mode | bits)
	except OSError:
		pass


def _open_tree(root: str) -> None:
	if not os.path.isdir(root):
		return
	_add(root, _DIR_BITS | _READ_BITS)
	for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
		for d in dirnames:
			_add(os.path.join(dirpath, d), _DIR_BITS | _READ_BITS)
		for f in filenames:
			_add(os.path.join(dirpath, f), _READ_BITS)


def fix_static_permissions() -> None:
	try:
		sites = os.path.abspath(frappe.local.sites_path or "sites")
		bench = os.path.dirname(sites)
		assets = os.path.join(sites, "assets")
		if os.path.isdir(assets) and os.stat(assets).st_mode & stat.S_IROTH:
			return  # already readable: the usual case
		for path in (bench, sites, os.path.join(bench, "apps")):
			_add(path, _DIR_BITS)
		_open_tree(assets)
		for app in os.listdir(os.path.join(bench, "apps")):
			app_dir = os.path.join(bench, "apps", app)
			_add(app_dir, _DIR_BITS)
			_add(os.path.join(app_dir, app), _DIR_BITS)
			_open_tree(os.path.join(app_dir, app, "public"))
		for site in os.listdir(sites):
			site_dir = os.path.join(sites, site)
			if os.path.isfile(os.path.join(site_dir, "site_config.json")):
				_add(site_dir, _DIR_BITS)
				_open_tree(os.path.join(site_dir, "public"))
	except Exception:
		pass  # never break a cache clear
