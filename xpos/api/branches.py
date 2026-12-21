# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""The Branches screen: every branch at a glance, and a new branch in one step (its warehouse,
cost center and till, copied from an existing till)."""

import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate

from xpos.xpos_restaurant.branches import user_branches, visible_branches

MANAGER_ROLES = {"System Manager", "Restaurant Manager"}


def _guard(general: bool = False) -> None:
	"""general: the owner's (and admin's) decisions — new branches, managers' branches, profit."""
	from xpos.xpos_restaurant.owner import is_owner

	if not MANAGER_ROLES & set(frappe.get_roles()):
		frappe.throw(_("Only a manager can see branches."), frappe.PermissionError)
	if general and not is_owner():
		frappe.throw(_("Only the owner can do this."), frappe.PermissionError)


@frappe.whitelist()
def get_overview() -> dict:
	_guard()
	today = nowdate()
	out = []
	for b in visible_branches():
		profiles = frappe.get_all(
			"POS Profile",
			filters={"xpos_branch": b, "disabled": 0},
			fields=["name", "warehouse", "cost_center", "company"],
		)
		names = [p.name for p in profiles]
		sales = 0.0
		if names:
			sales = flt(
				frappe.db.sql(
					"""select coalesce(sum(grand_total), 0) from `tabSales Invoice`
					where docstatus = 1 and posting_date = %s and pos_profile in %s""",
					(today, tuple(names)),
				)[0][0]
			)
		open_shifts = frappe.db.count("POS Opening Shift", {"pos_profile": ["in", names or [""]], "status": "Open", "docstatus": 1})
		place = frappe.db.get_value("Branch", b, ["xpos_lat", "xpos_radius", "xpos_phone", "xpos_address"], as_dict=True) or {}
		out.append(
			{
				"branch": b,
				"phone": place.get("xpos_phone") or "",
				"code": _branch_code(b),
				"address": place.get("xpos_address") or "",
				"tills": [
					{
						"name": p.name,
						"warehouse": p.warehouse,
						"cost_center": p.cost_center,
						"cashiers": frappe.db.count("POS Profile User", {"parent": p.name}),
					}
					for p in profiles
				],
				"sales_today": sales,
				"open_shifts": open_shifts,
				"staff": frappe.db.count("Employee", {"branch": b, "status": "Active"}),
				"zones": frappe.db.count("Delivery Charges", {"xpos_branch": b, "disabled": 0}),
				"drivers": frappe.db.count("Delivery Driver", {"branch": b, "active": 1}),
				"has_place": bool(place.get("xpos_lat")),
			}
		)
	unassigned = frappe.get_all("POS Profile", filters={"disabled": 0, "xpos_branch": ["is", "not set"]}, pluck="name")
	return {
		"branches": out,
		"general": _is_owner(),
		"profiles": frappe.get_all("POS Profile", filters={"disabled": 0}, pluck="name", order_by="creation asc"),
		"unassigned": unassigned,
		"currency": frappe.get_cached_value("Company", frappe.defaults.get_global_default("company"), "default_currency")
		if frappe.defaults.get_global_default("company")
		else "",
	}


def _is_owner() -> bool:
	from xpos.xpos_restaurant.owner import is_owner

	return is_owner()


def _root(doctype: str, company: str) -> str:
	return frappe.db.get_value(doctype, {"company": company, "is_group": 1, "parent_" + frappe.scrub(doctype): ["in", ["", None]]}, "name") or frappe.db.get_value(
		doctype, {"company": company, "is_group": 1}, "name", order_by="lft asc"
	)


