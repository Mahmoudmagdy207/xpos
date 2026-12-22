"""Money limits of the jobs the owner makes, and the owner's approvals.

When someone in a job records an expense, a supplier invoice or waste above their job's limit, it
isn't refused and it isn't saved: it waits as a Staff Approval. The owner approves (it is saved
then, exactly as it was asked) or refuses it with a reason.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt, now_datetime, nowdate

from xpos.xpos_restaurant.access import job_of, limit

KIND_LABEL = {"expense": "Expense", "purchase": "Supplier invoice", "waste": "Waste"}

# The only calls an approval can make.
METHODS = {
	"xpos.api.cash_simple.add_expense",
	"xpos.api.purchases_simple.save_invoice",
	"xpos.api.stock_simple.waste",
}


def _today_expenses(user: str) -> float:
	return flt(
		frappe.db.sql(
			"""SELECT SUM(jea.debit) FROM `tabJournal Entry` je
			INNER JOIN `tabJournal Entry Account` jea ON jea.parent = je.name
			INNER JOIN `tabAccount` a ON a.name = jea.account
			WHERE je.docstatus = 1 AND je.owner = %s AND je.posting_date = %s AND a.root_type = 'Expense'""",
			(user, nowdate()),
		)[0][0]
	)


def _today_waste(user: str) -> float:
	return flt(
		frappe.db.sql(
			"""SELECT SUM(total_outgoing_value) FROM `tabStock Entry`
			WHERE docstatus = 1 AND owner = %s AND posting_date = %s AND purpose = 'Material Issue'""",
			(user, nowdate()),
		)[0][0]
	)


def _over(kind: str, amount: float) -> str | None:
	"""Why this needs the owner, or None when it is within the job's limits."""
	user = frappe.session.user
	if kind == "expense":
		once, day = limit("expense_once"), limit("expense_day")
		if once and amount > once:
			return _("above the limit of one expense ({0})").format(once)
		if day and _today_expenses(user) + amount > day:
			return _("above the day's expenses limit ({0})").format(day)
	elif kind == "purchase":
		once = limit("purchase_once")
		if once and amount > once:
			return _("above the supplier invoice limit ({0})").format(once)
	elif kind == "waste":
		day = limit("waste_day")
		if day and _today_waste(user) + amount > day:
			return _("above the day's waste limit ({0})").format(day)
	return None


def check(kind: str, amount: float, branch: str | None, method: str, kwargs: dict, details: str) -> dict | None:
	"""Called by the screens before saving. Returns {"pending": ...} when it must wait for the owner."""
	if frappe.flags.xpos_approved or job_of() is None:
		return None
	why = _over(kind, flt(amount))
	if not why:
		return None
	doc = frappe.get_doc(
		{
			"doctype": "Staff Approval",
			"kind": KIND_LABEL[kind],
			"status": "Pending",
			"branch": branch,
			"amount": flt(amount),
			"details": f"{details} — {why}",
			"requested_by": frappe.session.user,
			"data": json.dumps({"method": method, "kwargs": kwargs}, ensure_ascii=False, default=str),
		}
	)
	doc.insert(ignore_permissions=True)
	return {
		"pending": doc.name,
		"message": _("It is {0}, so it was sent to the owner to approve.").format(why),
	}


def _owner():
	from xpos.xpos_restaurant.owner import is_owner

	if not is_owner():
		frappe.throw(_("Only the owner approves."), frappe.PermissionError)


@frappe.whitelist()
def get_approvals(status: str = "Pending") -> dict:
	_owner()
	filters = {} if status == "All" else {"status": status}
	rows = frappe.get_all(
		"Staff Approval",
		filters=filters,
		fields=["name", "kind", "status", "branch", "amount", "details", "requested_by", "decided_by", "decided_on", "result", "reason", "creation"],
		order_by="creation desc",
		limit_page_length=200,
	)
	names = {u.name: u.full_name for u in frappe.get_all("User", filters={"name": ["in", list({r.requested_by for r in rows if r.requested_by})]}, fields=["name", "full_name"])}
	for r in rows:
		r["requested_by_name"] = names.get(r.requested_by, r.requested_by)
		r["creation"] = str(r.creation)[:16]
		r["decided_on"] = str(r.decided_on or "")[:16]
	return {"rows": rows, "pending": frappe.db.count("Staff Approval", {"status": "Pending"})}


@frappe.whitelist()
def pending_count() -> int:
	from xpos.xpos_restaurant.owner import is_owner

	return frappe.db.count("Staff Approval", {"status": "Pending"}) if is_owner() else 0


@frappe.whitelist(methods=["POST"])
def decide(name: str, approve: int, reason: str | None = None) -> dict:
	_owner()
	doc = frappe.get_doc("Staff Approval", name)
	if doc.status != "Pending":
		frappe.throw(_("This was already decided."))
	if int(approve):
		data = json.loads(doc.data or "{}")
		method = data.get("method")
		if method not in METHODS:
			frappe.throw(_("This can't be saved from here."))
		frappe.flags.xpos_approved = True
		try:
			kwargs = dict(data.get("kwargs") or {})
			if method == "xpos.api.cash_simple.add_expense":
				who = frappe.db.get_value("User", doc.requested_by, "full_name") or doc.requested_by
				kwargs["note"] = (f"{kwargs.get('note') or ''} — " + _("asked by {0}").format(who)).strip(" —")
			result = frappe.get_attr(method)(**kwargs)
		finally:
			frappe.flags.xpos_approved = False
		doc.result = (result or {}).get("name") if isinstance(result, dict) else str(result or "")
		doc.status = "Approved"
	else:
		doc.status = "Rejected"
		doc.reason = (reason or "").strip()
	doc.decided_by = frappe.session.user
	doc.decided_on = now_datetime()
	doc.save(ignore_permissions=True)
	return {"name": doc.name, "status": doc.status, "result": doc.result}


@frappe.whitelist()
def my_requests() -> list[dict]:
	"""What the signed-in user sent for approval (latest first)."""
	return frappe.get_all(
		"Staff Approval",
		filters={"requested_by": frappe.session.user},
		fields=["name", "kind", "status", "amount", "details", "reason", "creation"],
		order_by="creation desc",
		limit_page_length=30,
	)
