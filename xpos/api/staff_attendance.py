"""An employee's month, day by day (Staff > Employee month), and punches added / removed by hand.

Adding or removing a punch is for the owner, the admin, or a job with "Add or delete punches by
hand"; each hand-made punch keeps who added it and why.
"""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, getdate, now_datetime, nowdate

from xpos.xpos_restaurant import attendance_rules as R


def _view() -> None:
	from xpos.api.staff import _guard

	_guard(False, "attendance")


def _edit() -> None:
	from xpos.xpos_restaurant.access import require
	from xpos.xpos_restaurant.owner import is_owner

	require(
		"attendance_edit",
		True,
		lambda: is_owner() or "System Manager" in frappe.get_roles(),
		_("Only the owner, the admin or someone given the power changes punches."),
	)


def _month_bounds(month: str):
	from xpos.api.staff import _month_bounds

	return _month_bounds(month)


@frappe.whitelist()
def employee_month(employee: str, month: str | None = None) -> dict:
	_view()
	month = month or nowdate()[:7]
	start, end = _month_bounds(month)
	rules = R.employee_rules(employee)
	rows = R.sessions(employee, start, end, rules)
	money = R.month_money(employee, start, end, rows, rules)
	kept = R.frozen(employee, month)
	if kept and kept.get("rate") is not None:
		rules.rate = kept["rate"]  # the rate it was paid at
	s = R.settings()
	ot = {
		(str(o.attendance_date), o.shift_type): o
		for o in frappe.get_all(
			"Staff Overtime",
			filters={"employee": employee, "attendance_date": ["between", [start, end]]},
			fields=["attendance_date", "shift_type", "status", "minutes", "approved_minutes"],
		)
	}
	users: dict = {}

	def uname(u):
		if u and u not in users:
			users[u] = frappe.db.get_value("User", u, "full_name") or u
		return users.get(u, "") if u else ""

	by_day: dict = {}
	for r in rows:
		o = ot.get((str(r["day"]), r["shift"]))
		by_day.setdefault(str(r["day"]), []).append(
			{
				"in": str(r["in"] or "")[11:16],
				"out": str(r["out"] or "")[11:16],
				"out_day": str(r["out"] or "")[:10],
				"shift": r["shift"],
				"shift_start": str(r["shift_start"] or "")[11:16],
				"late": r["late"],
				"early": r["early"],
				"stayed": r["stayed"],
				"required": r["required"],
				"minutes": r["minutes"],
				"extra": r["extra"],
				"leave_minutes": r["leave_minutes"],
				"status": r["status"],
				"count_early": r["count_early"],
				"overtime": {"status": o.status, "minutes": o.approved_minutes or o.minutes} if o else None,
				"punches": [
					{
						"name": p.name,
						"time": str(p.time)[:16],
						"log_type": p.log_type,
						"kind": p.get("xpos_kind") or "",
						"source": p.get("device_id") or "",
						"manual_by": uname(p.get("xpos_manual_by")),
						"reason": p.get("xpos_manual_reason") or "",
					}
					for p in r["punches"]
				],
			}
		)
	days = []
	d = getdate(start)
	absent = set(money["absent_days"])
	while d <= getdate(end):
		key = str(d)
		days.append(
			{
				"date": key,
				"weekday": R.WEEKDAYS[d.weekday()],
				"sessions": by_day.get(key, []),
				"absent": key in absent,
				"day_off": R.WEEKDAYS[d.weekday()] in rules.weekly_off,
			}
		)
		d += timedelta(days=1)
	done = [r for r in rows if r["status"] == "Complete"]
	from xpos.xpos_restaurant.access import can_see_pay

	pay = can_see_pay()
	if not pay:
		for k in ("late_deduction", "absence_pay", "absence_deduction"):
			money[k] = None
		rules.rate = None
	return {
		"month": month,
		"employee": employee,
		# Approved month: shown as approved; "changed" if the owner changed punches afterwards.
		"frozen": 1 if kept else 0,
		"changed_after": cint((kept or {}).get("changed_after")),
		"employee_name": frappe.db.get_value("Employee", employee, "employee_name"),
		"rules": {
			"rate": rules.rate,
			"shift_hours": rules.shift_hours,
			"allowed_absence": rules.allowed_absence,
			"weekly_off": sorted(rules.weekly_off, key=R.WEEKDAYS.index),
			"count_early": rules.count_early,
			"late_deduct": s.late_deduct,
			"late_grace": s.late_grace,
		},
		"days": days,
		"totals": {
			"days_worked": len({str(r["day"]) for r in rows}),
			"hours": round(sum(r["minutes"] for r in rows) / 60, 2),
			"stayed": round(sum(r["stayed"] for r in done) / 60, 2),
			"extra": round(sum(r["extra"] for r in done) / 60, 2),
			"late_times": len([r for r in rows if r["late"] > 0]),
			"missing": len([r for r in rows if r["status"] in ("Missing in", "Missing out")]),
			**money,
			"absent": len(money["absent_days"]),
		},
		"can_edit": _can_edit(),
		"can_approve": _can_approve(),
		"locked": _locked(employee, month),
		"can_see_pay": pay,
		"is_owner": bool(__import__("xpos.xpos_restaurant.owner", fromlist=["is_owner"]).is_owner()),
	}


