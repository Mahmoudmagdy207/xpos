# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""The cashier's invoices screen under the branch's rules (see xpos_restaurant/cashier_rules.py):
the last invoices only, a customer copy that counts, and a manager who opens all the invoices."""

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, getdate, now_datetime, nowdate

from xpos.api.profiles import user_may_use_profile
from xpos.xpos_restaurant.cashier_rules import (
	UNLOCK_SECONDS,
	_unlock_key,
	actor,
	copy_grant_key,
	rules_for,
	unlocked,
	visible_invoices,
)


def _till(pos_profile: str) -> str:
	if not pos_profile or not frappe.db.exists("POS Profile", pos_profile):
		frappe.throw(_("Invalid POS Profile"))
	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	return pos_profile


def _shift(user: str, pos_profile: str) -> str | None:
	return frappe.db.get_value(
		"POS Opening Shift", {"pos_profile": pos_profile, "user": user, "status": "Open", "docstatus": 1}, "name", order_by="creation desc"
	)


def _copies_used(user: str, pos_profile: str) -> int:
	shift = _shift(user, pos_profile)
	filters = {"kind": "Customer copy", "user": user, "pos_profile": pos_profile}
	if shift:
		filters["opening_shift"] = shift
	else:
		filters["at"] = [">=", f"{nowdate()} 00:00:00"]
	return frappe.db.count("XPOS Print Log", filters)


def _log(kind: str, user: str, pos_profile: str, invoice: str = "", manager: str = "", at=None, offline: int = 0, shift: str | None = None, details: str = ""):
	frappe.get_doc(
		{
			"doctype": "XPOS Print Log",
			"kind": kind,
			"user": user,
			"pos_profile": pos_profile,
			"branch": frappe.db.get_value("POS Profile", pos_profile, "xpos_branch"),
			"invoice": (invoice or "")[:140],
			"opening_shift": shift if shift is not None else _shift(user, pos_profile),
			"manager": manager or None,
			"at": at or now_datetime(),
			"offline": offline,
			"details": (details or "")[:2000] or None,
		}
	).insert(ignore_permissions=True)


@frappe.whitelist()
def get_rules(pos_profile: str) -> dict:
	"""What applies to this cashier on this till (kept by the desktop program for offline)."""
	_till(pos_profile)
	who = actor()
	rules = rules_for(who, pos_profile)
	if not rules:
		return {"restricted": 0}
	return {
		"restricted": 1,
		"last_n": rules["last_n"],
		"hide_minutes": rules["hide_minutes"],
		"copies": rules["copies"],
		"copies_used": _copies_used(who, pos_profile) if rules["copies"] >= 0 else 0,
		"no_reports": rules["no_reports"],
		"limits_list": 1 if (rules["last_n"] or rules["hide_minutes"]) else 0,
		"unlocked": 1 if unlocked(who, pos_profile) else 0,
	}


@frappe.whitelist()
def recent(pos_profile: str, opening_shift: str | None = None) -> list[dict]:
	"""The invoices the cashier may see, without amounts (of the open shift, when given)."""
	_till(pos_profile)
	who = actor()
	names = visible_invoices(who, pos_profile)
	if opening_shift and names:
		names = [n for n in names if _shift_of(n) == opening_shift]
	if names is None:
		if not rules_for(who, pos_profile):
			return []
		# Held only to copies / reports: today's invoices of the till, still without amounts.
		names = []
		for dt in ("Sales Invoice", "POS Invoice"):
			if frappe.db.exists("DocType", dt):
				f = {"docstatus": 1, "pos_profile": pos_profile}
				if opening_shift and frappe.get_meta(dt).has_field("pos_opening_shift"):
					f["pos_opening_shift"] = opening_shift
				else:
					f["posting_date"] = nowdate()
				names += frappe.get_all(dt, filters=f, pluck="name", order_by="creation desc", limit=50, ignore_permissions=True)
	out = []
	for name in names:
		dt = "Sales Invoice" if frappe.db.exists("Sales Invoice", name) else "POS Invoice"
		meta = frappe.get_meta(dt)
		fields = ["name", "customer_name", "posting_date", "posting_time", "is_return", "creation"]
		fields += [f for f in ("xpos_order_type", "xpos_table", "xpos_device") if meta.has_field(f)]
		row = frappe.db.get_value(dt, name, fields, as_dict=True)
		if row:
			row["posting_time"] = str(row.posting_time or "")[:5]
			row["doctype"] = dt
			out.append(row)
	return out


def _shift_of(invoice: str) -> str:
	for dt in ("Sales Invoice", "POS Invoice"):
		if frappe.db.exists("DocType", dt) and frappe.get_meta(dt).has_field("pos_opening_shift"):
			v = frappe.db.get_value(dt, invoice, "pos_opening_shift")
			if v:
				return v
	return ""


def _may_see(who: str, pos_profile: str, invoice: str) -> str:
	"""The invoice's doctype, if this cashier may see it on this till."""
	dt = "Sales Invoice" if frappe.db.exists("Sales Invoice", invoice) else "POS Invoice" if frappe.db.exists("POS Invoice", invoice) else None
	till = frappe.db.get_value(dt, invoice, "pos_profile") if dt else None
	if not dt or not till:
		frappe.throw(_("Invoice not found"))
	if till != pos_profile:
		# Another till of the same branch: only once the branch manager opened all the invoices.
		from xpos.xpos_restaurant.cashier_rules import is_free

		same_branch = frappe.db.get_value("POS Profile", till, "xpos_branch") == frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
		if not (same_branch and (unlocked(who, pos_profile) or is_free(who))):
			frappe.throw(_("Invoice not found"))
	names = visible_invoices(who, pos_profile)
	if names is not None and invoice not in names:
		frappe.throw(_("This invoice is not shown on the cashier any more."), frappe.PermissionError)
	return dt


