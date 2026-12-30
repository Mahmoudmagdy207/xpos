# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Cancelling (and so correcting) what was saved on the web screens: an expense, a supplier
invoice or payment, a stock receipt / transfer / waste / count.

Nothing is deleted: the document is cancelled, which writes the reverse entries (accounts and
stock), and it stays in the records with who cancelled it and why.

Who may: the owner; or a job that may change that part ("edit") and has the power "Cancel saved
documents", in its own branches. A branch manager without such a job may not (the owner asked
that managers can't delete anything).
"""

import frappe
from frappe import _
from xpos.xpos_restaurant.branches import visible_branches


def may_cancel(part: str) -> bool:
	"""Whether this user may cancel documents of this part (shown on the screens)."""
	from xpos.xpos_restaurant.access import has_power, job_of, level
	from xpos.xpos_restaurant.owner import is_owner

	if is_owner():
		return True
	if not job_of():
		return False
	return level(part) == "edit" and has_power("cancel")


def _check(part: str) -> None:
	if not may_cancel(part):
		frappe.throw(_("Only the owner, or a job with the power to cancel, can cancel this."), frappe.PermissionError)


def _reason(reason: str | None) -> str:
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Write why it is cancelled."))
	return reason[:300]


def _cancel(doctype: str, name: str, reason: str) -> None:
	doc = frappe.get_doc(doctype, name)
	if doc.docstatus != 1:
		frappe.throw(_("This was cancelled already."))
	doc.flags.ignore_permissions = True
	doc.cancel()
	doc.add_comment("Comment", _("Cancelled by {0}: {1}").format(frappe.utils.get_fullname(frappe.session.user), reason))


def _branch_of_cost_center(cc: str | None) -> str | None:
	if not cc:
		return None
	profile = frappe.db.get_value("POS Profile", {"cost_center": cc, "disabled": 0}, "name")
	if not profile:
		return None
	from xpos.xpos_restaurant.branches import profile_branch

	return profile_branch(profile)


def _in_my_branches(branch: str | None) -> None:
	from xpos.xpos_restaurant.owner import is_owner

	if is_owner() or not branch:
		return
	if branch not in visible_branches():
		frappe.throw(_("This belongs to another branch."), frappe.PermissionError)


# ------------------------------------------------------------------ expenses


@frappe.whitelist(methods=["POST"])
def cancel_expense(name: str, reason: str | None = None) -> dict:
	"""An expense saved by mistake: its journal entry cancelled (the money goes back to its box).
	A drawer expense of a shift already closed: the owner only (the closing counted it)."""
	_check("expenses")
	reason = _reason(reason)
	if not frappe.db.exists("Journal Entry", name):
		frappe.throw(_("Not found."))
	cc = frappe.db.get_value("Journal Entry Account", {"parent": name, "debit": [">", 0]}, "cost_center")
	_in_my_branches(_branch_of_cost_center(cc))
	movement = frappe.db.get_value("POS Cash Movement", {"journal_entry": name}, ["name", "pos_opening_shift", "docstatus"], as_dict=True)
	if movement:
		from xpos.xpos_restaurant.owner import is_owner

		shift_open = frappe.db.get_value("POS Opening Shift", movement.pos_opening_shift, "status") == "Open"
		if not shift_open and not is_owner():
			frappe.throw(_("This drawer expense belongs to a closed shift: only the owner can cancel it."), frappe.PermissionError)
		if movement.docstatus == 1:
			mv = frappe.get_doc("POS Cash Movement", movement.name)
			mv.flags.ignore_permissions = True
			mv.flags.ignore_links = True
			try:
				mv.cancel()
			except Exception:
				frappe.db.set_value("POS Cash Movement", movement.name, "docstatus", 2, update_modified=False)
	if frappe.db.get_value("Journal Entry", name, "docstatus") == 1:
		_cancel("Journal Entry", name, reason)
	return {"ok": True}


# ------------------------------------------------------------------ suppliers


@frappe.whitelist(methods=["POST"])
def cancel_purchase_invoice(name: str, reason: str | None = None) -> dict:
	"""A supplier invoice saved by mistake: cancelled (its stock leaves, the debt goes). Its
	payments first (they are against it)."""
	_check("purchase_invoices")
	reason = _reason(reason)
	if not frappe.db.exists("Purchase Invoice", name):
		frappe.throw(_("Not found."))
	from xpos.api.stock_simple import branch_store

	wh = frappe.db.get_value("Purchase Invoice", name, "set_warehouse")
	stores = {branch_store(b): b for b in frappe.get_all("Branch", pluck="name")}
	_in_my_branches(stores.get(wh))
	paid = frappe.db.sql(
		"""SELECT DISTINCT pe.name FROM `tabPayment Entry` pe INNER JOIN `tabPayment Entry Reference` r ON r.parent = pe.name
		WHERE pe.docstatus = 1 AND r.reference_doctype = 'Purchase Invoice' AND r.reference_name = %s""",
		name,
	)
	if paid:
		frappe.throw(_("Cancel its payments first: {0}").format(", ".join(p[0] for p in paid)))
	_cancel("Purchase Invoice", name, reason)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def cancel_supplier_payment(name: str, reason: str | None = None) -> dict:
	"""A payment to a supplier saved by mistake: cancelled (the money goes back, the debt returns)."""
	_check("supplier_pay")
	reason = _reason(reason)
	if not frappe.db.exists("Payment Entry", name) or frappe.db.get_value("Payment Entry", name, "party_type") != "Supplier":
		frappe.throw(_("Not found."))
	_cancel("Payment Entry", name, reason)
	return {"ok": True}


# ------------------------------------------------------------------ stock


STOCK_PARTS = {"Material Receipt": "stock_receive", "Material Transfer": "stock_transfer", "Material Issue": "stock_waste"}


@frappe.whitelist(methods=["POST"])
def cancel_stock_document(name: str, reason: str | None = None) -> dict:
	"""A receipt / transfer / waste / count saved by mistake: cancelled (the stock goes back).
	ERPNext refuses when the stock was used since and would go below zero."""
	from xpos.api.stock_simple import branch_store

	reason = _reason(reason)
	stores = {branch_store(b): b for b in frappe.get_all("Branch", pluck="name")}
	if frappe.db.exists("Stock Entry", name):
		purpose = frappe.db.get_value("Stock Entry", name, "purpose")
		_check(STOCK_PARTS.get(purpose, "stock_receive"))
		lines = frappe.get_all("Stock Entry Detail", filters={"parent": name}, fields=["s_warehouse", "t_warehouse"])
		branches = {stores.get(w) for r in lines for w in (r.s_warehouse, r.t_warehouse) if w and stores.get(w)}
		from xpos.xpos_restaurant.owner import is_owner

		if branches and not is_owner() and not (branches & set(visible_branches())):
			frappe.throw(_("This belongs to another branch."), frappe.PermissionError)
		_cancel("Stock Entry", name, reason)
		return {"ok": True}
	if frappe.db.exists("Stock Reconciliation", name):
		_check("stock_count")
		wh = frappe.db.get_value("Stock Reconciliation Item", {"parent": name}, "warehouse")
		_in_my_branches(stores.get(wh))
		_cancel("Stock Reconciliation", name, reason)
		return {"ok": True}
	frappe.throw(_("Not found."))


@frappe.whitelist()
def powers() -> dict:
	"""What this user may cancel (the screens show the buttons)."""
	return {
		"expenses": may_cancel("expenses"),
		"purchase_invoices": may_cancel("purchase_invoices"),
		"supplier_pay": may_cancel("supplier_pay"),
		"stock_receive": may_cancel("stock_receive"),
		"stock_transfer": may_cancel("stock_transfer"),
		"stock_waste": may_cancel("stock_waste"),
		"stock_count": may_cancel("stock_count"),
	}