def _can_edit() -> bool:
	try:
		_edit()
		return True
	except frappe.PermissionError:
		return False


def _can_approve() -> bool:
	try:
		from xpos.api.staff import _guard

		_guard(True, "overtime_approve")
		return True
	except frappe.PermissionError:
		return False


def _locked(employee: str, month: str) -> bool:
	"""The month's salaries are approved: only the owner changes its punches now."""
	branch = frappe.db.get_value("Employee", employee, "branch") or ""
	return bool(frappe.db.exists("Staff Payroll", {"month": month, "branch": ["in", [branch, ""]], "status": "Approved"}))


def _check_lock(employee: str, ts) -> None:
	from xpos.xpos_restaurant.owner import is_owner

	if _locked(employee, str(get_datetime(ts))[:7]) and not is_owner():
		frappe.throw(_("The salaries of this month are approved: only the owner changes its punches."), frappe.PermissionError)


def _log(action: str, employee: str, ts, log_type: str, reason: str, punch: str = "") -> None:
	"""Every punch added or deleted by hand (Staff > Employee month > Changes by hand)."""
	frappe.get_doc(
		{
			"doctype": "XPOS Print Log",
			"kind": "Punch by hand",
			"user": frappe.session.user,
			"invoice": employee,
			"at": now_datetime(),
			"details": f"{action} · {log_type} {str(ts)[:16]} · {reason}"[:500],
		}
	).insert(ignore_permissions=True)


@frappe.whitelist()
def manual_log(month: str | None = None) -> list[dict]:
	_view()
	month = month or nowdate()[:7]
	start, end = _month_bounds(month)
	rows = frappe.get_all(
		"XPOS Print Log",
		filters={"kind": "Punch by hand", "at": ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]]},
		fields=["user", "invoice", "at", "details"],
		order_by="at desc",
		limit_page_length=500,
	)
	names: dict = {}
	for r in rows:
		r["employee_name"] = frappe.db.get_value("Employee", r.invoice, "employee_name") or r.invoice
		if r.user not in names:
			names[r.user] = frappe.db.get_value("User", r.user, "full_name") or r.user
		r["user_name"] = names[r.user]
		r["at"] = str(r.at)[:16]
	return rows


def _refreeze(employee: str, month: str) -> None:
	"""The owner changed a punch in an approved month: that employee's attendance in the kept
	month is counted again and marked "changed after approval" (the salary paid stays)."""
	import json

	for p in frappe.get_all("Staff Payroll", filters={"month": month, "status": "Approved"}, fields=["name", "xpos_snapshot"]):
		try:
			snap = json.loads(p.xpos_snapshot or "{}")
		except Exception:
			continue
		if employee not in (snap.get("attendance") or {}):
			continue
		frappe.local.xpos_frozen_months = {}
		fresh = R.employee_snapshot(employee, month)
		fresh["changed_after"] = 1
		fresh["changed_by"] = frappe.session.user
		fresh["changed_at"] = str(frappe.utils.now_datetime())
		snap["attendance"][employee] = fresh
		frappe.db.set_value("Staff Payroll", p.name, "xpos_snapshot", json.dumps(snap, ensure_ascii=False, default=str), update_modified=False)
		frappe.local.xpos_frozen_months = {}