@frappe.whitelist()
def order_items(pos_profile: str, invoice: str) -> dict:
	"""For "Print the order": the items and quantities, no prices."""
	_till(pos_profile)
	dt = _may_see(actor(), pos_profile, invoice)
	doc = frappe.get_doc(dt, invoice)
	return {
		"name": doc.name,
		"customer_name": doc.customer_name,
		"order_type": doc.get("xpos_order_type") or "",
		"table": doc.get("xpos_table") or "",
		"items": [
			{"item_code": r.item_code, "item_name": r.item_name, "item_group": r.item_group, "qty": r.qty, "notes": r.get("pos_notes") or ""}
			for r in doc.items
		],
		"order_no": doc.name,
		"notes": doc.get("pos_notes") or "",
	}


@frappe.whitelist()
def receipt_data(pos_profile: str, invoice: str) -> dict:
	"""The receipt of a sale, to print it again on the cashier's own printer (customer copy)."""
	_till(pos_profile)
	dt = _may_see(actor(), pos_profile, invoice)
	doc = frappe.get_doc(dt, invoice)
	items = []
	for r in doc.items:
		items.append(
			{
				"item_code": r.item_code,
				"item_name": r.item_name,
				"qty": r.qty,
				"rate": r.rate,
				"amount": r.amount,
				"uom": r.uom,
				"discount_percentage": r.get("discount_percentage") or 0,
				"discount_amount": round((r.get("discount_amount") or 0) * (r.qty or 0), 2),
				"price_list_rate": r.get("price_list_rate") or r.rate,
				"pos_notes": r.get("pos_notes") or "",
			}
		)
	taxes = [
		{"description": t.description, "rate": t.rate, "amount": t.tax_amount, "included_in_print_rate": bool(t.get("included_in_print_rate"))}
		for t in doc.get("taxes") or []
	]
	payments = [{"mode_of_payment": p.mode_of_payment, "amount": p.amount} for p in doc.get("payments") or [] if p.amount]
	return {
		"name": doc.name,
		"posting_date": str(doc.posting_date),
		"posting_time": str(doc.posting_time or "")[:8],
		"is_return": bool(doc.is_return),
		"cashier": frappe.db.get_value("User", doc.owner, "full_name") or doc.owner,
		"customer_name": doc.customer_name,
		"items": items,
		"taxes": taxes,
		"payments": payments,
		"subtotal": doc.total,
		"total_discount": round((doc.get("discount_amount") or 0) + sum(i["discount_amount"] for i in items), 2),
		"net_total": doc.net_total,
		"grand_total": doc.rounded_total or doc.grand_total,
		"total_qty": doc.total_qty,
		"change": doc.get("change_amount") or 0,
		"currency": doc.currency,
		"notes": doc.get("pos_notes") or "",
		"xpos_copy": True,
	}


