"""Lowering or deleting an active order on the cashier needs someone the owner gave the power to
(Jobs: "Approve lowering / deleting an active order"), with their own user and password typed on
the cashier. Every approval is recorded (who asked, who approved, what, why)."""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, now_datetime
from frappe.utils.password import check_password

from xpos.api.restaurant import get_invoice_type
from xpos.xpos_restaurant.cashier_rules import actor

PART = "active_orders_edit"
# What each approval needs (Jobs): lowering / deleting an active order, or a discount.
PARTS = {"edit": PART, "delete": PART, "discount": "discount", "staff_cash": "staff_cash", "service_remove": "service_remove"}
TOKEN_MINUTES = 10


def may_approve(user: str, part: str = PART) -> bool:
	"""The owner, or a job the owner gave this power. Nobody else (not even a manager by role)."""
	from xpos.xpos_restaurant.access import level
	from xpos.xpos_restaurant.owner import is_owner

	if not user or not frappe.db.get_value("User", user, "enabled"):
		return False
	return is_owner(user) or level(part, user) == "edit"


def _till(pos_profile: str) -> None:
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)


def _log(kind: str, pos_profile: str, invoice: str, approver: str, details: str, offline: int = 0, at=None) -> None:
	from xpos.api.cashier_invoices import _log as log

	log(kind, actor(), pos_profile, invoice or "", manager=approver, at=at, offline=offline, details=details)


@frappe.whitelist()
def get_active_edit_approvers(pos_profile: str) -> list[dict]:
	return get_approvers(pos_profile, "edit")


@frappe.whitelist()
def get_my_powers(pos_profile: str, for_user: str = "") -> dict:
	"""What the signed-in cashier may do without asking anyone (kept on the cashier computer;
	``for_user`` keeps each user's answer apart there)."""
	_till(pos_profile)
	user = frappe.session.user
	if for_user and for_user != user:
		return {"discount": False, "edit": False, "staff_cash": False, "service_remove": False, "owner": False}
	from xpos.xpos_restaurant.owner import is_owner

	return {
		"discount": may_approve(user, PARTS["discount"]),
		"edit": may_approve(user, PART),
		"staff_cash": may_approve(user, PARTS["staff_cash"]),
		"service_remove": may_approve(user, PARTS["service_remove"]),
		"owner": bool(is_owner(user)),
	}


@frappe.whitelist()
def get_approvers(pos_profile: str, action: str = "edit") -> list[dict]:
	"""Who may approve on this till (kept on the cashier computer: offline it checks the password
	this computer already knows for them)."""
	_till(pos_profile)
	part = PARTS.get(action, PART)
	users = set(frappe.get_all("POS Profile User", filters={"parent": pos_profile}, pluck="user"))
	users.add("Administrator")  # the admin approves too (it signs in on the cashier)
	users |= set(frappe.get_all("Has Role", filters={"role": ["in", ["System Manager", "Restaurant Owner"]], "parenttype": "User"}, pluck="parent"))
	if frappe.get_meta("User").has_field("xpos_job"):
		users |= set(frappe.get_all("User", filters={"xpos_job": ["is", "set"], "enabled": 1}, pluck="name"))
	out = []
	for u in sorted(users):
		if u == "Guest" or not may_approve(u, part):
			continue
		from xpos.xpos_restaurant.owner import is_owner

		out.append({"user": u, "full_name": frappe.db.get_value("User", u, "full_name") or u, "owner": bool(is_owner(u))})
	return out


@frappe.whitelist(methods=["POST"])
def approve(pos_profile: str, usr: str, pwd: str, action: str, invoice: str = "", reason: str = "") -> dict:
	"""Check the approver's user and password (typed by the approver) and give a one-time token."""
	_till(pos_profile)
	if action not in PARTS:
		frappe.throw(_("Unknown action"))
	reason = (reason or "").strip()[:300]
	if not reason:
		frappe.throw(_("Write the reason."))
	user = frappe.db.get_value("User", {"name": usr}, "name") or frappe.db.get_value("User", {"username": usr}, "name") or frappe.db.get_value("User", {"email": usr}, "name")
	try:
		if not user:
			raise frappe.AuthenticationError
		check_password(user, pwd)
	except frappe.AuthenticationError:
		frappe.throw(_("Wrong user or password."), frappe.AuthenticationError)
	if not may_approve(user, PARTS[action]):
		frappe.throw(_("{0} does not have the power to approve this.").format(frappe.db.get_value("User", user, "full_name") or user), frappe.PermissionError)
	token = frappe.generate_hash(length=24)
	frappe.cache.set_value(
		f"xpos_active_edit:{token}",
		json.dumps({"user": user, "action": action, "invoice": invoice, "reason": reason, "by": actor(), "profile": pos_profile}),
		expires_in_sec=TOKEN_MINUTES * 60,
	)
	from xpos.xpos_restaurant.owner import is_owner

	return {"token": token, "approver": user, "approver_name": frappe.db.get_value("User", user, "full_name") or user, "owner": bool(is_owner(user))}


