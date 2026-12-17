# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Clocking in and out.

* The attendance phone (a separate Android app, /xpos-attendance) is linked once to a branch by a
  manager; it gets its own key that can only clock people in that branch. An employee types their
  PIN, the phone takes a photo.
* Fingerprint punches exported from iVMS are uploaded by the desktop till (import_punches).
* On the first clock-in of a shift, the employee's daily meal waits for the cashier (Staff Meal).
"""

import base64
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime, nowdate

from xpos.xpos_restaurant import staff as S

ATT_ROLE = "XPOS Attendance"
MANAGER_ROLES = {"System Manager", "Restaurant Manager", "HR Manager"}
KIOSK_METHODS = {"xpos.api.attendance.kiosk_info", "xpos.api.attendance.clock"}
REPEAT_MINUTES = 3


# ------------------------------------------------------------------ the kiosk key


def _is_kiosk(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user in (None, "", "Guest", "Administrator"):
		return False
	roles = set(frappe.get_roles(user))
	return ATT_ROLE in roles and not (roles & MANAGER_ROLES)


def guard():
	"""auth hook: the attendance key can clock people in, nothing else."""
	if not _is_kiosk():
		return
	frappe.local.lang = "ar"  # the attendance phone speaks Arabic
	path = (getattr(frappe.request, "path", "") or "").rstrip("/")
	if path.startswith("/api/method/") and path[len("/api/method/") :] in KIOSK_METHODS:
		return
	raise frappe.PermissionError(_("This key only clocks staff in and out."))


def _setup_role():
	if not frappe.db.exists("Role", ATT_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": ATT_ROLE, "desk_access": 0}).insert(ignore_permissions=True)


@frappe.whitelist(methods=["GET"])
def get_branches() -> list[str]:
	if not set(frappe.get_roles()) & MANAGER_ROLES:
		frappe.throw(_("Sign in with a manager account."), frappe.PermissionError)
	return frappe.get_all("Branch", pluck="name", order_by="name asc")


@frappe.whitelist(methods=["GET"])
def link_kiosk(branch: str) -> dict:
	"""A manager signs in once on the attendance phone; the phone gets a key for its branch.
	GET on purpose: the page holds a fresh session but no CSRF token."""
	if not set(frappe.get_roles()) & MANAGER_ROLES:
		frappe.throw(_("Sign in with a manager account."), frappe.PermissionError)
	branch = (branch or "").strip()
	if not branch:
		frappe.throw(_("Choose the branch."))
	if not frappe.db.exists("Branch", branch):
		frappe.get_doc({"doctype": "Branch", "branch": branch}).insert(ignore_permissions=True)
	_setup_role()
	import hashlib

	email = f"attendance-{hashlib.sha1(branch.encode()).hexdigest()[:10]}@kak.local"
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
	else:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": f"Attendance {branch}",
				"user_type": "System User",
				"send_welcome_email": 0,
				"enabled": 1,
				"roles": [{"role": ATT_ROLE}],
			}
		)
		user.insert(ignore_permissions=True)
	secret = frappe.generate_hash(length=15)
	if not user.api_key:
		user.api_key = frappe.generate_hash(length=15)
	user.api_secret = secret
	user.location = branch
	user.enabled = 1
	user.save(ignore_permissions=True)
	frappe.db.commit()
	return {"api_key": user.api_key, "api_secret": secret, "branch": branch}


def _kiosk_branch() -> str:
	branch = frappe.db.get_value("User", frappe.session.user, "location")
	if not branch:
		frappe.throw(_("Link this phone to a branch again."))
	return branch


@frappe.whitelist()
def kiosk_info() -> dict:
	return {"branch": _kiosk_branch(), "now": str(now_datetime())}


# ------------------------------------------------------------------ clocking


def _find_by_pin(pin: str, branch: str) -> str | None:
	from frappe.utils.password import get_decrypted_password

	for emp in frappe.get_all("Employee", filters={"status": "Active"}, fields=["name", "branch"]):
		if branch and emp.branch and emp.branch != branch:
			continue
		if get_decrypted_password("Employee", emp.name, "xpos_pin", raise_exception=False) == pin:
			return emp.name
	return None


def _recent(employee: str, ts) -> bool:
	return bool(
		frappe.db.exists(
			"Employee Checkin",
			{"employee": employee, "time": ["between", [ts - timedelta(minutes=REPEAT_MINUTES), ts + timedelta(minutes=REPEAT_MINUTES)]]},
		)
	)


def _save_photo(photo: str | None, employee: str) -> str | None:
	if not photo or "," not in photo:
		return None
	try:
		content = base64.b64decode(photo.split(",", 1)[1])
	except Exception:
		return None
	if len(content) > 2_000_000:
		return None
	f = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"clock-{frappe.scrub(employee)}-{now_datetime():%Y%m%d%H%M%S}.jpg",
			"content": content,
			"is_private": 1,
		}
	)
	f.flags.ignore_permissions = True
	f.insert()
	return f.file_url


def queue_meal(employee: str, ts, branch: str | None = None) -> str | None:
	"""The employee's daily meal waits for the cashier (once per day)."""
	item, qty, emp_branch = frappe.db.get_value("Employee", employee, ["xpos_meal_item", "xpos_meal_qty", "branch"]) or (None, 0, None)
	if not item:
		return None
	day = getdate(ts)
	if frappe.db.exists("Staff Meal", {"employee": employee, "meal_date": day}):
		return None
	frappe.get_doc(
		{
			"doctype": "Staff Meal",
			"employee": employee,
			"branch": branch or emp_branch,
			"meal_date": day,
			"item": item,
			"qty": flt(qty) or 1,
			"status": "Waiting",
		}
	).insert(ignore_permissions=True)
	return frappe.db.get_value("Item", item, "item_name") or item


