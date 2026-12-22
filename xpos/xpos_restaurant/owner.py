# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Owner vs manager.

The owner (Restaurant Owner) runs the business from the Restaurant screen; the admin (System
Manager) also keeps the technical desk. A manager does the daily work (purchases, receiving
stock, transfers) but the things that move money out, rewrite what was recorded or change prices
need the owner: cancelling submitted purchase/stock/payment documents, stock reconciliation, paying
a supplier, selling prices and recipes.
"""

import frappe
from frappe import _

OWNER_ROLE = "Restaurant Owner"
MANAGER_ROLE = "Restaurant Manager"


def is_owner(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	roles = set(frappe.get_roles(user))
	return bool(roles & {OWNER_ROLE, "System Manager"})


def manager_only(user: str | None = None) -> bool:
	"""A manager who is not the owner or the admin."""
	user = user or frappe.session.user
	if user in ("Administrator", "Guest") or frappe.flags.in_install or frappe.flags.in_migrate:
		return False
	roles = set(frappe.get_roles(user))
	if roles & {OWNER_ROLE, "System Manager"}:
		return False
	if MANAGER_ROLE in roles:
		return True
	from xpos.xpos_restaurant.access import is_job_user

	return is_job_user(user)  # a job the owner made: the same limits, unless given the power


def _limited(power: str) -> bool:
	if not manager_only():
		return False
	from xpos.xpos_restaurant.access import has_power, level

	part = {"stock_count": "stock_count", "pay_suppliers": "supplier_pay"}.get(power)
	if part:
		return level(part) != "edit"
	return not has_power(power)


def _stop(what: str):
	frappe.throw(_("{0} needs the owner. Ask the owner to do it.").format(what), frappe.PermissionError)


# ---- doc_events --------------------------------------------------------------------------------


def no_cancel(doc, method=None):
	if _limited("cancel"):
		_stop(_("Cancelling {0}").format(_(doc.doctype)))


def reconciliation_submit(doc, method=None):
	if _limited("stock_count"):
		_stop(_("Changing stock quantities by hand (Stock Reconciliation)"))


def payment_submit(doc, method=None):
	if doc.get("payment_type") == "Pay" and _limited("pay_suppliers"):
		_stop(_("Paying a supplier"))


def price_change(doc, method=None):
	if doc.get("selling") and manager_only() and not _menu_editor("menu_prices"):
		_stop(_("Changing selling prices"))


def _menu_editor(part: str) -> bool:
	from xpos.xpos_restaurant.access import level

	return level(part) == "edit"


def recipe_change(doc, method=None):
	if manager_only() and not _menu_editor("menu_recipes"):
		_stop(_("Changing recipes"))


# ---- setup -------------------------------------------------------------------------------------


def setup() -> None:
	"""The owner role and a role profile (the manager's roles + owner), one click on a user."""
	from xpos.xpos_restaurant.setup import MANAGER_PROFILE_ROLES

	if not frappe.db.exists("Role", OWNER_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": OWNER_ROLE, "desk_access": 1}).insert(ignore_permissions=True)
	roles = [r for r in (*MANAGER_PROFILE_ROLES, OWNER_ROLE) if frappe.db.exists("Role", r)]
	if not frappe.db.exists("Role Profile", OWNER_ROLE):
		frappe.get_doc(
			{"doctype": "Role Profile", "role_profile": OWNER_ROLE, "roles": [{"role": r} for r in roles]}
		).insert(ignore_permissions=True)
