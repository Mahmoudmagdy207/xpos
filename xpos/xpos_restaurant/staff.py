# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Staff time for the restaurant (on top of Frappe HR).

* Shifts are not assigned in advance: a clock-in picks the shift whose start is nearest (within
  the window in Staff Settings), so the same person can do the day shift today and the night shift
  tomorrow. A night shift that ends after midnight belongs to the day it started.
* Each clock-in/out is an HR "Employee Checkin" (with the shift), and the day gets a one-day
  "Shift Assignment", so Frappe HR's own attendance keeps working.
* Pay is by the hour: only time inside the shift counts. Time before the start or after the end
  becomes a "Staff Overtime" request (when at least the minimum) for the manager to approve.
* A person clocks in only at their own branch.
"""

from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime

DEFAULT_SHIFTS = [
	# (name, start, end)
	("الشيفت الأول", "12:00:00", "22:00:00"),
	("الشيفت التاني", "19:00:00", "05:00:00"),
]


def hr_installed() -> bool:
	return bool(frappe.db.exists("DocType", "Shift Type") and frappe.db.exists("DocType", "Employee Checkin"))


# ------------------------------------------------------------------ setup


def custom_fields() -> dict:
	return {
		"Employee": [
			{
				"fieldname": "xpos_hourly_rate",
				"fieldtype": "Currency",
				"label": "Hourly rate",
				"insert_after": "branch",
			},
			{
				"fieldname": "xpos_pin",
				"fieldtype": "Password",
				"label": "Attendance PIN",
				"description": "The number the employee types on the attendance phone.",
				"insert_after": "xpos_hourly_rate",
			},
			{
				"fieldname": "xpos_meal_item",
				"fieldtype": "Link",
				"options": "Item",
				"label": "Daily meal",
				"description": "Shown to the cashier when the employee clocks in, then taken from stock.",
				"insert_after": "xpos_pin",
			},
			{"fieldname": "xpos_meal_qty", "fieldtype": "Float", "label": "Meal qty", "default": "1", "insert_after": "xpos_meal_item"},
			{"fieldname": "xpos_face", "fieldtype": "Long Text", "label": "Face", "hidden": 1, "insert_after": "xpos_meal_qty"},
			{"fieldname": "xpos_face_photo", "fieldtype": "Attach Image", "label": "Face photo", "read_only": 1, "insert_after": "xpos_face"},
		],
		"Branch": [
			{"fieldname": "xpos_lat", "fieldtype": "Float", "precision": "7", "label": "Latitude", "insert_after": "branch"},
			{"fieldname": "xpos_lng", "fieldtype": "Float", "precision": "7", "label": "Longitude", "insert_after": "xpos_lat"},
			{
				"fieldname": "xpos_radius",
				"fieldtype": "Int",
				"label": "Attendance radius (m)",
				"default": "200",
				"description": "Staff can clock in only within this distance of the branch.",
				"insert_after": "xpos_lng",
			},
		],
		"Employee Checkin": [
			{"fieldname": "xpos_branch", "fieldtype": "Link", "options": "Branch", "label": "Branch", "insert_after": "device_id"},
			{"fieldname": "xpos_photo", "fieldtype": "Attach Image", "label": "Photo", "insert_after": "xpos_branch"},
			{
				"fieldname": "xpos_kind",
				"fieldtype": "Select",
				"options": "Shift\nLeave",
				"default": "Shift",
				"label": "Kind",
				"description": "Leave: stepped out with permission (OUT) and came back (IN); that time is not paid.",
				"insert_after": "xpos_photo",
			},
		],
		"POS Device": [
			{
				"fieldname": "xpos_device_kind",
				"fieldtype": "Select",
				"options": "Till\nAttendance",
				"default": "Till",
				"label": "Kind",
				"insert_after": "device_name",
			},
			{"fieldname": "xpos_branch", "fieldtype": "Link", "options": "Branch", "label": "Branch", "insert_after": "xpos_device_kind"},
		],
	}


def setup() -> None:
	"""Runs after migrate once Frappe HR is installed."""
	if not hr_installed():
		return
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(custom_fields(), ignore_validate=True, update=True)
	# Advances given from the drawer: a payout category booked to an asset account, taken off the
	# salary when the manager approves the month.
	try:
		from xpos.api.staff import _advance_account

		for company in frappe.get_all("Company", pluck="name"):
			account = _advance_account(company)
			for profile in frappe.get_all("POS Profile", filters={"company": company, "disabled": 0}, pluck="name"):
				doc = frappe.get_doc("POS Profile", profile)
				if doc.meta.has_field("allowed_expense_accounts") and account not in {
					r.account for r in doc.get("allowed_expense_accounts") or []
				}:
					doc.append("allowed_expense_accounts", {"account": account})
					doc.save(ignore_permissions=True)
	except Exception:
		frappe.log_error(title="Staff advances payout setup")
	if not frappe.get_all("Shift Type", limit=1):
		for name, start, end in DEFAULT_SHIFTS:
			frappe.get_doc(
				{"doctype": "Shift Type", "__newname": name, "name": name, "start_time": start, "end_time": end}
			).insert(ignore_permissions=True, set_name=name)


# ------------------------------------------------------------------ shift detection


def _settings():
	s = frappe.get_cached_doc("Staff Settings")
	return frappe._dict(
		min_ot=cint(s.min_overtime_minutes or 30),
		multiplier=flt(s.overtime_multiplier or 1) or 1,
		window=flt(s.shift_window_hours or 3) or 3,
	)


def _shift_bounds(shift: dict, day) -> tuple[datetime, datetime]:
	start = get_datetime(f"{day} {shift['start_time']}")
	end = get_datetime(f"{day} {shift['end_time']}")
	if end <= start:  # ends after midnight
		end += timedelta(days=1)
	return start, end


def detect_shift(ts: datetime) -> tuple[str, object] | None:
	"""Shift whose start is nearest to a clock-in time; returns (shift name, shift day)."""
	window = timedelta(hours=_settings().window)
	best = None
	inside = None
	nearest = None
	for st in frappe.get_all("Shift Type", fields=["name", "start_time", "end_time"]):
		for day in (ts.date() - timedelta(days=1), ts.date(), ts.date() + timedelta(days=1)):
			start, end = _shift_bounds(st, day)
			gap = abs(ts - start)
			if nearest is None or gap < nearest[0]:
				nearest = (gap, st.name, day)
			if gap <= window and (best is None or gap < best[0]):
				best = (gap, st.name, day)
			# Very late: still inside a shift (the late minutes show on the Today screen).
			if start <= ts < end and (inside is None or start > inside[0]):
				inside = (start, st.name, day)
	if best:
		return best[1], best[2]
	if inside:
		return inside[1], inside[2]
	# Any other time: the nearest shift (early time waits for approval, late time shows as late).
	return (nearest[1], nearest[2]) if nearest else None


def _ensure_assignment(employee: str, shift: str, day) -> None:
	if frappe.db.exists(
		"Shift Assignment",
		{"employee": employee, "shift_type": shift, "start_date": day, "docstatus": 1},
	):
		return
	company = frappe.db.get_value("Employee", employee, "company")
	doc = frappe.get_doc(
		{
			"doctype": "Shift Assignment",
			"employee": employee,
			"shift_type": shift,
			"company": company,
			"start_date": day,
			"end_date": day,
			"status": "Active",
		}
	)
	doc.flags.ignore_permissions = True
	try:
		doc.insert()
		doc.submit()
	except frappe.ValidationError:
		# Overlapping assignment (e.g. a double shift): the check-in still records the shift.
		frappe.clear_last_message()


# ------------------------------------------------------------------ clock in / out


def state_of(employee: str, ts) -> tuple[str, dict | None, dict | None]:
	"""("off" | "in" | "leave", last punch, first IN of the open shift)."""
	rows = frappe.get_all(
		"Employee Checkin",
		filters={"employee": employee, "time": ["between", [ts - timedelta(hours=20), ts]]},
		fields=["name", "log_type", "shift", "time", "xpos_kind"],
		order_by="time desc",
		limit=30,
	)
	if not rows:
		return "off", None, None
	last = rows[0]
	if last.log_type == "OUT" and last.xpos_kind != "Leave":
		return "off", last, None
	first_in = next((r for r in rows if r.log_type == "IN" and r.xpos_kind != "Leave"), None)
	if not first_in:
		return "off", last, None
	return ("leave" if last.log_type == "OUT" else "in"), last, first_in


ACTIONS = ("in", "out", "leave", "back")


def record(
	employee: str,
	ts=None,
	branch: str | None = None,
	source: str = "App",
	photo: str | None = None,
	action: str | None = None,
) -> dict:
	"""One clock event.

	action: in (start of shift), out (end of shift), leave (step out with permission), back (back
	from permission). Without an action: in when off, out when in, back when on leave.
	"""
	if not hr_installed():
		frappe.throw(_("Install Frappe HR first."))
	ts = get_datetime(ts) if ts else now_datetime()
	emp = frappe.db.get_value("Employee", employee, ["name", "employee_name", "branch", "status"], as_dict=True)
	if not emp or emp.status != "Active":
		frappe.throw(_("Employee not found or not active."))
	if branch and emp.branch and emp.branch != branch:
		frappe.throw(_("{0} works at {1}, not here.").format(emp.employee_name, emp.branch))

	state, _last, first_in = state_of(employee, ts)
	if action not in ACTIONS:
		action = {"off": "in", "in": "out", "leave": "back"}[state]
	if action == "in" and state == "leave":
		action = "back"
	if action == "in" and state == "in":
		frappe.throw(_("{0} is already clocked in.").format(emp.employee_name))
	if action in ("out", "leave") and state == "off":
		frappe.throw(_("{0} is not clocked in.").format(emp.employee_name))
	if action == "leave" and state == "leave":
		frappe.throw(_("{0} is already out on permission.").format(emp.employee_name))
	if action == "back" and state != "leave":
		frappe.throw(_("{0} is not out on permission.").format(emp.employee_name))

	if action == "in":
		found = detect_shift(ts)
		if not found:
			frappe.throw(_("No shift starts around this time."))
		shift, day = found
		_ensure_assignment(employee, shift, day)
	else:
		shift = first_in.shift
		if not shift:
			found = detect_shift(get_datetime(first_in.time))
			shift = found[0] if found else None

	log_type = "IN" if action in ("in", "back") else "OUT"
	checkin = frappe.get_doc(
		{
			"doctype": "Employee Checkin",
			"employee": employee,
			"time": ts,
			"log_type": log_type,
			"shift": shift,
			"device_id": source,
			"xpos_branch": branch or emp.branch,
			"xpos_photo": photo,
			"xpos_kind": "Leave" if action in ("leave", "back") else "Shift",
		}
	)
	checkin.flags.ignore_permissions = True
	checkin.insert()
	# HR may clear the shift when the clock-in is far from the shift start; keep ours.
	if shift and checkin.shift != shift:
		checkin.db_set("shift", shift, update_modified=False)
	if action == "out":
		_overtime_for(employee, shift, first_in.time, ts)
	return {"employee": emp.employee_name, "log_type": log_type, "action": action, "shift": shift, "time": str(ts)}


def _day_of(checkin) -> object:
	"""The shift day of a check-in (a 02:00 clock-in of a night shift belongs to yesterday)."""
	found = detect_shift(get_datetime(checkin.time))
	return found[1] if found else getdate(checkin.time)


def _overtime_for(employee: str, shift: str, time_in, time_out) -> None:
	s = _settings()
	time_in, time_out = get_datetime(time_in), get_datetime(time_out)
	found = detect_shift(time_in)
	day = found[1] if found else time_in.date()
	st = frappe.db.get_value("Shift Type", shift, ["start_time", "end_time"], as_dict=True)
	if not st:
		return
	start, end = _shift_bounds(st, day)
	for kind, minutes in (
		("Before shift", (start - time_in).total_seconds() / 60),
		("After shift", (time_out - end).total_seconds() / 60),
	):
		if minutes >= s.min_ot:
			frappe.get_doc(
				{
					"doctype": "Staff Overtime",
					"employee": employee,
					"attendance_date": day,
					"shift_type": shift,
					"kind": kind,
					"minutes": int(minutes),
					"approved_minutes": int(minutes),
					"multiplier": s.multiplier,
					"status": "Pending",
				}
			).insert(ignore_permissions=True)


def worked_minutes(time_in, time_out, shift: str, day) -> int:
	"""Paid minutes: only the part inside the shift."""
	st = frappe.db.get_value("Shift Type", shift, ["start_time", "end_time"], as_dict=True)
	if not st or not time_in or not time_out:
		return 0
	start, end = _shift_bounds(st, day)
	a, b = max(get_datetime(time_in), start), min(get_datetime(time_out), end)
	return max(int((b - a).total_seconds() / 60), 0)