@frappe.whitelist(methods=["POST"])
def create_branch(branch: str, copy_from: str) -> dict:
	"""A new branch: Branch, its own warehouse and cost center (profit per branch), and a till
	copied from an existing one (same menu, payments and printers). Cashiers are added after."""
	_guard(general=True)
	branch = (branch or "").strip()
	if not branch:
		frappe.throw(_("Write the branch name."))
	if not frappe.db.exists("POS Profile", copy_from):
		frappe.throw(_("Choose the till to copy."))
	source = frappe.get_doc("POS Profile", copy_from)
	company = source.company
	abbr = frappe.get_cached_value("Company", company, "abbr")

	if not frappe.db.exists("Branch", branch):
		frappe.get_doc({"doctype": "Branch", "branch": branch}).insert(ignore_permissions=True)

	warehouse = frappe.db.get_value("Warehouse", {"warehouse_name": branch, "company": company}, "name")
	if not warehouse:
		parent = frappe.db.get_value("Warehouse", source.warehouse, "parent_warehouse") or _root("Warehouse", company)
		warehouse = (
			frappe.get_doc(
				{"doctype": "Warehouse", "warehouse_name": branch, "company": company, "parent_warehouse": parent}
			)
			.insert(ignore_permissions=True)
			.name
		)

	cost_center = frappe.db.get_value("Cost Center", {"cost_center_name": branch, "company": company}, "name")
	if not cost_center:
		parent = _root("Cost Center", company)
		cost_center = (
			frappe.get_doc(
				{"doctype": "Cost Center", "cost_center_name": branch, "company": company, "parent_cost_center": parent, "is_group": 0}
			)
			.insert(ignore_permissions=True)
			.name
		)

	name = f"{branch} - {abbr}"
	if frappe.db.exists("POS Profile", name):
		frappe.throw(_("A till for {0} already exists.").format(branch))
	till = frappe.copy_doc(source)
	till.warehouse = warehouse
	till.cost_center = cost_center
	till.write_off_cost_center = cost_center
	till.xpos_branch = branch
	till.disabled = 0
	# Online orders are saved by the order user: keep them; cashiers are added per branch.
	order_user = frappe.db.get_single_value("XPOS WhatsApp Settings", "order_user") if frappe.db.exists("DocType", "XPOS WhatsApp Settings") else None
	till.set("applicable_for_users", [r for r in till.get("applicable_for_users") or [] if r.user in (order_user, "Administrator")])
	till.flags.ignore_permissions = True
	till.insert(set_name=name)

	# The first branch gets its own cost center too, so profit is split from day one.
	if not source.get("xpos_branch"):
		frappe.db.set_value("POS Profile", source.name, "xpos_branch", _first_branch_for(source.name, exclude=branch))
	return {"branch": branch, "till": till.name, "warehouse": warehouse, "cost_center": cost_center}


def _first_branch_for(profile: str, exclude: str) -> str | None:
	others = [b for b in frappe.get_all("Branch", pluck="name", order_by="creation asc") if b != exclude]
	return others[0] if others else None


@frappe.whitelist(methods=["POST"])
def set_branch_contact(branch: str, phone: str | None = None, address: str | None = None, code: str | None = None) -> dict:
	"""The phone and address this branch prints on its receipts, and its code (owner)."""
	_guard()
	from xpos.xpos_restaurant.branches import check_branch

	check_branch(branch)
	values = {"xpos_phone": (phone or "").strip(), "xpos_address": (address or "").strip()}
	code = "".join(c for c in (code or "").upper() if c.isalnum())[:8]
	if code and code != _branch_code(branch):
		from xpos.xpos_restaurant.owner import is_owner

		if not is_owner():
			frappe.throw(_("Only the owner changes the branch code."), frappe.PermissionError)
		if frappe.db.exists("Branch", {"xpos_code": code, "name": ["!=", branch]}):
			frappe.throw(_("Another branch has the code {0}.").format(code))
		values["xpos_code"] = code
	frappe.db.set_value("Branch", branch, values)
	return {"ok": True}


def _branch_code(branch: str) -> str:
	from xpos.xpos_restaurant.devices import branch_code

	return branch_code(branch)


