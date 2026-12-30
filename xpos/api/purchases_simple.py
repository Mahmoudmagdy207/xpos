"""The simple Purchases screen: suppliers and what we owe each one, a supplier invoice that puts
the goods straight into a branch store, and paying a supplier.

Saved as ERPNext's own documents (Supplier, Purchase Invoice with "update stock", Payment Entry),
so stock, accounts and reports stay as they are. A branch manager buys for their branch only.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from xpos.api.stock_simple import branch_store
from xpos.xpos_restaurant.branches import check_branch, visible_branches

ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner", "Purchase Manager", "Purchase User", "Accounts Manager"}


def _guard(write: bool = False, part=None):
	from xpos.xpos_restaurant.access import require

	def legacy():
		if not ROLES & set(frappe.get_roles()):
			frappe.throw(_("Only a manager can use the purchases screen."), frappe.PermissionError)
		return True

	require(part or 'purchases', write, legacy)


def _company() -> str:
	return frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")


def _balances() -> dict[str, float]:
	"""What we owe each supplier (credit - debit on their account)."""
	return {
		r[0]: flt(r[1])
		for r in frappe.db.sql(
			"""SELECT party, SUM(credit - debit) FROM `tabGL Entry`
			WHERE party_type = 'Supplier' AND is_cancelled = 0 AND company = %s GROUP BY party""",
			_company(),
		)
	}


def _modes() -> list[dict]:
	company = _company()
	out = []
	for m in frappe.get_all("Mode of Payment", filters={"enabled": 1}, fields=["name", "type"], order_by="name asc"):
		acc = frappe.db.get_value("Mode of Payment Account", {"parent": m.name, "company": company}, "default_account")
		if acc:
			out.append({"mode": m.name, "type": m.type, "account": acc})
	return out


@frappe.whitelist()
def get_purchase_context() -> dict:
	_guard(False, ['purchases', 'supplier_pay'])
	owed = _balances()
	suppliers = frappe.get_all("Supplier", filters={"disabled": 0}, fields=["name", "supplier_name", "mobile_no"], order_by="supplier_name asc")
	return {
		"suppliers": [
			{"supplier": s.name, "name": s.supplier_name, "phone": s.mobile_no or "", "owed": round(owed.get(s.name, 0), 2)} for s in suppliers
		],
		"branches": [{"branch": b, "store": branch_store(b)} for b in visible_branches() if branch_store(b)],
		"materials": [
			{"item": i.name, "item_name": i.item_name, "uom": i.stock_uom, "rate": flt(i.last_purchase_rate or i.valuation_rate)}
			for i in frappe.get_all(
				"Item",
				filters={"is_stock_item": 1, "disabled": 0, "has_variants": 0},
				fields=["name", "item_name", "stock_uom", "valuation_rate", "last_purchase_rate"],
				order_by="item_name asc",
				limit_page_length=5000,
			)
		],
		"modes": _modes(),
		"total_owed": round(sum(v for v in owed.values() if v > 0), 2),
	}


@frappe.whitelist(methods=["POST"])
def save_supplier(name: str, phone: str | None = None, supplier: str | None = None) -> dict:
	_guard(True, 'suppliers')
	name = (name or "").strip()
	if not name:
		frappe.throw(_("Write the supplier's name."))
	if supplier and frappe.db.exists("Supplier", supplier):
		doc = frappe.get_doc("Supplier", supplier)
	else:
		if frappe.db.exists("Supplier", {"supplier_name": name}):
			frappe.throw(_("There is already a supplier called {0}.").format(name))
		doc = frappe.new_doc("Supplier")
		doc.supplier_group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name") or "All Supplier Groups"
	doc.supplier_name = name
	if doc.meta.has_field("mobile_no"):
		doc.mobile_no = (phone or "").strip() or None
	doc.flags.ignore_permissions = True
	doc.save()
	return {"supplier": doc.name}


def _mode_account(mode: str) -> str:
	acc = frappe.db.get_value("Mode of Payment Account", {"parent": mode, "company": _company()}, "default_account")
	if not acc:
		frappe.throw(_("{0} has no account set.").format(mode))
	return acc


def _pay(supplier: str, amount: float, mode: str, date=None, note: str | None = None, against: str | None = None) -> str:
	"""A Payment Entry to the supplier, set against their oldest unpaid invoices (or the one given)."""
	company = _company()
	payable = frappe.db.get_value("Company", company, "default_payable_account")
	pe = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": "Pay",
			"company": company,
			"posting_date": getdate(date or nowdate()),
			"mode_of_payment": mode,
			"party_type": "Supplier",
			"party": supplier,
			"paid_from": _mode_account(mode),
			"paid_to": payable,
			"paid_amount": amount,
			"received_amount": amount,
			"reference_no": (note or "").strip()[:140] or "-",
			"reference_date": getdate(date or nowdate()),
			"remarks": (note or "").strip() or None,
		}
	)
	left = amount
	filters = {"supplier": supplier, "docstatus": 1, "outstanding_amount": [">", 0], "company": company}
	if against:
		filters["name"] = against
	for inv in frappe.get_all("Purchase Invoice", filters=filters, fields=["name", "outstanding_amount", "grand_total"], order_by="posting_date asc, creation asc"):
		if left <= 0:
			break
		part = min(left, flt(inv.outstanding_amount))
		pe.append(
			"references",
			{
				"reference_doctype": "Purchase Invoice",
				"reference_name": inv.name,
				"total_amount": flt(inv.grand_total),
				"outstanding_amount": flt(inv.outstanding_amount),
				"allocated_amount": part,
			},
		)
		left -= part
	pe.flags.ignore_permissions = True
	pe.setup_party_account_field()
	pe.set_missing_values()
	pe.insert()
	pe.submit()
	return pe.name


@frappe.whitelist(methods=["POST"])
def save_invoice(
	supplier: str,
	branch: str,
	rows,
	bill_no: str | None = None,
	date: str | None = None,
	paid: float = 0,
	mode: str | None = None,
	note: str | None = None,
	replaces: str | None = None,
) -> dict:
	"""A supplier's invoice: the goods go into the branch store at these prices, and what was
	paid now (if anything) is paid at once. With ``replaces``: a correction (the old invoice is
	cancelled once this one is saved; its payments must be cancelled first)."""
	_guard(True, 'purchase_invoices')
	if replaces:
		from xpos.api.undo import _check

		_check("purchase_invoices")
		paid_old = frappe.db.sql(
			"""SELECT DISTINCT pe.name FROM `tabPayment Entry` pe INNER JOIN `tabPayment Entry Reference` r ON r.parent = pe.name
			WHERE pe.docstatus = 1 AND r.reference_doctype = 'Purchase Invoice' AND r.reference_name = %s""",
			replaces,
		)
		if paid_old:
			frappe.throw(_("Cancel the old invoice's payments first: {0}").format(", ".join(p[0] for p in paid_old)))
	if not supplier or not frappe.db.exists("Supplier", supplier):
		frappe.throw(_("Choose the supplier."))
	check_branch(branch)
	store = branch_store(branch)
	if not store:
		frappe.throw(_("This branch has no till with a store yet."))
	rows = frappe.parse_json(rows) if isinstance(rows, str) else (rows or [])
	items = [r for r in rows if r.get("item") and flt(r.get("qty")) > 0]
	if not items:
		frappe.throw(_("Add at least one material."))
	if flt(paid) > 0:
		from xpos.xpos_restaurant.access import require

		require("supplier_pay", True)  # paying now is paying the supplier
	from xpos.xpos_restaurant.approvals import check as needs_owner

	total = sum(flt(r.get("qty")) * flt(r.get("rate")) for r in items)
	pending = needs_owner(
		"purchase",
		total,
		branch,
		"xpos.api.purchases_simple.save_invoice",
		{"supplier": supplier, "branch": branch, "rows": items, "bill_no": bill_no, "date": date, "paid": paid, "mode": mode, "note": note, "replaces": replaces},
		f"{supplier}" + (f" · {bill_no}" if bill_no else ""),
	)
	if pending:
		return pending
	company = _company()
	cost_center = frappe.db.get_value("POS Profile", {"warehouse": store, "disabled": 0}, "cost_center")
	inv = frappe.get_doc(
		{
			"doctype": "Purchase Invoice",
			"company": company,
			"supplier": supplier,
			"posting_date": getdate(date or nowdate()),
			"set_posting_time": 1,
			"bill_no": (bill_no or "").strip() or None,
			"update_stock": 1,
			"set_warehouse": store,
			"cost_center": cost_center,
			"remarks": (note or "").strip() or None,
			"items": [
				{"item_code": r["item"], "qty": flt(r["qty"]), "rate": flt(r.get("rate")), "warehouse": store, **({"cost_center": cost_center} if cost_center else {})}
				for r in items
			],
		}
	)
	inv.flags.ignore_permissions = True
	inv.insert()
	inv.submit()
	payment = None
	paid = min(flt(paid), flt(inv.grand_total))
	if paid > 0:
		if not mode:
			frappe.throw(_("Choose how it was paid."))
		payment = _pay(supplier, paid, mode, date, bill_no or inv.name, against=inv.name)
	if replaces:
		from xpos.api.undo import cancel_purchase_invoice

		cancel_purchase_invoice(replaces, _("Corrected: replaced by {0}").format(inv.name))
	return {"name": inv.name, "total": flt(inv.grand_total), "payment": payment}


@frappe.whitelist(methods=["POST"])
def pay_supplier(supplier: str, amount: float, mode: str, date: str | None = None, note: str | None = None) -> dict:
	_guard(True, 'supplier_pay')
	if not supplier or not frappe.db.exists("Supplier", supplier):
		frappe.throw(_("Choose the supplier."))
	amount = flt(amount)
	if amount <= 0:
		frappe.throw(_("Write the amount."))
	return {"name": _pay(supplier, amount, mode, date, note)}


@frappe.whitelist()
def get_statement(supplier: str) -> dict:
	"""Every invoice and payment with this supplier and the running balance (what we owe)."""
	_guard(False, ['supplier_statement', 'suppliers', 'supplier_pay'])
	rows = frappe.get_all(
		"GL Entry",
		filters={"party_type": "Supplier", "party": supplier, "is_cancelled": 0, "company": _company()},
		fields=["posting_date", "voucher_type", "voucher_no", "debit", "credit"],
		order_by="posting_date asc, creation asc",
		limit_page_length=2000,
	)
	bal, out = 0.0, []
	for r in rows:
		bal += flt(r.credit) - flt(r.debit)
		out.append(
			{
				"date": str(r.posting_date),
				"kind": "Invoice" if r.voucher_type == "Purchase Invoice" else "Payment" if r.voucher_type == "Payment Entry" else r.voucher_type,
				"doc": r.voucher_no,
				"bill_no": frappe.db.get_value("Purchase Invoice", r.voucher_no, "bill_no") if r.voucher_type == "Purchase Invoice" else "",
				"amount": round(flt(r.credit) - flt(r.debit), 2),
				"balance": round(bal, 2),
			}
		)
	out.reverse()
	return {"supplier": supplier, "name": frappe.db.get_value("Supplier", supplier, "supplier_name"), "rows": out, "owed": round(bal, 2)}


@frappe.whitelist()
def get_invoice(name: str) -> dict:
	_guard(False, ['purchase_invoices', 'supplier_statement'])
	doc = frappe.get_doc("Purchase Invoice", name)
	stores = {branch_store(b): b for b in frappe.get_all("Branch", pluck="name")}
	payments = frappe.db.sql(
		"""SELECT DISTINCT pe.name, pe.paid_amount, pe.posting_date FROM `tabPayment Entry` pe
		INNER JOIN `tabPayment Entry Reference` r ON r.parent = pe.name
		WHERE pe.docstatus = 1 AND r.reference_doctype = 'Purchase Invoice' AND r.reference_name = %s""",
		name,
		as_dict=True,
	)
	return {
		"name": doc.name,
		"docstatus": doc.docstatus,
		"supplier_id": doc.supplier,
		"branch": stores.get(doc.set_warehouse, ""),
		"note": doc.remarks or "",
		"payments": [{"name": p.name, "amount": flt(p.paid_amount), "date": str(p.posting_date)} for p in payments],
		"supplier": doc.supplier_name,
		"date": str(doc.posting_date),
		"bill_no": doc.bill_no or "",
		"store": doc.set_warehouse or "",
		"total": flt(doc.grand_total),
		"outstanding": flt(doc.outstanding_amount),
		"lines": [{"item": d.item_code, "item_name": d.item_name, "qty": flt(d.qty), "uom": d.uom, "rate": flt(d.rate), "amount": flt(d.amount)} for d in doc.items],
	}


@frappe.whitelist()
def get_recent_invoices() -> list[dict]:
	_guard(False, 'purchase_invoices')
	stores = {branch_store(b): b for b in visible_branches()}
	rows = frappe.get_all(
		"Purchase Invoice",
		filters={"docstatus": 1, "company": _company()},
		fields=["name", "supplier_name", "posting_date", "bill_no", "grand_total", "outstanding_amount", "set_warehouse"],
		order_by="creation desc",
		limit_page_length=60,
	)
	return [
		{
			"name": r.name,
			"supplier": r.supplier_name,
			"date": str(r.posting_date),
			"bill_no": r.bill_no or "",
			"total": flt(r.grand_total),
			"outstanding": flt(r.outstanding_amount),
			"branch": stores.get(r.set_warehouse, ""),
		}
		for r in rows
		if not r.set_warehouse or r.set_warehouse in stores
	][:40]