def _recount(employee: str, ts) -> None:
	"""Refresh the overtime of the shift a punch belongs to."""
	ts = get_datetime(ts)
	rows = R.sessions(employee, ts.date() - timedelta(days=2), ts.date() + timedelta(days=1), live=True)
	_refreeze(employee, str(ts)[:7])
	best = None
	for r in rows:
		t0, t1 = get_datetime(r["punches"][0].time), get_datetime(r["punches"][-1].time)
		gap = 0 if t0 <= ts <= t1 else min(abs((ts - t0).total_seconds()), abs((ts - t1).total_seconds()))
		if best is None or gap < best[0]:
			best = (gap, r)
	if best and best[0] < 16 * 3600:
		R.overtime_for(employee, best[1]["punches"])


@frappe.whitelist(methods=["POST"])
def add_punch(employee: str, time: str, log_type: str, reason: str = "") -> dict:
	"""A clock-in / clock-out the employee forgot, typed by hand (kept as such, with who and why)."""
	_edit()
	if log_type not in ("IN", "OUT"):
		frappe.throw(_("Choose in or out."))
	if not (reason or "").strip():
		frappe.throw(_("Write why it is added by hand."))
	ts = get_datetime(time)
	_check_lock(employee, ts)
	emp = frappe.db.get_value("Employee", employee, ["name", "branch"], as_dict=True)
	if not emp:
		frappe.throw(_("Employee not found or not active."))
	shift, _start, _end = R.nearest_shift(ts, emp.branch)
	doc = frappe.get_doc(
		{
			"doctype": "Employee Checkin",
			"employee": employee,
			"time": ts,
			"log_type": log_type,
			"shift": shift,
			"device_id": "Manual",
			"xpos_branch": emp.branch,
			"xpos_kind": "Shift",
			"xpos_manual_by": frappe.session.user,
			"xpos_manual_reason": reason.strip()[:300],
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	if shift and doc.shift != shift:
		doc.db_set("shift", shift, update_modified=False)
	_recount(employee, ts)
	_log("Added", employee, ts, log_type, reason.strip())
	# A clock-in added by hand for today gets the day's meal too (Staff Settings: on by default).
	meal = None
	from xpos.api.attendance import meal_day

	if log_type == "IN" and meal_day(ts) == meal_day(now_datetime()):
		settings = frappe.get_single("Staff Settings")
		if not settings.meta.has_field("meal_on_manual_punch") or cint(settings.get("meal_on_manual_punch")):
			from xpos.api.attendance import queue_meal

			meal = queue_meal(employee, ts, emp.branch, shift)
	return {"name": doc.name, "meal": meal}


@frappe.whitelist(methods=["POST"])
def delete_punch(name: str, reason: str = "") -> dict:
	"""A wrong punch removed (kept in the employee's history as a comment)."""
	_edit()
	if not (reason or "").strip():
		frappe.throw(_("Write why it is deleted."))
	c = frappe.db.get_value("Employee Checkin", name, ["employee", "time", "log_type", "device_id"], as_dict=True)
	if not c:
		frappe.throw(_("Not found."))
	_check_lock(c.employee, c.time)
	frappe.delete_doc("Employee Checkin", name, force=1, ignore_permissions=True)
	_log("Deleted", c.employee, c.time, c.log_type, reason.strip())
	frappe.get_doc("Employee", c.employee).add_comment(
		"Info", _("Punch {0} {1} ({2}) deleted by {3}: {4}").format(c.log_type, c.time, c.device_id or "", frappe.session.user, reason.strip()[:300])
	)
	_recount(c.employee, c.time)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def set_count_early(name: str, value: int = 1) -> dict:
	"""Count the early arrival of this day (an exception), set on the shift's first punch."""
	from xpos.api.staff import _guard

	_guard(True, "overtime_approve")
	c = frappe.db.get_value("Employee Checkin", name, ["employee", "time"], as_dict=True)
	if not c:
		frappe.throw(_("Not found."))
	frappe.db.set_value("Employee Checkin", name, "xpos_count_early", 1 if cint(value) else 0)
	_recount(c.employee, c.time)
	return {"ok": True}


@frappe.whitelist()
def all_month(month: str | None = None, branch: str | None = None) -> list[dict]:
	"""Every employee's month in one table (click one for the day by day)."""
	_view()
	from xpos.api.staff import _scope

	month = month or nowdate()[:7]
	start, end = _month_bounds(month)
	scope = _scope(branch)
	filters = {"status": "Active", **({"branch": scope} if scope else {})}
	out = []
	for emp in frappe.get_all("Employee", filters=filters, fields=["name", "employee_name", "branch"], order_by="employee_name asc"):
		rules = R.employee_rules(emp.name)
		rows = R.sessions(emp.name, start, end, rules)
		money = R.month_money(emp.name, start, end, rows, rules)
		out.append(
			{
				**emp,
				"days_worked": len({str(r["day"]) for r in rows}),
				"hours": round(sum(r["minutes"] for r in rows) / 60, 2),
				"late_times": len([r for r in rows if r["late"] > 0]),
				"late_minutes": money["late_minutes"],
				"absent": len(money["absent_days"]),
				"allowed_absence": money["allowed_absence"],
				"missing": len([r for r in rows if r["status"] in ("Missing in", "Missing out")]),
				"overtime_waiting": frappe.db.count("Staff Overtime", {"employee": emp.name, "status": "Pending", "attendance_date": ["between", [start, end]]}),
			}
		)
	return out


@frappe.whitelist()
def missing_recent(branch: str | None = None, days: int = 3) -> list[dict]:
	"""Shifts of the last days left without a clock-out (or in): to complete before the month ends."""
	_view()
	from xpos.api.staff import _scope

	end = getdate(nowdate()) - timedelta(days=1)
	start = end - timedelta(days=max(cint(days), 1) - 1)
	scope = _scope(branch)
	filters = {"status": "Active", **({"branch": scope} if scope else {})}
	out = []
	for emp in frappe.get_all("Employee", filters=filters, fields=["name", "employee_name"]):
		for r in R.sessions(emp.name, start, end):
			if r["status"] in ("Missing in", "Missing out"):
				out.append({"employee": emp.name, "employee_name": emp.employee_name, "day": str(r["day"]), "status": r["status"]})
	return out


@frappe.whitelist(methods=["POST"])
def recount_overtime(month: str) -> dict:
	"""Count a month's overtime again from its punches: the time stayed beyond the shift's hours
	(coming late takes from it). One whose minutes differ goes back to waiting with the right
	minutes (or away when there is no extra time now); a shift with extra time and no overtime
	gets one waiting. Months whose salaries are approved stay as they are."""
	from xpos.xpos_restaurant.owner import is_owner

	if not (is_owner() or "System Manager" in frappe.get_roles()):
		frappe.throw(_("Only the owner can do this."), frappe.PermissionError)
	start, end = _month_bounds(month)
	s = R.settings()
	changed = []
	for e in frappe.get_all("Employee", filters={"status": "Active"}, pluck="name"):
		if _locked(e, month):
			continue
		rows = [r for r in R.sessions(e, start, end, live=True) if r["status"] == "Complete" and r.get("in")]
		free: dict = {}
		for r in rows:
			free.setdefault(str(r["day"]), []).append(r)
		records = frappe.get_all(
			"Staff Overtime",
			filters={"employee": e, "attendance_date": ["between", [start, end]]},
			fields=["name", "employee_name", "attendance_date", "shift_type", "status", "minutes"],
			order_by="status asc",  # Approved first: they keep their shift
		)
		# Each overtime goes with one shift of its day: the one of its shift name, else another.
		pairs = []
		for o in records:
			day = free.get(str(o.attendance_date), [])
			r = next((x for x in day if x["shift"] == o.shift_type), None) or (day[0] if day else None)
			if r:
				day.remove(r)
			pairs.append((o, r))
		for o, r in pairs:
			now = int(r["extra"]) if r else 0
			if r and abs(now - cint(o.minutes)) <= 1:
				if r["shift"] and r["shift"] != o.shift_type:
					frappe.db.set_value("Staff Overtime", o.name, "shift_type", r["shift"], update_modified=False)
				continue
			changed.append({"employee": o.employee_name, "day": str(o.attendance_date), "was": cint(o.minutes), "now": now, "status": o.status})
			if now >= s.min_ot:
				frappe.db.set_value(
					"Staff Overtime", o.name,
					{"status": "Pending", "minutes": now, "approved_minutes": now, "approved_by": None, "shift_type": r["shift"] or o.shift_type},
				)
			else:
				frappe.delete_doc("Staff Overtime", o.name, ignore_permissions=True, force=True)
		# Shifts with extra time that have no overtime yet.
		for day in free.values():
			for r in day:
				if int(r["extra"]) >= s.min_ot:
					R.overtime_for(e, r["punches"])
					changed.append({"employee": frappe.db.get_value("Employee", e, "employee_name"), "day": str(r["day"]), "was": 0, "now": int(r["extra"]), "status": "New"})
	return {"changed": changed}


@frappe.whitelist()
def month_sheet(month: str | None = None, branch: str | None = None) -> dict:
	"""The month of every employee day by day (arrived / left / stayed / late / overtime / state),
	one block per employee, like the fingerprint device's monthly report but from the counted
	shifts (night shifts on the day they started, late minutes, overtime, days off, leave)."""
	_view()
	from xpos.api.staff import _scope

	month = month or nowdate()[:7]
	start, end = _month_bounds(month)
	scope = _scope(branch)
	filters = {"status": "Active", **({"branch": scope} if scope else {})}
	fields = ["name", "employee_name", "branch", "attendance_device_id"]
	days = []
	d = getdate(start)
	while d <= getdate(end):
		days.append({"date": str(d), "weekday": R.WEEKDAYS[d.weekday()]})
		d += timedelta(days=1)
	today = getdate()
	out = []
	for emp in frappe.get_all("Employee", filters=filters, fields=fields, order_by="employee_name asc"):
		rules = R.employee_rules(emp.name)
		rows = R.sessions(emp.name, start, end, rules)
		money = R.month_money(emp.name, start, end, rows, rules)
		ot: dict = {}
		for o in frappe.get_all(
			"Staff Overtime",
			filters={"employee": emp.name, "attendance_date": ["between", [start, end]], "status": ["!=", "Rejected"]},
			fields=["attendance_date", "status", "minutes", "approved_minutes"],
		):
			k = str(o.attendance_date)
			cur = ot.setdefault(k, {"minutes": 0, "pending": False})
			cur["minutes"] += cint(o.approved_minutes if o.status == "Approved" else o.minutes)
			cur["pending"] = cur["pending"] or o.status == "Pending"
		leave = set(
			str(x)
			for x in frappe.get_all(
				"Staff Request", filters={"employee": emp.name, "kind": "Paid leave", "status": "Approved", "date": ["between", [start, end]]}, pluck="date"
			)
		)
		absent = set(money["absent_days"])
		cells: dict = {}
		for r in rows:
			k = str(r["day"])
			c = cells.setdefault(k, {"in": "", "out": "", "next": False, "stayed": 0, "late": 0, "state": "W", "shift": r["shift"] or "", "n": 0})
			c["n"] += 1
			if not c["in"] and r["in"]:
				c["in"] = str(r["in"])[11:16]
			if r["out"]:
				c["out"] = str(r["out"])[11:16]
				c["next"] = str(r["out"])[:10] > k
			c["stayed"] += cint(r["stayed"])
			c["late"] += cint(r["late"])
			if r["status"] in ("Missing in", "Missing out"):
				c["state"] = "M"
		for dd in days:
			k = dd["date"]
			if k in cells:
				c = cells[k]
			elif k in leave:
				c = cells[k] = {"state": "L"}
			elif dd["weekday"] in rules.weekly_off:
				c = cells[k] = {"state": "O"}
			elif k in absent:
				c = cells[k] = {"state": "A"}
			else:
				continue  # before joining, after leaving, today or later
			if k in ot:
				c["ot"] = ot[k]["minutes"]
				c["ot_pending"] = ot[k]["pending"]
		done = [r for r in rows if r["status"] == "Complete"]
		out.append(
			{
				"employee": emp.name,
				"employee_name": emp.employee_name,
				"branch": emp.branch,
				"code": emp.attendance_device_id or "",
				"shift_hours": rules.shift_hours,
				"cells": cells,
				"summary": {
					"days_worked": len({str(r["day"]) for r in rows}),
					"stayed": sum(cint(r["stayed"]) for r in done),
					"hours": sum(cint(r["minutes"]) for r in rows),
					"late_times": len([r for r in rows if r["late"] > 0]),
					"late_minutes": money["late_minutes"],
					"absent": len(absent),
					"allowed_absence": money["allowed_absence"],
					"days_off": len([1 for c in cells.values() if c.get("state") == "O"]),
					"leave": len(leave),
					"missing": len([r for r in rows if r["status"] in ("Missing in", "Missing out")]),
					"ot_approved": sum(v["minutes"] for v in ot.values() if not v["pending"]),
					"ot_waiting": sum(v["minutes"] for v in ot.values() if v["pending"]),
				},
			}
		)
	return {"month": month, "days": days, "today": str(today), "employees": out}
