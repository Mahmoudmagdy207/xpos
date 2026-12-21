# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Where each kind of user lands: the owner keeps the desk as it is, a restaurant manager opens the
Restaurant workspace, the kitchen opens the kitchen screen and a cashier opens the POS."""

import frappe

MANAGER_ROLE = "Restaurant Manager"
KITCHEN_ROLE = "Kitchen User"


def is_pos_user(user: str) -> bool:
	return bool(
		frappe.get_all(
			"POS Profile User", filters={"user": user, "parenttype": "POS Profile"}, limit=1, ignore_permissions=True
		)
	)


def home_for(user: str | None = None) -> str | None:
	"""A route (`desk` route without the prefix, or an absolute `/path`), or None to keep Frappe's."""
	user = user or frappe.session.user
	if not user or user in ("Guest", "Administrator"):
		return None
	roles = set(frappe.get_roles(user))
	if "System Manager" in roles:
		return None
	if MANAGER_ROLE in roles:
		return "restaurant"
	from xpos.xpos_restaurant.access import job_of

	job = job_of(user)
	if job:
		desk = [a for a, lvl in job["areas"].items() if lvl != "none" and a not in ("pos", "kitchen")]
		if desk:
			return "restaurant"
		if job["areas"].get("pos") == "edit":
			return "/xpos/pos"
		if job["areas"].get("kitchen") == "view":
			return "/xpos/kitchen"
		return "restaurant"
	if KITCHEN_ROLE in roles:
		return "/xpos/kitchen"
	if is_pos_user(user):
		return "/xpos/pos"
	return None


def on_login(login_manager):
	home = home_for(login_manager.user)
	if home:
		frappe.local.flags.home_page = home.lstrip("/") if home.startswith("/") else f"desk/{home}"


# Which sidebar links and shortcuts each part of the restaurant page covers (for jobs).
LINK_AREAS = [
	("/desk/xpos-screen/dashboard", "dashboard"),
	("/xpos/pos", "pos"),
	("/xpos/tables", "pos"),
	("/xpos/kitchen", "kitchen"),
	("/desk/xpos-screen/drawer-count", "drawer"),
	("/desk/xpos-screen/staff-setup", "staff"),
	("/desk/xpos-screen/staff", "staff"),
	("/desk/xpos-screen/attendance-place", "staff"),
	("/desk/xpos-screen/drivers-report", "delivery"),
	("/desk/xpos-screen/delivery-zones", None),
	("/desk/xpos-screen/receipt-design", None),
	("/desk/xpos-screen/branches", None),
	("/desk/xpos-screen/menu", "menu"),
	("/desk/xpos-screen/stop-items", "stop"),
	("/desk/xpos-screen/offers", "menu"),
	("/desk/xpos-screen/stock", "stock"),
	("/desk/xpos-screen/min-stock", "stock"),
	("/desk/xpos-screen/purchases", "purchases"),
	("/desk/xpos-screen/cash", "cash"),
	("/desk/xpos-screen/sales-reports", "reports"),
	("/desk/xpos-screen/admin-settings", None),
	("/desk/xpos-screen/other-settings/tables", "tables"),
	("/desk/xpos-screen/other-settings", None),
]


def hidden_links(user: str | None = None) -> list[str]:
	"""URL starts the user's job doesn't include (None: show everything)."""
	from xpos.xpos_restaurant.access import job_of

	job = job_of(user)
	if not job:
		return []
	hidden = []
	for url, area in LINK_AREAS:
		if area is None or job["areas"].get(area, "none") == "none":
			hidden.append(url)
	# A more specific allowed link wins over a hidden prefix (other-settings/tables).
	allowed = [u for u, a in LINK_AREAS if a and job["areas"].get(a, "none") != "none"]
	return [h for h in hidden if h not in allowed]


def extend_bootinfo(bootinfo):
	bootinfo.xpos_home = home_for()
	hide = hidden_links()
	if hide:
		import json

		shortcuts = []
		try:
			ws = json.load(open(frappe.get_app_path("xpos", "xpos_restaurant", "workspace", "restaurant", "restaurant.json")))
			for sc in ws.get("shortcuts") or []:
				url = sc.get("url") or ""
				if url and any(url.startswith(h) for h in hide):
					shortcuts.append(frappe._(sc.get("label")))
		except Exception:
			pass
		allowed = [u for u, a in LINK_AREAS if a and u not in hide]
		bootinfo.xpos_hide = {"urls": hide, "allowed": allowed, "labels": shortcuts}