@frappe.whitelist()
def all_invoices(pos_profile: str, day: str | None = None, search: str | None = None) -> list[dict]:
	"""After the branch manager / owner opened them: the branch's invoices of a day, every till,
	with their amounts."""
	from xpos.xpos_restaurant.cashier_rules import is_free

	_till(pos_profile)
	who = actor()
	if not (unlocked(who, pos_profile) or is_free(who)):
		frappe.throw(_("Ask the branch manager to open the invoices."), frappe.PermissionError)
	branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
	tills = frappe.get_all("POS Profile", filters={"xpos_branch": branch}, pluck="name") if branch else [pos_profile]
	out = []
	for dt in ("Sales Invoice", "POS Invoice"):
		if not frappe.db.exists("DocType", dt):
			continue
		meta = frappe.get_meta(dt)
		filters = {"docstatus": 1, "pos_profile": ["in", tills or [pos_profile]], "posting_date": day or nowdate()}
		if dt == "Sales Invoice":
			filters["is_pos"] = 1
		or_filters = None
		if search:
			or_filters = {"name": ["like", f"%{search}%"], "customer_name": ["like", f"%{search}%"]}
		fields = ["name", "customer_name", "posting_date", "posting_time", "grand_total", "is_return", "pos_profile", "creation", "owner"]
		fields += [f for f in ("xpos_order_type", "xpos_table", "xpos_device") if meta.has_field(f)]
		out += frappe.get_all(dt, filters=filters, or_filters=or_filters, fields=fields, order_by="creation desc", limit_page_length=300, ignore_permissions=True)
	out.sort(key=lambda r: str(r.creation), reverse=True)
	for r in out:
		r["posting_time"] = str(r.posting_time or "")[:5]
		r["creation"] = str(r.creation)
	return out


@frappe.whitelist(methods=["POST"])
def customer_copy(pos_profile: str, invoice: str) -> dict:
	"""The full receipt again, marked as a customer copy: recorded, and counted against the
	branch's copies per shift."""
	_till(pos_profile)
	who = actor()
	dt = _may_see(who, pos_profile, invoice)
	rules = rules_for(who, pos_profile)
	left = -1
	if rules and rules["copies"] >= 0 and not unlocked(who, pos_profile):
		used = _copies_used(who, pos_profile)
		if used >= rules["copies"]:
			frappe.throw(_("No customer copies left in this shift. Ask the branch manager."), frappe.PermissionError)
		left = rules["copies"] - used - 1
	_log("Customer copy", who, pos_profile, invoice)
	# The paper says "Customer copy" (the receipt shows it once the invoice has printed).
	if cint(frappe.db.get_value(dt, invoice, "print_count")) < 1:
		frappe.db.set_value(dt, invoice, "print_count", 1, update_modified=False)
	frappe.cache.set_value(copy_grant_key(who, invoice), 1, expires_in_sec=180)
	return {"doctype": dt, "left": left}


@frappe.whitelist(methods=["POST"])
def unlock(pos_profile: str, usr: str, pwd: str) -> dict:
	"""The branch manager (or the owner) types their user and password on the till: this cashier
	sees all of the till's invoices until the screen is closed."""
	from frappe.utils.password import check_password

	from xpos.xpos_restaurant.branches import user_branches

	_till(pos_profile)
	who = actor()
	usr = (usr or "").strip()
	try:
		manager = check_password(usr, pwd)
	except Exception:
		frappe.throw(_("Wrong user or password."), frappe.AuthenticationError)
	roles = set(frappe.get_roles(manager))
	branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
	if not ({"System Manager", "Restaurant Owner"} & roles):
		if "Restaurant Manager" not in roles:
			frappe.throw(_("Only the branch manager or the owner can open the invoices."), frappe.PermissionError)
		allowed = user_branches(manager)
		if allowed is not None and branch not in allowed:
			frappe.throw(_("{0} doesn't manage this branch.").format(manager), frappe.PermissionError)
	frappe.cache.set_value(_unlock_key(who, pos_profile), manager, expires_in_sec=UNLOCK_SECONDS)
	_log("Show all invoices", who, pos_profile, manager=manager)
	return {"ok": 1, "manager": frappe.db.get_value("User", manager, "full_name") or manager, "user": manager}