@frappe.whitelist(methods=["POST"])
def clock(pin: str, photo: str | None = None) -> dict:
	"""The employee types their PIN on the attendance phone."""
	if not _is_kiosk() and not set(frappe.get_roles()) & MANAGER_ROLES:
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	branch = _kiosk_branch() if _is_kiosk() else None
	tries_key = f"xpos_att_tries:{frappe.session.user}"
	tries = cint(frappe.cache.get_value(tries_key))
	if tries >= 5:
		frappe.throw(_("Too many wrong PINs. Wait 5 minutes."))
	pin = "".join(c for c in str(pin or "") if c.isdigit())
	employee = _find_by_pin(pin, branch) if pin else None
	if not employee:
		frappe.cache.set_value(tries_key, tries + 1, expires_in_sec=300)
		frappe.throw(_("Wrong PIN."))
	frappe.cache.delete_value(tries_key)
	ts = now_datetime()
	name = frappe.db.get_value("Employee", employee, "employee_name")
	if _recent(employee, ts):
		return {"employee": name, "repeat": True}
	result = S.record(employee, ts, branch, "Attendance phone", _save_photo(photo, employee))
	if result["log_type"] == "IN":
		result["meal"] = queue_meal(employee, ts, branch)
	return result


# ------------------------------------------------------------------ fingerprint punches (iVMS)


@frappe.whitelist(methods=["POST"])
def import_punches(rows) -> dict:
	"""Punches read from the iVMS export folder by the desktop till: [{id, time}], id = the
	employee's fingerprint ID (Employee "Attendance Device ID")."""
	from xpos.xpos_restaurant.device_key import is_device_key_user

	if not (is_device_key_user() or set(frappe.get_roles()) & MANAGER_ROLES):
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	rows = frappe.parse_json(rows) if isinstance(rows, str) else (rows or [])
	ids = {
		str(e.attendance_device_id).strip(): e.name
		for e in frappe.get_all("Employee", filters={"status": "Active", "attendance_device_id": ["is", "set"]}, fields=["name", "attendance_device_id"])
	}
	punches = []
	for r in rows[:5000]:
		emp = ids.get(str(r.get("id") or "").strip())
		try:
			ts = get_datetime(r.get("time"))
		except Exception:
			ts = None
		if emp and ts:
			punches.append((ts, emp))
	punches.sort()
	added = skipped = 0
	unknown = len(rows) - len(punches)
	errors = []
	today = getdate(nowdate())
	for ts, emp in punches:
		if ts > now_datetime() + timedelta(minutes=5) or _recent(emp, ts):
			skipped += 1
			continue
		try:
			result = S.record(emp, ts, None, "Fingerprint")
			if result["log_type"] == "IN" and getdate(ts) >= today - timedelta(days=0):
				queue_meal(emp, ts)
			added += 1
		except Exception as e:
			errors.append(f"{emp} {ts}: {frappe.utils.strip_html(str(e))[:120]}")
			frappe.clear_last_message()
	return {"added": added, "skipped": skipped, "unknown": unknown, "errors": errors[:20]}
