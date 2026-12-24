# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""What a cashier may see of the invoices on a branch's tills (set on the branch by the owner).

Each rule has its own switch: only the last N invoices, invoices disappear after M minutes,
customer copies (the full receipt again) limited per shift, and no reports on the cashier. The
owner, managers and anyone whose job includes "Sees all invoices on the cashier" are not held to
them; a branch manager (or the owner) can open all the invoices for a cashier on the spot.

The server holds the line: lists, invoice details, reprints and reports are checked here, not
only hidden on the screen.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, now_datetime

FREE_ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner"}
INVOICE_DOCTYPES = ("Sales Invoice", "POS Invoice")
# Generic list calls a cashier could use to read every invoice.
LIST_METHODS = {
	"frappe.client.get_list",
	"frappe.client.get_count",
	"frappe.desk.reportview.get",
	"frappe.desk.reportview.get_list",
	"frappe.desk.reportview.get_count",
	"frappe.desk.reportview.export_query",
}
REPORT_METHODS = ("frappe.desk.query_report.", "xpos.api.reports.")
UNLOCK_SECONDS = 2 * 3600


def actor() -> str:
	"""The person at the till: on the desktop program the signed-in cashier (the request itself is
	made with the computer's key)."""
	from xpos.xpos_restaurant.devices import DESKTOP_ID_HEADER, _header

	if _header(DESKTOP_ID_HEADER) and _header("Authorization"):
		acting = _header("X-XPOS-Acting-User")
		if acting and frappe.db.exists("User", acting):
			return acting
	return frappe.session.user


def _tills(user: str) -> list[str]:
	return frappe.get_all("POS Profile User", filters={"user": user, "parenttype": "POS Profile"}, pluck="parent", ignore_permissions=True)


def is_free(user: str) -> bool:
	if user in ("Administrator", "Guest"):
		return user == "Administrator"
	if FREE_ROLES & set(frappe.get_roles(user)):
		return True
	from xpos.xpos_restaurant.access import job_of

	job = job_of(user)
	return bool(job and job["areas"].get("all_invoices", "none") != "none")


def branch_rules(branch: str | None) -> dict | None:
	if not branch or not frappe.get_meta("Branch").has_field("xpos_inv_last_on"):
		return None
	b = frappe.db.get_value(
		"Branch",
		branch,
		["xpos_inv_last_on", "xpos_inv_last_n", "xpos_inv_hide_on", "xpos_inv_hide_minutes", "xpos_inv_copies_on", "xpos_inv_copies", "xpos_inv_no_reports"],
		as_dict=True,
	)
	if not b:
		return None
	rules = {
		"branch": branch,
		"last_n": max(1, cint(b.xpos_inv_last_n) or 5) if cint(b.xpos_inv_last_on) else 0,
		"hide_minutes": max(1, cint(b.xpos_inv_hide_minutes) or 30) if cint(b.xpos_inv_hide_on) else 0,
		"copies": max(0, cint(b.xpos_inv_copies)) if cint(b.xpos_inv_copies_on) else -1,
		"no_reports": cint(b.xpos_inv_no_reports),
	}
	if not (rules["last_n"] or rules["hide_minutes"] or rules["copies"] >= 0 or rules["no_reports"]):
		return None
	return rules


def rules_for(user: str | None = None, pos_profile: str | None = None) -> dict | None:
	"""The rules this cashier works under on this till (None: none apply)."""
	user = user or actor()
	cache = getattr(frappe.local, "xpos_cashier_rules", None)
	if cache is None:
		cache = frappe.local.xpos_cashier_rules = {}
	key = (user, pos_profile)
	if key in cache:
		return cache[key]
	rules = None
	if not is_free(user):
		tills = [pos_profile] if pos_profile else _tills(user)
		for till in tills:
			r = branch_rules(frappe.db.get_value("POS Profile", till, "xpos_branch"))
			if r:
				rules = {**r, "pos_profile": till}
				break
	cache[key] = rules
	return rules


def _unlock_key(user: str, pos_profile: str) -> str:
	return f"xpos_inv_unlock:{user}:{pos_profile}"


