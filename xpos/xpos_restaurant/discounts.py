"""A discount on the cashier needs someone the owner gave the power (Jobs: "discount"): they type
their own user and password on the cashier, or give it themselves when they are the one selling.
The sale carries who allowed it; when it is paid, the discount is recorded for the owner
(Reports > Discounts), also for sales made without internet."""

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, now_datetime

PART = "discount"


def apply_discount_fields(invoice_doc, data: dict) -> None:
	"""Copy who allowed the discount (sent by the cashier) onto the sale."""
	if not invoice_doc.meta.has_field("xpos_discount_by") or not data.get("xpos_discount_by"):
		return
	user = str(data.get("xpos_discount_by"))
	if not frappe.db.exists("User", user):
		return
	invoice_doc.xpos_discount_by = user
	invoice_doc.xpos_discount_reason = str(data.get("xpos_discount_reason") or "")[:300]
	invoice_doc.xpos_discount_offline = 1 if cint(data.get("xpos_discount_offline")) else 0
	try:
		invoice_doc.xpos_discount_at = get_datetime(data.get("xpos_discount_at")) if data.get("xpos_discount_at") else now_datetime()
	except Exception:
		invoice_doc.xpos_discount_at = now_datetime()


def approved_discount(doc) -> bool:
	"""The sale's discount was allowed by someone who has the power."""
	approver = doc.get("xpos_discount_by") if doc else None
	if not approver:
		return False
	from xpos.api.active_orders import may_approve

	return may_approve(approver, PART)


def discount_total(doc) -> float:
	"""The cashier's discount on the sale: on the whole order and on lines (not offers)."""
	lines = sum(
		flt(i.discount_amount) * flt(i.qty)
		for i in doc.get("items") or []
		if flt(i.discount_amount) > 0 and not i.get("pricing_rules") and not cint(i.get("is_free_item"))
	)
	return flt(flt(doc.get("discount_amount")) + lines, 2)


def log_discount(doc, method=None) -> None:
	"""When the sale is paid: record the discount (never stops the sale)."""
	try:
		if doc.get("is_return") or not doc.get("xpos_discount_by"):
			return
		amount = discount_total(doc)
		if amount <= 0.005:
			return
		from xpos.api.cashier_invoices import _log
		from xpos.xpos_restaurant.cashier_rules import actor

		approver = doc.xpos_discount_by
		before = flt(doc.grand_total) + amount
		details = f"{_('Discount')}: {amount:g} ({amount / before * 100:.1f}%) — {_('Total')}: {flt(doc.grand_total):g}"
		if doc.get("xpos_discount_reason"):
			details = f"{doc.xpos_discount_reason} — {details}"
		if not approved_discount(doc):
			details += " — " + _("the approver does not have the power")
		_log(
			"Discount",
			actor(),
			doc.pos_profile,
			doc.name,
			manager=approver,
			at=doc.get("xpos_discount_at") or now_datetime(),
			offline=cint(doc.get("xpos_discount_offline")),
			details=details,
		)
	except Exception:
		frappe.log_error(title="XPOS: discount record")
