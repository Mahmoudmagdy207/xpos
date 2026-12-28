# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""The customer's receipt on WhatsApp, and the alert for an online order nobody took.

- Delivery and pickup: sent once the order goes to the kitchen (placed), whether it came online
  or the cashier took it by phone. A change to the total sends "updated receipt"; a deleted or
  cancelled order sends "cancelled".
- Takeaway and dine-in: when paid, only if the branch turned it on and the customer has a number
  (not the walk-in customer).
- An online order still not taken by the cashier after the branch's minutes: a message to the
  branch's work group, once.

Everything runs in the background and never stops a sale.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, flt, fmt_money, get_datetime, now_datetime

DOCTYPE = "Sales Invoice"


def _branch_of(doc) -> str | None:
	from xpos.xpos_restaurant.branches import profile_branch

	return profile_branch(doc.get("pos_profile"))


def _phone_of(doc) -> str:
	from xpos.api.whatsapp import normalize_phone

	phone = doc.get("xpos_contact_phone") or ""
	walk_in = frappe.get_cached_value("POS Profile", doc.get("pos_profile"), "customer") if doc.get("pos_profile") else None
	if not phone and doc.get("customer") and doc.customer != walk_in:
		phone = frappe.db.get_value("Customer", doc.customer, "mobile_no") or ""
	if doc.get("customer") and doc.customer == walk_in and not doc.get("xpos_contact_phone"):
		return ""
	digits = normalize_phone(phone)
	return digits if len(digits) >= 10 else ""


def _kind(doc) -> str:
	if doc.get("xpos_order_type") == "Delivery":
		return "delivery"
	if doc.get("xpos_order_type") == "Takeaway" and cint(doc.get("xpos_pickup")):
		return "pickup"
	return "takeaway" if doc.get("xpos_order_type") == "Takeaway" else ("dine_in" if doc.get("xpos_order_type") == "Dine In" else "")


def _ticket(doc) -> str:
	return str(doc.name).rsplit("-", 1)[-1].lstrip("0") or str(doc.name)


def receipt_text(doc, updated: bool = False) -> str:
	company = frappe.get_cached_value("Company", doc.company, "company_name") if doc.get("company") else ""
	branch = _branch_of(doc)
	money = lambda v: fmt_money(flt(v), currency=doc.get("currency"))  # noqa: E731
	lines = [f"🧾 {'فاتورة معدّلة' if updated else 'فاتورتك'} — {company}{f' (فرع {branch})' if branch else ''}", f"أوردر رقم #{_ticket(doc)}", ""]
	for row in doc.get("items") or []:
		lines.append(f"{flt(row.qty):g}× {row.item_name} — {money(row.amount)}")
	lines.append("")
	if flt(doc.get("discount_amount")):
		lines.append(f"خصم: -{money(doc.discount_amount)}")
	for tax in doc.get("taxes") or []:
		if flt(tax.tax_amount):
			lines.append(f"{tax.description or tax.account_head}: {money(tax.tax_amount)}")
	lines.append(f"الإجمالي: {money(doc.get('rounded_total') or doc.get('grand_total'))}")
	kind = _kind(doc)
	if kind == "delivery" and doc.get("xpos_delivery_address"):
		lines.append(f"📍 {doc.xpos_delivery_address}")
	if kind == "pickup" and doc.get("xpos_pickup_at"):
		at = get_datetime(doc.xpos_pickup_at)
		lines.append(f"🕒 ميعاد الاستلام: {at.strftime('%I:%M').lstrip('0')} {'ص' if at.hour < 12 else 'م'}")
	lines.append("")
	lines.append("شكراً لطلبك 🙏")
	return "\n".join(lines)


def receipt_blanks(doc, updated: bool = False) -> list:
	"""The receipt template's blanks (official API): what / who / order no. / items / total."""
	company = frappe.get_cached_value("Company", doc.company, "company_name") if doc.get("company") else ""
	branch = _branch_of(doc)
	items = "، ".join(f"{flt(r.qty):g}× {r.item_name}" for r in doc.get("items") or [])
	total = fmt_money(flt(doc.get("rounded_total") or doc.get("grand_total")), currency=doc.get("currency"))
	return ["فاتورة معدّلة" if updated else "فاتورتك", f"{company}{f' (فرع {branch})' if branch else ''}", _ticket(doc), items, total]


def _wanted(doc, event: str) -> bool:
	"""Does this order get a receipt now?"""
	kind = _kind(doc)
	if kind in ("delivery", "pickup"):
		return bool(cint(doc.get("xpos_placed")) or doc.docstatus == 1)
	if event != "submit" or doc.get("is_return"):
		return False
	from xpos.api.wa_web import settings_of

	s = settings_of(_branch_of(doc))
	return bool(cint(s.get("receipt_takeaway")) if kind == "takeaway" else cint(s.get("receipt_dine_in")) if kind == "dine_in" else False)


# ------------------------------------------------------------------ document events


def on_change(doc, method=None):
	"""Sales Invoice saved / submitted: maybe a receipt (in the background, after the save)."""
	if not doc.meta.has_field("xpos_wa_sent") or doc.get("is_return") or doc.get("xpos_staff_meal"):
		return
	event = "submit" if method == "on_submit" else "save"
	kind = _kind(doc)
	if kind not in ("delivery", "pickup") and event != "submit":
		return
	if kind in ("delivery", "pickup") and not (cint(doc.get("xpos_placed")) or doc.docstatus == 1):
		return
	sent = cint(doc.get("xpos_wa_sent"))
	total = flt(doc.get("rounded_total") or doc.get("grand_total"))
	if sent and abs(total - flt(doc.get("xpos_wa_sent_total"))) < 0.01:
		return  # already sent, nothing changed
	frappe.enqueue("xpos.api.wa_receipts.send_receipt", name=doc.name, event=event, queue="short", enqueue_after_commit=True)