@frappe.whitelist(methods=["POST"])
def set_till_branch(pos_profile: str, branch: str) -> dict:
	_guard(general=True)
	if not frappe.db.exists("Branch", branch):
		frappe.throw(_("Choose the branch."))
	frappe.db.set_value("POS Profile", pos_profile, "xpos_branch", branch)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def split_profit(pos_profile: str) -> dict:
	"""Give a till's branch its own cost center (profit per branch) if it still uses the company one."""
	_guard(general=True)
	p = frappe.get_doc("POS Profile", pos_profile)
	if not p.xpos_branch:
		frappe.throw(_("Choose the till's branch first."))
	cc = frappe.db.get_value("Cost Center", {"cost_center_name": p.xpos_branch, "company": p.company}, "name")
	if not cc:
		cc = (
			frappe.get_doc(
				{
					"doctype": "Cost Center",
					"cost_center_name": p.xpos_branch,
					"company": p.company,
					"parent_cost_center": _root("Cost Center", p.company),
					"is_group": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	frappe.db.set_value("POS Profile", p.name, {"cost_center": cc, "write_off_cost_center": cc})
	return {"cost_center": cc}


@frappe.whitelist()
def get_branch_managers() -> list[dict]:
	"""Managers and the branches they are limited to (empty = every branch)."""
	_guard(general=True)
	users = frappe.get_all(
		"Has Role", filters={"role": "Restaurant Manager", "parenttype": "User"}, pluck="parent", distinct=True
	)
	out = []
	for u in users:
		if u in ("Administrator",) or not cint(frappe.db.get_value("User", u, "enabled")):
			continue
		if {"Restaurant Owner", "System Manager"} & set(frappe.get_roles(u)):
			continue  # the owner and the admin see every branch
		out.append(
			{
				"user": u,
				"full_name": frappe.db.get_value("User", u, "full_name") or u,
				"branches": frappe.get_all(
					"User Permission", filters={"user": u, "allow": "Branch"}, pluck="for_value"
				),
			}
		)
	return out


@frappe.whitelist(methods=["POST"])
def set_manager_branches(user: str, branches) -> dict:
	"""Limit a manager to some branches (none = general manager, every branch). Their tills,
	warehouses and cost centers follow, so ERPNext screens show their branch only."""
	_guard(general=True)
	branches = frappe.parse_json(branches) if isinstance(branches, str) else (branches or [])
	if "Restaurant Manager" not in frappe.get_roles(user):
		frappe.throw(_("{0} is not a manager.").format(user))
	return apply_branch_permissions(user, branches)


def apply_branch_permissions(user: str, branches: list[str]) -> dict:
	"""Limit a user (manager or a job) to some branches; none = every branch."""
	for b in branches:
		if not frappe.db.exists("Branch", b):
			frappe.throw(_("Choose the branch."))
	# Start clean: remove what we set before.
	for dt in ("Branch", "POS Profile", "Warehouse", "Cost Center"):
		for name in frappe.get_all("User Permission", filters={"user": user, "allow": dt}, pluck="name"):
			frappe.delete_doc("User Permission", name, ignore_permissions=True)
	if branches:
		profiles = frappe.get_all("POS Profile", filters={"xpos_branch": ["in", branches]}, fields=["name", "warehouse", "cost_center"])
		values = {"Branch": set(branches), "POS Profile": set(), "Warehouse": set(), "Cost Center": set()}
		for p in profiles:
			values["POS Profile"].add(p.name)
			if p.warehouse:
				values["Warehouse"].add(p.warehouse)
			if p.cost_center:
				values["Cost Center"].add(p.cost_center)
		for dt, names in values.items():
			for n in names:
				frappe.get_doc(
					{"doctype": "User Permission", "user": user, "allow": dt, "for_value": n, "apply_to_all_doctypes": 1}
				).insert(ignore_permissions=True)
	frappe.clear_cache(user=user)
	return {"ok": True}


# ------------------------------------------------------------------ open shifts (owner's view)


@frappe.whitelist()
def get_open_shifts() -> list[dict]:
	"""Every open till shift the user may see (a branch manager: their branches), with its sales."""
	_guard()
	from xpos.xpos_restaurant.branches import profile_branch

	mine = user_branches()
	rows = frappe.get_all(
		"POS Opening Shift",
		filters={"status": "Open", "docstatus": 1},
		fields=["name", "pos_profile", "user", "period_start_date"],
		order_by="period_start_date asc",
	)
	out = []
	for r in rows:
		r.branch = profile_branch(r.pos_profile) or ""
		if mine is not None and r.branch not in mine:
			continue
		r.user_name = frappe.db.get_value("User", r.user, "full_name") or r.user
		sales = frappe.db.sql(
			"""SELECT COUNT(*), COALESCE(SUM(grand_total), 0) FROM `tabSales Invoice`
			WHERE docstatus = 1 AND pos_opening_shift = %s""",
			r.name,
		)[0]
		r.invoices, r.total = cint(sales[0]), flt(sales[1])
		r.device = frappe.db.get_value("POS Opening Shift", r.name, "xpos_device") if frappe.get_meta(
			"POS Opening Shift"
		).has_field("xpos_device") else ""
		if not r.device and frappe.get_meta("Sales Invoice").has_field("xpos_receipt_no"):
			# Older shifts: the computer shows in the receipt numbers of its sales (POS02-15).
			no = frappe.db.get_value(
				"Sales Invoice", {"pos_opening_shift": r.name, "xpos_receipt_no": ["like", "POS%"]}, "xpos_receipt_no"
			)
			r.device = str(no).rsplit("-", 1)[0] if no else ""
		r.period_start_date = str(r.period_start_date)
		out.append(r)
	return out


@frappe.whitelist(methods=["POST"])
def force_close_shift(name: str) -> dict:
	"""Close a till's shift from the web (owner/admin): e.g. a shift left open on a computer that
	is off or gone. Nothing is counted, so the drawer is taken as what the sales say it should be."""
	_guard(general=True)
	from xpos.api.shifts import CLOSING_INVOICE_FIELDS, close_shift, get_shift_expected_amounts, get_shift_invoices
	from xpos.api.utilities import get_invoice_type

	opening = frappe.get_doc("POS Opening Shift", name)
	if opening.status != "Open":
		frappe.throw(_("This shift is already closed."))
	doctype = get_invoice_type()
	invoices = get_shift_invoices(opening, doctype, CLOSING_INVOICE_FIELDS)
	expected = get_shift_expected_amounts(opening, doctype, invoices)
	modes = {d.mode_of_payment for d in opening.balance_details} | set(expected)
	details = [
		{"mode_of_payment": m, "closing_amount": flt((expected.get(m) or {}).get("amount", 0))} for m in modes
	]
	frappe.flags.xpos_force_close = True
	try:
		result = close_shift(name, details)
	finally:
		frappe.flags.xpos_force_close = False
	opening.add_comment(
		"Comment", _("Closed from the web by {0} without a drawer count.").format(frappe.session.user)
	)
	return {"name": result.get("name")}
