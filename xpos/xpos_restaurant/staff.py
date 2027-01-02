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


def works_at(employee: str, branch: str | None) -> bool:
	"""The employee's own branch, or one of the other branches the manager allowed."""
	if not branch:
		return True
	main = frappe.db.get_value("Employee", employee, "branch")
	if main == branch:
		return True
	return bool(frappe.db.exists("Staff Branch", {"parent": employee, "parenttype": "Employee", "branch": branch}))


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
			# Always this meal (e.g. does not eat chicken), not the branch's meal of the day.
			{"fieldname": "xpos_meal_fixed", "fieldtype": "Check", "label": "Always this meal", "insert_after": "xpos_meal_qty"},
			{"fieldname": "xpos_face", "fieldtype": "Long Text", "label": "Face", "hidden": 1, "insert_after": "xpos_meal_qty"},
			{
				"fieldname": "xpos_other_branches",
				"fieldtype": "Table MultiSelect",
				"options": "Staff Branch",
				"label": "Also works at",
				"description": "Other branches where this employee may clock in.",
				"insert_after": "branch",
			},
			{"fieldname": "xpos_face_photo", "fieldtype": "Attach Image", "label": "Face photo", "read_only": 1, "insert_after": "xpos_face"},
			{
				"fieldname": "xpos_shift_hours",
				"fieldtype": "Float",
				"label": "Day length (hours)",
				"description": "Paid normally up to this; more waits in Overtime. Empty: the shift's length.",
				"insert_after": "xpos_hourly_rate",
			},
			{"fieldname": "xpos_allowed_absence", "fieldtype": "Int", "label": "Days off allowed a month", "insert_after": "xpos_shift_hours"},
			{
				"fieldname": "xpos_weekly_off",
				"fieldtype": "Data",
				"label": "Weekly days off",
				"description": "Not counted as absence (e.g. Friday).",
				"insert_after": "xpos_allowed_absence",
			},
			{"fieldname": "xpos_count_early", "fieldtype": "Check", "label": "Count arriving early", "insert_after": "xpos_weekly_off"},
			# Every punch of the day is one shift: from the first to the last (wrong / repeated
			# punches in between don't matter; two shifts the same day count as one).
			{"fieldname": "xpos_first_last", "fieldtype": "Check", "label": "Count from the first punch to the last", "insert_after": "xpos_count_early"},
		],
		"Shift Type": [
			{
				"fieldname": "xpos_branch",
				"fieldtype": "Link",
				"options": "Branch",
				"label": "Branch",
				"description": "Leave empty if every branch works this shift.",
				"insert_after": "end_time",
			},
			{
				"fieldname": "xpos_special_section",
				"fieldtype": "Section Break",
				"label": "Special days",
				"insert_after": "end_time",
			},
			{
				"fieldname": "xpos_from_date",
				"fieldtype": "Date",
				"label": "Only from",
				"description": "Leave empty for a normal shift. Set dates for a special shift (Ramadan, holidays): on those days only the special shifts are used.",
				"insert_after": "xpos_special_section",
			},
			{"fieldname": "xpos_to_date", "fieldtype": "Date", "label": "Until", "insert_after": "xpos_from_date"},
		],
		"Branch": [
			# The staff meal of each weekday and of special dates (JSON, from the Staff Meals screen).
			{"fieldname": "xpos_meal_plan", "fieldtype": "Long Text", "label": "Staff meal plan", "hidden": 1, "insert_after": "branch"},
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
			{
				"fieldname": "xpos_code",
				"fieldtype": "Data",
				"label": "Branch code",
				"description": "Short code before each cashier device's number: BR01-POS01.",
				"insert_after": "xpos_radius",
			},
			{
				"fieldname": "xpos_area",
				"fieldtype": "Long Text",
				"label": "Attendance area (drawn)",
				"description": "Corners drawn on the map: staff clock in only inside it (instead of the radius).",
				"insert_after": "xpos_radius",
				"hidden": 1,
			},
			{"fieldname": "xpos_phone", "fieldtype": "Data", "label": "Branch phone (on the receipt)", "insert_after": "xpos_radius"},
			{"fieldname": "xpos_address", "fieldtype": "Small Text", "label": "Branch address (on the receipt)", "insert_after": "xpos_phone"},
		],
		"Employee Checkin": [
			{"fieldname": "xpos_branch", "fieldtype": "Link", "options": "Branch", "label": "Branch", "insert_after": "device_id"},
			{"fieldname": "xpos_count_early", "fieldtype": "Check", "label": "Count arriving early (this day)", "insert_after": "xpos_branch"},
			{"fieldname": "xpos_manual_by", "fieldtype": "Link", "options": "User", "label": "Added by hand by", "read_only": 1, "insert_after": "xpos_count_early"},
			{"fieldname": "xpos_manual_reason", "fieldtype": "Small Text", "label": "Why added by hand", "read_only": 1, "insert_after": "xpos_manual_by"},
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


def shifts_on(day, branch: str | None = None) -> list:
	"""Shifts in use on a day (at a branch): the special shifts covering that day, else the normal
	ones. A shift with a branch is only that branch's; one without is everyone's."""
	fields = ["name", "start_time", "end_time"]
	meta = frappe.get_meta("Shift Type")
	if meta.has_field("xpos_branch"):
		fields.append("xpos_branch")
	if not meta.has_field("xpos_from_date"):
		return _for_branch(frappe.get_all("Shift Type", fields=fields), branch)
	rows = _for_branch(frappe.get_all("Shift Type", fields=[*fields, "xpos_from_date", "xpos_to_date"]), branch)
	special = [
		r for r in rows
		if r.xpos_from_date and getdate(r.xpos_from_date) <= getdate(day) <= getdate(r.xpos_to_date or r.xpos_from_date)
	]
	return special or [r for r in rows if not r.xpos_from_date]


def _for_branch(rows: list, branch: str | None) -> list:
	if not branch:
		return [r for r in rows if not r.get("xpos_branch")] or rows
	own = [r for r in rows if r.get("xpos_branch") == branch]
	return own or [r for r in rows if not r.get("xpos_branch")]


def _shifts_around(ts, branch: str | None = None) -> list:
	return [
		(st, day)
		for day in (ts.date() - timedelta(days=1), ts.date(), ts.date() + timedelta(days=1))
		for st in shifts_on(day, branch)
	]


def detect_shift(ts: datetime, branch: str | None = None) -> tuple[str, object] | None:
	"""Shift whose start is nearest to a clock-in time; returns (shift name, shift day)."""
	window = timedelta(hours=_settings().window)
	best = None
	inside = None
	nearest = None
	for st, day in _shifts_around(ts, branch):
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


SESSION_HOURS = 16  # punches within 16 hours of a shift's first punch belong to that shift


def first_last(employee: str) -> bool:
	"""The owner set this employee to count from the first punch to the last."""
	return bool(frappe.get_meta("Employee").has_field("xpos_first_last") and cint(frappe.db.get_value("Employee", employee, "xpos_first_last")))


def session_of(employee: str, ts) -> list:
	"""Punches of the shift that is open at ts (oldest first), or [] when none."""
	fl = first_last(employee)
	rows = frappe.get_all(
		"Employee Checkin",
		filters={"employee": employee, "time": ["between", [ts - timedelta(hours=SESSION_HOURS * 2), ts]]},
		fields=["name", "log_type", "shift", "time", "xpos_kind"]
		+ [f for f in ("xpos_branch", "xpos_count_early") if frappe.get_meta("Employee Checkin").has_field(f)],
		order_by="time asc",
	)
	session = []
	prev_end = None
	for r in rows:
		if not session or new_session(session, get_datetime(r.time), fl, prev_end=prev_end):
			prev_end = session[-1].time if session else None
			session = [r]
		else:
			session.append(r)
	if session and new_session(session, ts, fl, prev_end=prev_end):
		return []
	return session


GAP_AFTER_OUT_HOURS = 4  # a punch this long after a clock-out starts the next shift


ANCHOR_HOURS = 4  # a first punch this close to a shift start is that shift's start
AFTER_END_HOURS = 5  # a punch this long after the shift's end starts another shift
EXIT_BEFORE_HOURS = 2  # a punch from this long before a shift's end ...
EXIT_AFTER_HOURS = 3  # ... to this long after it, far from any start, is that shift's leaving
STRAY_HOURS = 8  # a lone punch this soon after the last shift ended is a stray one


def _bounds_around(ts, branch: str | None) -> list:
	"""(shift name, start, end) of the shifts of the day before, the day and the day after."""
	cache = getattr(frappe.local, "xpos_shift_bounds", None)
	if cache is None:
		cache = frappe.local.xpos_shift_bounds = {}
	key = (str(ts.date()), branch or "")
	if key not in cache:
		cache[key] = [(st.name, *_shift_bounds(st, day)) for st, day in _shifts_around(ts, branch)]
	return cache[key]


def shift_started(ts, branch: str | None = None, hours: float = ANCHOR_HOURS):
	"""The shift whose start is nearest to ts, if within `hours` (name, start, end), else None."""
	ts = get_datetime(ts)
	best = None
	for name, start, end in _bounds_around(ts, branch):
		gap = abs((ts - start).total_seconds())
		if gap <= hours * 3600 and (best is None or gap < best[0]):
			best = (gap, name, start, end)
	return best[1:] if best else None


def exit_shift(ts, branch: str | None = None):
	"""The shift a punch at ts is the leaving of (name, start, end): near that shift's end and far
	from every shift's start (e.g. 05:20 of a 19:00-05:00 shift). None otherwise."""
	ts = get_datetime(ts)
	bounds = _bounds_around(ts, branch)
	if any(abs((ts - start).total_seconds()) <= EXIT_AFTER_HOURS * 3600 for _n, start, _e in bounds):
		return None
	best = None
	for name, start, end in bounds:
		if end - timedelta(hours=EXIT_BEFORE_HOURS) <= ts <= end + timedelta(hours=EXIT_AFTER_HOURS):
			gap = abs((ts - end).total_seconds())
			if best is None or gap < best[0]:
				best = (gap, name, start, end)
	return best[1:] if best else None


def _first_last_splits(session: list, ts, branch: str | None, prev_end=None) -> bool:
	""""First to last" employees (the device doesn't say in or out): the shift's times decide
	where one shift ends, not only the 16 hours."""
	first_t = get_datetime(session[0].time)
	anchor = shift_started(first_t, branch)
	# Long after the end of the shift it started: a punch at noon isn't last night's leaving.
	if anchor and ts > anchor[2] + timedelta(hours=AFTER_END_HOURS):
		return True
	if len(session) == 1 and ts - first_t >= timedelta(hours=ANCHOR_HOURS):
		# A lone leaving punch (05:20 after a night shift) doesn't start the next shift, unless ts
		# is the leaving of a shift that starts near it (22:08 then 05:20: a late night shift).
		if exit_shift(first_t, branch):
			ends = exit_shift(ts, branch)
			if not (ends and abs((first_t - ends[1]).total_seconds()) <= ANCHOR_HOURS * 3600):
				return True
		near = shift_started(ts, branch, hours=2)
		# A lone punch at no shift's start (01:17 after a long day), then one at a shift's start.
		if near and not anchor and not exit_shift(first_t, branch) and ts - first_t >= timedelta(hours=6):
			return True
		# A stray punch soon after a shift ended, then a punch at a shift's start: two things.
		if near and prev_end and first_t - get_datetime(prev_end) <= timedelta(hours=STRAY_HOURS) and (not anchor or anchor[1] != near[1]):
			return True
	return False


def new_session(session: list, ts, first_last: bool = False, branch: str | None = None, prev_end=None) -> bool:
	"""Whether a punch at ts starts a new shift after these punches: too long after the shift's
	first punch, or a while after it was clocked out (a shift ended; not out on permission).
	"First to last" employees: by the shift times (the in / out on their punches isn't used)."""
	if ts - get_datetime(session[0].time) > timedelta(hours=SESSION_HOURS):
		return True
	if first_last:
		return _first_last_splits(session, ts, branch or session[0].get("xpos_branch"), prev_end)
	last = session[-1]
	return (
		last.log_type == "OUT"
		and last.get("xpos_kind") != "Leave"
		and ts - get_datetime(last.time) >= timedelta(hours=GAP_AFTER_OUT_HOURS)
	)


def state_of(employee: str, ts) -> tuple[str, dict | None, dict | None]:
	"""("off" | "in" | "leave" | "out", last punch, first punch of the open shift)."""
	session = session_of(employee, ts)
	if not session:
		return "off", None, None
	last = session[-1]
	if last.log_type == "OUT":
		return ("leave" if last.xpos_kind == "Leave" else "out"), last, session[0]
	return "in", last, session[0]


ACTIONS = ("in", "out", "leave", "back")


def record(
	employee: str,
	ts=None,
	branch: str | None = None,
	source: str = "App",
	photo: str | None = None,
	action: str | None = None,
) -> dict:
	"""One clock event the employee chose: in, out (end of day), leave (step out with permission),
	back (back from permission). Without an action (PIN, old phones): in when off, back when on
	permission, else out. The shift always runs from its first punch to its last."""
	if not hr_installed():
		frappe.throw(_("Install Frappe HR first."))
	ts = get_datetime(ts) if ts else now_datetime()
	emp = frappe.db.get_value("Employee", employee, ["name", "employee_name", "branch", "status"], as_dict=True)
	if not emp or emp.status != "Active":
		frappe.throw(_("Employee not found or not active."))
	if branch and not emp.branch:
		frappe.throw(_("{0} has no branch yet. The manager sets it in Staff.").format(emp.employee_name))
	if branch and not works_at(employee, branch):
		frappe.throw(_("{0} works at {1}, not here.").format(emp.employee_name, emp.branch))

	state, _last, first = state_of(employee, ts)
	if action not in ACTIONS:
		action = {"off": "in", "in": "out", "leave": "back", "out": "in"}[state]
	if state == "off" and action != "in":
		action = "in"  # the first punch of a shift is its start, whatever was pressed

	if first:
		shift = first.shift
		if not shift:
			found = detect_shift(get_datetime(first.time), branch or emp.branch)
			shift = found[0] if found else None
	else:
		found = detect_shift(ts, branch or emp.branch)
		if not found:
			frappe.throw(_("No shift starts around this time."))
		shift, day = found
		_ensure_assignment(employee, shift, day)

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
	if action == "out" and first:
		from xpos.xpos_restaurant import attendance_rules as R

		R.overtime_for(employee, session_of(employee, ts + timedelta(seconds=1)))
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
	frappe.db.delete(
		"Staff Overtime", {"employee": employee, "attendance_date": day, "shift_type": shift, "status": "Pending"}
	)
	decided = set(
		frappe.get_all(
			"Staff Overtime",
			filters={"employee": employee, "attendance_date": day, "shift_type": shift, "status": ["!=", "Pending"]},
			pluck="kind",
		)
	)
	for kind, minutes in (
		("Before shift", (start - time_in).total_seconds() / 60),
		("After shift", (time_out - end).total_seconds() / 60),
	):
		if minutes >= s.min_ot and kind not in decided:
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