@frappe.whitelist(methods=["POST"])
def approve_self(pos_profile: str, action: str, invoice: str = "", reason: str = "") -> dict:
	"""The one signed in on the till has this power himself: no password asked again."""
	_till(pos_profile)
	if action not in PARTS:
		frappe.throw(_("Unknown action"))
	reason = (reason or "").strip()[:300]
	if not reason:
		frappe.throw(_("Write the reason."))
	user = actor()
	if not may_approve(user, PARTS[action]):
		frappe.throw(_("{0} does not have the power to approve this.").format(frappe.db.get_value("User", user, "full_name") or user), frappe.PermissionError)
	token = frappe.generate_hash(length=24)
	frappe.cache.set_value(
		f"xpos_active_edit:{token}",
		json.dumps({"user": user, "action": action, "invoice": invoice, "reason": reason, "by": user, "profile": pos_profile}),
		expires_in_sec=TOKEN_MINUTES * 60,
	)
	from xpos.xpos_restaurant.owner import is_owner

	return {"token": token, "approver": user, "approver_name": frappe.db.get_value("User", user, "full_name") or user, "owner": bool(is_owner(user))}


def _take_token(token: str, action: str) -> dict:
	key = f"xpos_active_edit:{token}"
	raw = frappe.cache.get_value(key)
	if not raw:
		frappe.throw(_("The approval expired. Ask for it again."), frappe.PermissionError)
	frappe.cache.delete_value(key)  # once
	data = json.loads(raw)
	if data.get("action") != action:
		frappe.throw(_("The approval was for something else."), frappe.PermissionError)
	return data


def _removed_text(rows) -> str:
	rows = frappe.parse_json(rows) if isinstance(rows, str) else (rows or [])
	return "، ".join(f"{r.get('item_name') or r.get('item_code')} × {flt(r.get('qty')):g}" for r in rows if flt(r.get("qty")))


@frappe.whitelist(methods=["POST"])
def record_edit(pos_profile: str, invoice: str, removed, token: str = "", approver: str = "", reason: str = "", at: str | None = None) -> dict:
	"""After the order was saved with lines lowered / removed: what was taken off, under which
	approval. Offline approvals (password checked on the cashier) come with the approver's user."""
	_till(pos_profile)
	offline = 0
	if token:
		data = _take_token(token, "edit")
		approver, reason = data["user"], data.get("reason") or reason
	else:
		offline = 1
		if not may_approve(approver):
			frappe.throw(_("Not permitted"), frappe.PermissionError)
	try:
		when = get_datetime(at) if at else now_datetime()
	except Exception:
		when = now_datetime()
	_log("Active order edit", pos_profile, invoice, approver, f"{reason} — {_removed_text(removed)}", offline=offline, at=when)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def delete_order(pos_profile: str, invoice: str, token: str = "", approver: str = "", reason: str = "", at: str | None = None) -> dict:
	"""Delete an active order (a draft): the kitchen gets a cancellation of what it had, the record
	keeps who approved it and what was on it. Safe to send twice."""
	_till(pos_profile)
	doctype = get_invoice_type()
	offline = 0
	if token:
		data = _take_token(token, "delete")
		approver, reason = data["user"], data.get("reason") or reason
	else:
		offline = 1  # approved on the cashier without internet (its password check)
		if not may_approve(approver):
			frappe.throw(_("Not permitted"), frappe.PermissionError)
	if not frappe.db.exists(doctype, invoice):
		return {"ok": True, "duplicate": True}
	doc = frappe.get_doc(doctype, invoice)
	if doc.docstatus != 0 or doc.pos_profile != pos_profile:
		frappe.throw(_("This order is not open on this till."))
	items = [{"item_code": i.item_code, "item_name": i.item_name, "qty": flt(i.qty)} for i in doc.items]
	# The kitchen forgets it: a cancellation of what was sent (printed by the cashier if needed).
	tickets = []
	try:
		from xpos.api.kitchen import get_sent_quantities, submit_kitchen_order

		sent = [r for r in get_sent_quantities(invoice) if flt(r.qty) > 0]
		if sent:
			tickets = submit_kitchen_order(
				{
					"client_uuid": f"{invoice}-del-{frappe.generate_hash(length=6)}",
					"pos_profile": pos_profile,
					"order_ref": invoice,
					"order_type": doc.get("xpos_order_type") or "Takeaway",
					"table_no": doc.get("xpos_table") or "",
					"customer_name": doc.customer_name,
					"source": "POS",
					"cashier": actor(),
					"items": [{"item_code": r.item_code, "item_name": r.item_name or r.item_code, "qty": -flt(r.qty), "notes": r.notes or None} for r in sent],
				}
			)
	except Exception:
		frappe.log_error(title="XPOS: kitchen cancellation of a deleted order")
	try:
		when = get_datetime(at) if at else now_datetime()
	except Exception:
		when = now_datetime()
	_log("Active order delete", pos_profile, invoice, approver, f"{reason} — {_removed_text(items)} — {flt(doc.grand_total):g}", offline=offline, at=when)
	frappe.delete_doc(doctype, invoice, ignore_permissions=True, force=True)
	return {"ok": True, "table": doc.get("xpos_table") or "", "tickets": tickets or []}
