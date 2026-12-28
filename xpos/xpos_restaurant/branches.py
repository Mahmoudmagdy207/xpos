# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Branches: each till (POS Profile) belongs to a branch; online orders, drivers, staff meals and
the manager screens follow it. A branch manager is limited to their branch(es) by a User
Permission on Branch; the owner and the general manager (no such permission) see every branch."""

import frappe
from frappe import _

OWNER_ROLES = {"System Manager"}


def profile_branch(pos_profile: str | None) -> str | None:
	if not pos_profile:
		return None
	return frappe.get_cached_value("POS Profile", pos_profile, "xpos_branch") or None


def branch_profiles(branch: str) -> list[str]:
	return frappe.get_all("POS Profile", filters={"xpos_branch": branch, "disabled": 0}, pluck="name", order_by="creation asc")


def online_profile(branch: str | None, default: str | None = None) -> str | None:
	"""The till that takes a branch's online orders: the default one if it is in that branch."""
	if not branch:
		return default
	if default and profile_branch(default) == branch:
		return default
	profiles = branch_profiles(branch)
	return profiles[0] if profiles else default


def user_branches(user: str | None = None) -> list[str] | None:
	"""Branches a user may manage; None means every branch (owner, general manager)."""
	user = user or frappe.session.user
	if user == "Administrator" or OWNER_ROLES & set(frappe.get_roles(user)):
		return None
	allowed = frappe.get_all(
		"User Permission", filters={"user": user, "allow": "Branch"}, pluck="for_value", ignore_permissions=True
	)
	return sorted(set(allowed)) or None


def check_branch(branch: str | None, user: str | None = None) -> None:
	allowed = user_branches(user)
	if allowed is not None and branch and branch not in allowed:
		frappe.throw(_("You manage {0} only.").format(", ".join(allowed)), frappe.PermissionError)


def visible_branches(user: str | None = None) -> list[str]:
	allowed = user_branches(user)
	every = frappe.get_all("Branch", pluck="name", order_by="name asc")
	return every if allowed is None else [b for b in every if b in allowed]


def setup_branches() -> None:
	"""One branch so far: its tills, zones and drivers belong to it."""
	if not frappe.get_meta("POS Profile").has_field("xpos_branch"):
		return
	branches = frappe.get_all("Branch", pluck="name")
	if len(branches) != 1:
		return
	only = branches[0]
	for name in frappe.get_all("POS Profile", filters={"xpos_branch": ["is", "not set"]}, pluck="name"):
		frappe.db.set_value("POS Profile", name, "xpos_branch", only, update_modified=False)


def branch_cost_center(doc, method=None):
	"""A sale from a branch's till books its sales and cost of goods to that branch's cost
	center, so each branch's profit is right (items otherwise fall back to the company's main one)."""
	if not doc.get("pos_profile") or not profile_branch(doc.pos_profile):
		return
	cc = frappe.db.get_value("POS Profile", doc.pos_profile, "cost_center")
	if not cc:
		return
	doc.cost_center = cc
	for row in doc.get("items") or []:
		row.cost_center = cc
	for row in doc.get("taxes") or []:  # the delivery fee too
		row.cost_center = cc


def allow_short_stock_for_sales():
	"""A sale made at the till is already served: a shortage in the store (a recipe material not
	received yet, a count off) must never stop it from being recorded - an offline sale would
	otherwise be lost. While ``frappe.flags.xpos_sale`` is set, ERPNext lets the stock go below
	zero; the shortage then shows on the dashboard until the store is corrected."""
	from erpnext.stock import stock_ledger

	if getattr(stock_ledger.is_negative_stock_allowed, "_xpos", False):
		return
	original = stock_ledger.is_negative_stock_allowed

	def is_negative_stock_allowed(*, item_code=None):
		if frappe.flags.get("xpos_sale"):
			return True
		return original(item_code=item_code)

	is_negative_stock_allowed._xpos = True
	stock_ledger.is_negative_stock_allowed = is_negative_stock_allowed


def till_sale_before_submit(doc, method=None):
	"""Every till sale (paid at the counter, settled with a driver, a table bill...) is recorded
	even when a recipe material is short in the store."""
	if doc.get("is_pos") and doc.get("pos_profile") and not doc.get("is_return"):
		allow_short_stock_for_sales()
		frappe.flags.xpos_sale = True


def till_sale_after_submit(doc, method=None):
	frappe.flags.xpos_sale = False


# Fields that only hold a default (usually the main store / main cost centre), never which branch
# a record belongs to, must not lock a cashier kept to their branch's warehouse and cost centre out
# of the record: ERPNext asks "may this user read it?" in many steps (the Company in accounting,
# an order whose delivery charge sits on the main cost centre...). The fields that say whose record
# it is (an order's own cost centre, warehouse, till, branch) stay as they are.
COMPANY_LINKS_FREE = ("Warehouse", "Cost Center", "Branch", "POS Profile")
DEFAULT_LINKS_FREE = {
	"Sales Taxes and Charges": ("cost_center",),
	"Sales Invoice": ("write_off_cost_center", "loyalty_redemption_cost_center"),
	"POS Profile": ("write_off_cost_center",),
	"Item Default": ("selling_cost_center",),
	"Delivery Charges": ("cost_center",),
	"Employee": ("payroll_cost_center",),
}


def free_company_defaults():
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	wanted = {"Company": [f.fieldname for f in frappe.get_meta("Company").fields if f.fieldtype == "Link" and f.options in COMPANY_LINKS_FREE]}
	wanted.update({dt: list(fields) for dt, fields in DEFAULT_LINKS_FREE.items()})
	for dt, fields in wanted.items():
		if not frappe.db.exists("DocType", dt):
			continue
		meta = frappe.get_meta(dt)
		for name in fields:
			f = meta.get_field(name)
			if f and f.fieldtype == "Link" and not f.ignore_user_permissions:
				make_property_setter(dt, name, "ignore_user_permissions", 1, "Check", validate_fields_for_doctype=False)
		frappe.clear_cache(doctype=dt)
