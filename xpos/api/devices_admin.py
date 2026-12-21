# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Devices and keys on the owner's easy screen: every computer, attendance phone and cashier
phone/browser that works with the system, when it was last seen, and a switch to stop it at once
(a stolen phone, a laptop that left). Owner and admin only."""

import frappe
from frappe import _
from frappe.utils import cint

from xpos.xpos_restaurant.owner import is_owner


def _guard():
	if not is_owner():
		frappe.throw(_("Only the owner can do this."), frappe.PermissionError)


def _kind(d) -> str:
	if (d.device_id or "").startswith("desk-"):
		return "desktop"
	if d.get("xpos_device_kind") == "Attendance" or (d.device_id or "").startswith("att-"):
		return "attendance"
	return "cashier"


@frappe.whitelist()
def get_devices() -> dict:
	_guard()
	fields = ["name", "device_name", "device_id", "status", "last_user", "last_seen", "requested_at", "xpos_branch"]
	if frappe.get_meta("POS Device").has_field("xpos_device_kind"):
		fields.append("xpos_device_kind")
	rows = frappe.get_all(
		"POS Device",
		filters={"xpos_archived": 0} if frappe.get_meta("POS Device").has_field("xpos_archived") else {},
		fields=fields,
		order_by="last_seen desc",
		ignore_permissions=True,
	)
	out = {"desktop": [], "attendance": [], "cashier": []}
	for d in rows:
		kind = _kind(d)
		key_user = None
		if kind == "desktop":
			key_user = f"till-{frappe.scrub(d.name).replace('_', '-')}@kak.local"
		elif kind == "attendance":
			key_user = d.last_user
		enabled = cint(frappe.db.get_value("User", key_user, "enabled")) if key_user and frappe.db.exists("User", key_user) else None
		out[kind].append(
			{
				"name": d.name,
				"device_name": d.device_name or d.name,
				"code": _code(d.name) if kind == "desktop" else "",
				"status": d.status,
				"branch": d.get("xpos_branch"),
				"last_seen": str(d.last_seen or d.requested_at or ""),
				"last_user": frappe.db.get_value("User", d.last_user, "full_name") if d.last_user and kind != "attendance" else None,
				"key": bool(enabled) if enabled is not None else None,
			}
		)
	# Attendance phones linked before each phone had its own key: one key per branch.
	for u in frappe.get_all(
		"User",
		filters={"name": ["like", "attendance-%@kak.local"]},
		fields=["name", "first_name", "enabled", "location", "last_active"],
		ignore_permissions=True,
	):
		if frappe.db.exists("POS Device", {"last_user": u.name}):
			continue
		out["attendance"].append(
			{
				"name": u.name,
				"device_name": _("Attendance phones of {0}").format(u.location or "—"),
				"status": "Approved" if cint(u.enabled) else "Blocked",
				"branch": u.location,
				"last_seen": str(u.last_active or ""),
				"key": bool(cint(u.enabled)),
				"legacy": True,
			}
		)
	return out


@frappe.whitelist(methods=["POST"])
def set_device(name: str, allow: int = 0) -> dict:
	"""Stop (allow=0) or allow again (allow=1) a device: its approval and its own key together."""
	_guard()
	allow = cint(allow)
	if name.endswith("@kak.local") and frappe.db.exists("User", name):
		# An older branch-wide attendance key (no device record).
		frappe.db.set_value("User", name, "enabled", 1 if allow else 0)
		frappe.clear_cache(user=name)
		return {"ok": True}
	d = frappe.get_doc("POS Device", name)
	d.db_set("status", "Approved" if allow else "Blocked")
	kind = _kind(d)
	key_user = (
		f"till-{frappe.scrub(d.name).replace('_', '-')}@kak.local"
		if kind == "desktop"
		else d.last_user
		if kind == "attendance"
		else None
	)
	if key_user and frappe.db.exists("User", key_user):
		frappe.db.set_value("User", key_user, "enabled", 1 if allow else 0)
		frappe.clear_cache(user=key_user)
	frappe.cache.delete_value(f"xpos_device:{d.device_id}")
	frappe.cache.delete_keys("xpos_device_rules:")
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def set_device_branch(name: str, branch: str | None = None) -> dict:
	"""Tie a cashier computer to one branch: it then opens only that branch's tills (owner only)."""
	_guard()
	if branch and not frappe.db.exists("Branch", branch):
		frappe.throw(_("Branch {0} not found").format(branch))
	d = frappe.get_doc("POS Device", name)
	if (d.get("xpos_branch") or None) != (branch or None):
		# A new branch numbers the computer again inside it (BR02-POS01).
		d.db_set("xpos_branch", branch or None)
		if d.meta.has_field("xpos_pos_no"):
			from xpos.xpos_restaurant.devices import _next_pos_no

			d.db_set("xpos_pos_no", _next_pos_no(branch, skip=name) if branch else 0)
	return {"ok": True, "code": _code(name)}


def _code(name: str) -> str:
	from xpos.xpos_restaurant.devices import device_code

	return device_code(name)


@frappe.whitelist(methods=["POST"])
def remove_device(name: str) -> dict:
	"""Delete a computer (owner only): its key stops at once and it leaves every list. Its record
	is kept out of sight so that, when a computer is set up again and the owner picks it ("bring
	back BR04-POS01"), the same code, branch and receipt numbers come back."""
	_guard()
	d = frappe.get_doc("POS Device", name)
	d.db_set({"xpos_archived": 1, "status": "Blocked"})
	till = f"till-{frappe.scrub(d.name).replace('_', '-')}@kak.local"
	if frappe.db.exists("User", till):
		frappe.db.set_value("User", till, "enabled", 0)
	frappe.cache.delete_value(f"xpos_device:{d.device_id}")
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def set_attendance_branch(name: str, branch: str) -> dict:
	"""Move an attendance phone to another branch (it then clocks that branch's staff)."""
	_guard()
	if not frappe.db.exists("Branch", branch):
		frappe.throw(_("Choose one of the branches."))
	user = name if frappe.db.exists("User", name) else frappe.db.get_value("POS Device", name, "last_user")
	if not user or not user.startswith("attendance-"):
		frappe.throw(_("This is not an attendance phone."))
	frappe.db.set_value("User", user, "location", branch)
	if frappe.db.exists("POS Device", name):
		frappe.db.set_value("POS Device", name, "xpos_branch", branch)
	return {"ok": True}