@frappe.whitelist(methods=["POST"])
def unlock_self(pos_profile: str) -> dict:
	"""The one signed in on the till may open the invoices himself (the owner, or this branch's
	manager): no password asked again, he is already signed in."""
	from xpos.xpos_restaurant.branches import user_branches

	_till(pos_profile)
	who = actor()
	roles = set(frappe.get_roles(who))
	branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
	if who != "Administrator" and not ({"System Manager", "Restaurant Owner"} & roles):
		allowed = user_branches(who) if "Restaurant Manager" in roles else []
		if "Restaurant Manager" not in roles or (allowed is not None and branch not in allowed):
			frappe.throw(_("Only the branch manager or the owner can open the invoices."), frappe.PermissionError)
	frappe.cache.set_value(_unlock_key(who, pos_profile), who, expires_in_sec=UNLOCK_SECONDS)
	_log("Show all invoices", who, pos_profile, manager=who)
	return {"ok": 1, "manager": frappe.db.get_value("User", who, "full_name") or who, "user": who}


@frappe.whitelist()
def get_invoice_unlockers(pos_profile: str) -> list[dict]:
	"""Who may open all the invoices on this till (the same rule as unlock): kept on the cashier
	computer so that without internet it checks the password it already knows for them."""
	from xpos.xpos_restaurant.branches import user_branches

	_till(pos_profile)
	branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
	roles = ["System Manager", "Restaurant Owner", "Restaurant Manager"]
	users = set(frappe.get_all("Has Role", filters={"role": ["in", roles], "parenttype": "User"}, pluck="parent"))
	users.add("Administrator")
	out = []
	for u in sorted(users):
		if u == "Guest" or not frappe.db.get_value("User", u, "enabled"):
			continue
		have = set(frappe.get_roles(u))
		if u != "Administrator" and not ({"System Manager", "Restaurant Owner"} & have):
			if "Restaurant Manager" not in have:
				continue
			allowed = user_branches(u)
			if allowed is not None and branch not in allowed:
				continue
		# What they may do on the till once they opened the invoices (return / free), kept here too.
		from xpos.api.order_returns import powers_of

		out.append({"user": u, "full_name": frappe.db.get_value("User", u, "full_name") or u, "returns": powers_of(u)})
	return out


@frappe.whitelist(methods=["POST"])
def log_offline_unlock(pos_profile: str, manager: str, at: str = "") -> dict:
	"""An opening of all the invoices done without internet, recorded when the connection returns."""
	_till(pos_profile)
	if manager not in {r["user"] for r in get_invoice_unlockers(pos_profile)}:
		frappe.throw(_("Only the branch manager or the owner can open the invoices."), frappe.PermissionError)
	try:
		when = get_datetime(at) if at else None
	except Exception:
		when = None
	_log("Show all invoices", actor(), pos_profile, manager=manager, at=when, offline=1)
	return {"ok": 1}


@frappe.whitelist(methods=["POST"])
def lock(pos_profile: str) -> dict:
	"""The cashier left the invoices screen: back to the branch's rules."""
	frappe.cache.delete_value(_unlock_key(actor(), pos_profile))
	return {"ok": 1}


@frappe.whitelist(methods=["POST"])
def log_offline(pos_profile: str, entries) -> dict:
	"""Copies printed on the desktop program without internet, recorded when it is back."""
	_till(pos_profile)
	who = actor()
	entries = frappe.parse_json(entries) if isinstance(entries, str) else (entries or [])
	n = 0
	for e in entries[:200]:
		try:
			at = get_datetime(e.get("at"))
		except Exception:
			at = now_datetime()
		_log("Customer copy" if e.get("kind") != "Show all invoices" else "Show all invoices", who, pos_profile, e.get("invoice") or "", manager=e.get("manager") or "", at=at, offline=1)
		n += 1
	return {"logged": n}