def on_gone(doc, method=None):
	"""A placed order deleted or cancelled after its receipt went: tell the customer."""
	if not doc.meta.has_field("xpos_wa_sent") or not cint(doc.get("xpos_wa_sent")):
		return
	phone = _phone_of(doc)
	if not phone:
		return
	frappe.enqueue(
		"xpos.api.wa_receipts.send_cancelled",
		phone=phone,
		ticket=_ticket(doc),
		branch=_branch_of(doc),
		reference=doc.name,
		queue="short",
		enqueue_after_commit=True,
	)


def send_receipt(name: str, event: str = "save"):
	from xpos.api import wa_web
	from xpos.api.whatsapp import _log

	if not frappe.db.exists(DOCTYPE, name):
		return
	doc = frappe.get_doc(DOCTYPE, name)
	if not _wanted(doc, event):
		return
	branch = _branch_of(doc)
	if not wa_web.connected(branch):
		return
	phone = _phone_of(doc)
	if not phone:
		return
	total = flt(doc.get("rounded_total") or doc.get("grand_total"))
	sent = cint(doc.get("xpos_wa_sent"))
	if sent and abs(total - flt(doc.get("xpos_wa_sent_total"))) < 0.01:
		return
	text = receipt_text(doc, updated=bool(sent))
	ok = wa_web.send(branch, phone, text, tpl=("receipt", receipt_blanks(doc, updated=bool(sent))))
	_log("Out", phone, "Sent" if ok else "Failed", text, name, "" if ok else "receipt not sent")
	if ok:
		frappe.db.set_value(DOCTYPE, name, {"xpos_wa_sent": 1, "xpos_wa_sent_total": total}, update_modified=False)


def send_cancelled(phone: str, ticket: str, branch: str | None = None, reference: str = ""):
	from xpos.api import wa_web
	from xpos.api.whatsapp import _log

	text = f"❌ أوردرك رقم #{ticket} اتلغى.\nلو فيه أي استفسار كلّمنا."
	ok = wa_web.send(branch, phone, text, tpl=("cancelled", [ticket]))
	_log("Out", phone, "Sent" if ok else "Failed", text, reference)


# ------------------------------------------------------------------ late online orders


def alert_late_orders():
	"""Every few minutes: online orders the cashier hasn't taken after the branch's minutes."""
	meta = frappe.get_meta(DOCTYPE)
	if not meta.has_field("xpos_wa_late_alerted"):
		return
	from xpos.api import wa_web
	from xpos.xpos_restaurant.branches import profile_branch

	rows = frappe.get_all(
		DOCTYPE,
		filters={"docstatus": 0, "xpos_source": "WhatsApp", "xpos_placed": 0, "xpos_wa_late_alerted": 0, "creation": [">", add_to_date(now_datetime(), hours=-12)]},
		fields=["name", "pos_profile", "creation", "customer_name", "xpos_contact_phone", "xpos_order_type", "grand_total", "currency"]
		+ (["xpos_pickup", "xpos_pickup_at"] if meta.has_field("xpos_pickup") else []),
		limit=200,
	)
	for r in rows:
		branch = profile_branch(r.pos_profile)
		s = wa_web.settings_of(branch)
		minutes = cint(s.get("late_minutes"))
		group = s.get("alert_group")
		phones = [p for p in "".join(c if c.isdigit() or c in ",\n " else " " for c in s.get("alert_phones") or "").replace(",", " ").split() if len(p) >= 10]
		if not minutes or not (group or phones) or wa_web.whatsapp_off(branch):
			continue
		# A pickup waits from the time it shows to the cashier, not from when it was ordered.
		from xpos.api import online_hours

		since = online_hours.due_at(branch, r.get("xpos_pickup_at")) if cint(r.get("xpos_pickup")) else None
		waited = (now_datetime() - max(get_datetime(r.creation), since or get_datetime(r.creation))).total_seconds() / 60
		if waited < minutes:
			continue
		kind = "توصيل" if r.xpos_order_type == "Delivery" else "استلام من الفرع"
		text = (
			f"⚠️ أوردر أونلاين رقم #{str(r.name).rsplit('-', 1)[-1].lstrip('0')} ({kind}) عدّى {int(waited)} دقيقة ومحدش فتحه.\n"
			f"العميل: {r.customer_name or ''} {r.xpos_contact_phone or ''}\n"
			f"الإجمالي: {fmt_money(r.grand_total, currency=r.currency)}\n"
			"حد يكلّم العميل 🙏"
		)
		# The work group (a number linked by QR); else, or if that fails, the staff numbers.
		from xpos.api.whatsapp import normalize_phone

		ok = bool(group) and wa_web.send(branch, group, text, number=s.get("alert_number") or None)
		if not ok:
			blanks = [str(r.name).rsplit("-", 1)[-1].lstrip("0"), int(waited), f"{r.customer_name or ''} {r.xpos_contact_phone or ''}".strip(), fmt_money(r.grand_total, currency=r.currency)]
			ok = any([wa_web.send(branch, normalize_phone(p), text, tpl=("alert", blanks)) for p in phones])
		if ok:
			frappe.db.set_value(DOCTYPE, r.name, "xpos_wa_late_alerted", 1, update_modified=False)
	frappe.db.commit()
