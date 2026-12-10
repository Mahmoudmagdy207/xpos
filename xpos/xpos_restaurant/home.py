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
	if KITCHEN_ROLE in roles:
		return "/xpos/kitchen"
	if is_pos_user(user):
		return "/xpos/pos"
	return None


def on_login(login_manager):
	home = home_for(login_manager.user)
	if home:
		frappe.local.flags.home_page = home.lstrip("/") if home.startswith("/") else f"desk/{home}"


def extend_bootinfo(bootinfo):
	bootinfo.xpos_home = home_for()