def unlocked(user: str, pos_profile: str | None) -> bool:
	return bool(pos_profile and frappe.cache.get_value(_unlock_key(user, pos_profile)))


def visible_invoices(user: str, pos_profile: str | None = None) -> list[str] | None:
	"""The invoices the cashier may see (None: all of them)."""
	rules = rules_for(user, pos_profile)
	if not rules or not (rules["last_n"] or rules["hide_minutes"]):
		return None
	till = pos_profile or rules["pos_profile"]
	if unlocked(user, till):
		return None
	tills = [till] if pos_profile else [t for t in _tills(user) if frappe.db.get_value("POS Profile", t, "xpos_branch") == rules["branch"]]
	names: list[tuple] = []
	for dt in INVOICE_DOCTYPES:
		if not frappe.db.exists("DocType", dt):
			continue
		filters = {"docstatus": 1, "pos_profile": ["in", tills or [""]]}
		if dt == "Sales Invoice":
			filters["is_pos"] = 1
		if rules["hide_minutes"]:
			filters["creation"] = [">=", add_to_date(now_datetime(), minutes=-rules["hide_minutes"])]
		names += frappe.get_all(dt, filters=filters, fields=["name", "creation"], order_by="creation desc", limit=rules["last_n"] or 200, as_list=True, ignore_permissions=True)
	names.sort(key=lambda r: r[1], reverse=True)
	return [n for n, _c in names[: (rules["last_n"] or 200)]]


def _method() -> str:
	request = getattr(frappe.local, "request", None)
	path = getattr(request, "path", "") if request else ""
	if path.startswith("/api/method/"):
		return path[len("/api/method/") :].strip("/")
	return frappe.form_dict.get("cmd") or ""


def invoice_condition(user=None, doctype=None) -> str:
	"""permission_query_conditions: a cashier's generic invoice lists show only what the branch allows."""
	if _method() not in LIST_METHODS:
		return ""
	who = actor()
	names = visible_invoices(who)
	if names is None:
		return ""
	table = f"`tab{doctype or 'Sales Invoice'}`"
	if not names:
		return f"{table}.name = ''"
	return f"{table}.name in ({', '.join(frappe.db.escape(n) for n in names)})"


def sales_invoice_condition(user=None):
	return invoice_condition(user, "Sales Invoice")


def pos_invoice_condition(user=None):
	return invoice_condition(user, "POS Invoice")


def enforce(*args, **kwargs):
	"""before_request: no reports for a cashier whose branch turned them off, and no details of an
	invoice the cashier may not see."""
	try:
		user = frappe.session.user
	except Exception:
		return
	if not user or user == "Guest" or not getattr(frappe.local, "request", None):
		return
	method = _method()
	if not method or not (method.startswith(REPORT_METHODS) or method == "xpos.api.invoices.get_invoice_details"):
		return
	who = actor()
	rules = rules_for(who)
	if not rules:
		return
	if method.startswith(REPORT_METHODS) and rules["no_reports"]:
		frappe.throw(_("Reports are closed on the cashier for this branch."), frappe.PermissionError)
	if method == "xpos.api.invoices.get_invoice_details":
		name = frappe.form_dict.get("invoice_name") or frappe.form_dict.get("name")
		names = visible_invoices(who)
		if names is not None and name and name not in names:
			frappe.throw(_("This invoice is not shown on the cashier any more."), frappe.PermissionError)


def copy_grant_key(user: str, invoice: str) -> str:
	return f"xpos_copy_grant:{user}:{invoice}"


def check_reprint(doc) -> None:
	"""before_print (with the reprint right check): a cashier held to customer-copy limits reprints
	only through "Customer copy", which counts it."""
	if not cint(doc.get("is_pos")) or cint(doc.get("print_count")) < 1 or not doc.get("pos_profile"):
		return
	who = actor()
	rules = rules_for(who, doc.pos_profile)
	if not rules or rules["copies"] < 0 or unlocked(who, doc.pos_profile):
		return
	if not frappe.cache.get_value(copy_grant_key(who, doc.name)):
		frappe.throw(_("Use \"Customer copy\" to print this invoice again."), frappe.PermissionError)
	# One copy, one print.
	frappe.cache.delete_value(copy_grant_key(who, doc.name))