@frappe.whitelist()
def print_log(branch: str | None = None, from_date: str | None = None, to_date: str | None = None, kind: str | None = None) -> list[dict]:
	"""For the owner: customer copies and invoices opened by a manager; ``kind="Discount"`` the
	discounts given on the cashier (the other kinds without them)."""
	from xpos.api.reports_simple import _branches, _guard

	_guard(False, ["sales_reports", "shift_reports"])
	start = getdate(from_date or nowdate())
	end = getdate(to_date or nowdate())
	rows = frappe.get_all(
		"XPOS Print Log",
		filters={
			"branch": ["in", _branches(branch) or [""]],
			"at": ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]],
			"kind": ["in", ["Discount", "Service removed"]] if kind == "Discount" else ["not in", ["Discount", "Punch by hand", "Service removed"]],
		},
		fields=["kind", "user", "pos_profile", "branch", "invoice", "manager", "at", "offline", "details"],
		order_by="at desc",
		limit_page_length=500,
	)
	names = {}
	for r in rows:
		for f in ("user", "manager"):
			if r.get(f) and r[f] not in names:
				names[r[f]] = frappe.db.get_value("User", r[f], "full_name") or r[f]
		r["user_name"] = names.get(r.user, r.user)
		r["manager_name"] = names.get(r.manager, r.manager or "")
		r["at"] = str(r.at)[:16]
	return rows


BRANCH_FIELDS = ("xpos_inv_last_on", "xpos_inv_last_n", "xpos_inv_hide_on", "xpos_inv_hide_minutes", "xpos_inv_copies_on", "xpos_inv_copies", "xpos_inv_no_reports", "xpos_full_close_report", "xpos_active_own")


@frappe.whitelist()
def get_branch_rules(branch: str) -> dict:
	"""Branches > the branch: what its cashiers see of the invoices."""
	from xpos.api.kitchen_setup import _branch, _manager

	_manager()
	branch = _branch(branch)
	have = [f for f in BRANCH_FIELDS if frappe.get_meta("Branch").has_field(f)]
	v = frappe.db.get_value("Branch", branch, have, as_dict=True) or {}
	from xpos.xpos_restaurant.owner import is_owner

	return {
		"branch": branch,
		"can_edit": is_owner(),
		"last_on": cint(v.get("xpos_inv_last_on")),
		"last_n": cint(v.get("xpos_inv_last_n")) or 5,
		"hide_on": cint(v.get("xpos_inv_hide_on")),
		"hide_minutes": cint(v.get("xpos_inv_hide_minutes")) or 30,
		"copies_on": cint(v.get("xpos_inv_copies_on")),
		"copies": cint(v.get("xpos_inv_copies")) if v.get("xpos_inv_copies") is not None else 2,
		"no_reports": cint(v.get("xpos_inv_no_reports")),
		"full_close": cint(v.get("xpos_full_close_report")),
		"active_own": cint(v.get("xpos_active_own")),
	}


@frappe.whitelist(methods=["POST"])
def save_branch_rules(branch: str, data) -> dict:
	from xpos.api.kitchen_setup import _branch, _owner

	_owner()
	branch = _branch(branch)
	d = frappe._dict(frappe.parse_json(data) if isinstance(data, str) else (data or {}))
	frappe.db.set_value(
		"Branch",
		branch,
		{
			"xpos_inv_last_on": 1 if cint(d.last_on) else 0,
			"xpos_inv_last_n": max(1, cint(d.last_n) or 5),
			"xpos_inv_hide_on": 1 if cint(d.hide_on) else 0,
			"xpos_inv_hide_minutes": max(1, cint(d.hide_minutes) or 30),
			"xpos_inv_copies_on": 1 if cint(d.copies_on) else 0,
			"xpos_inv_copies": max(0, cint(d.copies)),
			"xpos_inv_no_reports": 1 if cint(d.no_reports) else 0,
			"xpos_full_close_report": 1 if cint(d.full_close) else 0,
			**({"xpos_active_own": 1 if cint(d.active_own) else 0} if frappe.get_meta("Branch").has_field("xpos_active_own") else {}),
		},
	)
	# The tills keep it (the desktop program prints the report without internet).
	from xpos.xpos_restaurant.branches import branch_profiles

	for till in branch_profiles(branch):
		if frappe.get_meta("POS Profile").has_field("xpos_full_close_report"):
			frappe.db.set_value("POS Profile", till, "xpos_full_close_report", 1 if cint(d.full_close) else 0)
	return get_branch_rules(branch)
