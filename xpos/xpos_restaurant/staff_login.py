# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Each employee signs in with their own user, linked to their employee card: a short login code
(the user's username), a password, and optionally a 4-digit PIN for the cashier. What they may do
comes from their job. Suspending the employee closes the user everywhere, the cashier included
(even offline, once the computer has seen the internet); a cashier with an open shift finishes it
first and cannot sign in again after closing it."""

import hashlib
import hmac
import re
import secrets

import frappe
from frappe import _
from frappe.utils import cint

PIN_ITERATIONS = 150_000
ACTIVE = "Active"


def _guard(write: bool = False) -> None:
	from xpos.api.staff import _guard as staff_guard

	staff_guard(write, ["staff_info"])


def _hash_pin(pin: str, salt: str | None = None) -> str:
	salt = salt or secrets.token_hex(16)
	digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), PIN_ITERATIONS).hex()
	return f"{PIN_ITERATIONS}${salt}${digest}"


def check_pin(user: str, pin: str) -> bool:
	stored = frappe.db.get_value("User", user, "xpos_pin") if frappe.get_meta("User").has_field("xpos_pin") else None
	if not stored or not pin:
		return False
	try:
		_i, salt, digest = stored.split("$")
	except ValueError:
		return False
	return hmac.compare_digest(_hash_pin(pin, salt).split("$")[2], digest)


def _branch_tills(branch: str | None) -> list[str]:
	if not branch:
		return []
	from xpos.xpos_restaurant.branches import branch_profiles

	return branch_profiles(branch)


@frappe.whitelist()
def get_login(employee: str) -> dict:
	_guard(False)
	emp = frappe.db.get_value("Employee", employee, ["name", "employee_name", "user_id", "branch", "status"], as_dict=True)
	if not emp:
		frappe.throw(_("Employee not found or not active."))
	out = {"employee": emp.name, "user": emp.user_id or "", "branch": emp.branch or "", "status": emp.status}
	if emp.user_id:
		u = frappe.db.get_value("User", emp.user_id, ["username", "enabled", "full_name"] + [f for f in ("xpos_job", "xpos_pin") if frappe.get_meta("User").has_field(f)], as_dict=True) or {}
		out.update(
			{
				"code": u.get("username") or "",
				"enabled": cint(u.get("enabled")),
				"job": u.get("xpos_job") or "",
				"has_pin": bool(u.get("xpos_pin")),
				"cashier": bool(frappe.db.exists("POS Profile User", {"user": emp.user_id})),
			}
		)
	linked = set(frappe.get_all("Employee", filters={"user_id": ["is", "set"]}, pluck="user_id"))
	out["free_users"] = [
		{"user": u.name, "full_name": u.full_name or u.name}
		for u in frappe.get_all("User", filters={"enabled": 1, "user_type": "System User", "name": ["not in", ["Administrator", "Guest"]]}, fields=["name", "full_name"], order_by="full_name asc")
		if u.name not in linked
	] + ([{"user": "Administrator", "full_name": "Administrator"}] if "Administrator" not in linked else [])
	out["jobs"] = frappe.get_all("Staff Job", pluck="name", order_by="name asc") if frappe.db.exists("DocType", "Staff Job") else []
	return out


@frappe.whitelist(methods=["POST"])
def save_login(employee: str, code: str, password: str = "", pin: str = "", job: str = "", cashier: int = 1, user: str = "") -> dict:
	"""Make (or update) the employee's user: login code, password (typed by the manager or the
	employee), optional 4-digit PIN, job, and whether they work on the branch's cashier computers.
	user: link an existing user instead of making one."""
	_guard(True)
	emp = frappe.get_doc("Employee", employee)
	code = (code or "").strip()
	if not re.fullmatch(r"[A-Za-z0-9._-]{3,30}", code):
		frappe.throw(_("The login code is 3 to 30 letters or digits (no spaces)."))
	if pin and not re.fullmatch(r"\d{4}", pin):
		frappe.throw(_("The PIN is 4 digits."))
	target = user or emp.user_id
	if target == "Administrator" and "System Manager" not in frappe.get_roles():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	taken = frappe.db.get_value("User", {"username": code}, "name")
	if taken and taken != target:
		frappe.throw(_("This login code is used by another user."))
	if target:
		doc = frappe.get_doc("User", target)
		other = frappe.db.get_value("Employee", {"user_id": target, "name": ["!=", emp.name]}, "name")
		if other:
			frappe.throw(_("This user is linked to another employee ({0}).").format(other))
	else:
		if not password:
			frappe.throw(_("Write a password for the new user."))
		doc = frappe.get_doc(
			{
				"doctype": "User",
				"email": f"{code.lower()}@staff.local",
				"first_name": emp.first_name or emp.employee_name,
				"last_name": emp.last_name or "",
				"send_welcome_email": 0,
				"user_type": "System User",
				"enabled": 1 if emp.status == ACTIVE else 0,
			}
		)
	doc.username = code
	if job and doc.meta.has_field("xpos_job"):
		doc.xpos_job = job
	if password:
		doc.new_password = password
	doc.flags.ignore_permissions = True
	doc.save() if not doc.is_new() else doc.insert()
	if pin and doc.meta.has_field("xpos_pin"):
		frappe.db.set_value("User", doc.name, "xpos_pin", _hash_pin(pin), update_modified=True)
	if emp.user_id != doc.name:
		emp.db_set("user_id", doc.name)
	# The branch: the user works there (and on its cashier computers, when asked).
	if emp.branch and doc.name != "Administrator":
		if not frappe.db.exists("User Permission", {"user": doc.name, "allow": "Branch", "for_value": emp.branch}):
			frappe.get_doc({"doctype": "User Permission", "user": doc.name, "allow": "Branch", "for_value": emp.branch, "apply_to_all_doctypes": 0}).insert(ignore_permissions=True)
		for till in _branch_tills(emp.branch):
			exists = frappe.db.exists("POS Profile User", {"parent": till, "user": doc.name})
			if cint(cashier) and not exists:
				prof = frappe.get_doc("POS Profile", till)
				prof.append("applicable_for_users", {"user": doc.name})
				prof.flags.ignore_permissions = True
				prof.save()
			elif not cint(cashier) and exists:
				frappe.db.delete("POS Profile User", {"parent": till, "user": doc.name})
	from xpos.xpos_restaurant.access import forget

	forget()
	return get_login(employee)


@frappe.whitelist(methods=["POST"])
def unlink_login(employee: str) -> dict:
	_guard(True)
	frappe.db.set_value("Employee", employee, "user_id", None)
	return get_login(employee)


def on_employee_update(doc, method=None) -> None:
	"""Employee suspended / left: their user closes (after the open shift, if any); back: it opens."""
	user = doc.get("user_id")
	if not user or user == "Administrator" or not doc.has_value_changed("status"):
		return
	meta = frappe.get_meta("User")
	if doc.status == ACTIVE:
		frappe.db.set_value("User", user, {"enabled": 1, **({"xpos_disable_after_shift": 0} if meta.has_field("xpos_disable_after_shift") else {})})
		return
	open_shift = frappe.db.exists("POS Opening Shift", {"user": user, "status": "Open", "docstatus": 1})
	if open_shift and meta.has_field("xpos_disable_after_shift"):
		frappe.db.set_value("User", user, "xpos_disable_after_shift", 1)
		frappe.msgprint(_("{0} has an open shift: the user closes when it is closed.").format(doc.employee_name), alert=True)
	else:
		frappe.db.set_value("User", user, "enabled", 0)


def after_shift_closed(user: str) -> None:
	"""A suspended employee closed their shift: the user closes now."""
	if not user or not frappe.get_meta("User").has_field("xpos_disable_after_shift"):
		return
	if cint(frappe.db.get_value("User", user, "xpos_disable_after_shift")) and not frappe.db.exists(
		"POS Opening Shift", {"user": user, "status": "Open", "docstatus": 1}
	):
		frappe.db.set_value("User", user, {"enabled": 0, "xpos_disable_after_shift": 0})


def on_closing_submit(doc, method=None) -> None:
	opening_user = frappe.db.get_value("POS Opening Shift", doc.get("pos_opening_shift"), "user") if doc.get("pos_opening_shift") else None
	after_shift_closed(opening_user or doc.get("user"))


def allow_login_by_code() -> None:
	"""after_migrate: the login code (username) works on the web sign-in too."""
	try:
		if not cint(frappe.db.get_single_value("System Settings", "allow_login_using_user_name")):
			frappe.db.set_single_value("System Settings", "allow_login_using_user_name", 1)
	except Exception:
		pass
