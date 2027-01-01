"""How a day of work is counted (the owner's rules, each one optional).

* A shift (a "session") runs from the employee's first punch to the last one, even across two of the
  restaurant's shifts.
* Late / early: against the nearest start of a shift of the employee's branch.
* The count starts at the shift start (arriving early is not counted), unless the employee is set to
  "count early arrival" or the owner allowed it for that day.
* Paid normally: what they stayed, up to the employee's own day length (else the shift's length);
  above it the extra waits in Overtime for approval.
* Optional: late minutes taken off the salary (after a grace); absence days counted against the
  days the employee may miss in a month; those days paid, and/or days above them deducted.
"""

from datetime import datetime, timedelta

import frappe
from frappe.utils import cint, flt, get_datetime, getdate

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def settings() -> frappe._dict:
	s = frappe.get_cached_doc("Staff Settings")
	g = s.get
	return frappe._dict(
		min_ot=cint(g("min_overtime_minutes") or 30),
		multiplier=flt(g("overtime_multiplier") or 1) or 1,
		leave_day_hours=flt(g("leave_day_hours")) or 8,
		late_deduct=cint(g("late_deduct")),
		late_grace=cint(g("late_grace_minutes")),
		late_factor=flt(g("late_factor") or 1) or 1,
		absence_pay_allowed=cint(g("absence_pay_allowed")),
		absence_deduct_over=cint(g("absence_deduct_over")),
		absence_deduct_kind=g("absence_deduct_kind") or "Day wage",
		absence_amount=flt(g("absence_amount")),
	)


def employee_rules(employee: str) -> frappe._dict:
	meta = frappe.get_meta("Employee")
	fields = ["name", "branch", "xpos_hourly_rate", "date_of_joining", "relieving_date"]
	for f in ("xpos_shift_hours", "xpos_allowed_absence", "xpos_weekly_off", "xpos_count_early", "xpos_first_last"):
		if meta.has_field(f):
			fields.append(f)
	e = frappe.db.get_value("Employee", employee, fields, as_dict=True) or frappe._dict()
	off = {w.strip() for w in str(e.get("xpos_weekly_off") or "").split(",") if w.strip() in WEEKDAYS}
	return frappe._dict(
		branch=e.get("branch"),
		rate=flt(e.get("xpos_hourly_rate")),
		shift_hours=flt(e.get("xpos_shift_hours")),
		allowed_absence=cint(e.get("xpos_allowed_absence")),
		weekly_off=off,
		count_early=cint(e.get("xpos_count_early")),
		first_last=cint(e.get("xpos_first_last")),
		joined=getdate(e.date_of_joining) if e.get("date_of_joining") else None,
		left=getdate(e.relieving_date) if e.get("relieving_date") else None,
	)


def nearest_shift(ts: datetime, branch: str | None):
	"""(shift name, start, end) of the shift whose start is nearest to ts."""
	from xpos.xpos_restaurant import staff as S

	best = None
	for st, day in S._shifts_around(ts, branch):
		start, end = S._shift_bounds(st, day)
		gap = abs((ts - start).total_seconds())
		if best is None or gap < best[0]:
			best = (gap, st.name, start, end)
	return (best[1], best[2], best[3]) if best else (None, None, None)


def _minutes(a, b) -> int:
	return max(int((get_datetime(b) - get_datetime(a)).total_seconds() // 60), 0)


def evaluate(punches: list, rules: frappe._dict, branch: str | None = None) -> dict:
	"""One session (its punches, oldest first) counted by the rules."""
	first, last = punches[0], punches[-1]
	t_in = get_datetime(first.time)
	shift, start, end = nearest_shift(t_in, branch or rules.branch)
	day = start.date() if start and abs((t_in - start).total_seconds()) < 12 * 3600 else t_in.date()
	out = {
		"day": day,
		# "First to last": the shift by the times (the one saved on the punch may be wrong).
		"shift": (shift or first.get("shift")) if rules.get("first_last") else (first.get("shift") or shift),
		"shift_start": start,
		"in": first.time if first.log_type == "IN" else None,
		"out": None,
		"late": 0,
		"early": 0,
		"stayed": 0,
		"required": 0,
		"minutes": 0,
		"extra": 0,
		"leave_minutes": 0,
		"status": "",
		"count_early": 0,
		"punches": punches,
	}
	fl = bool(rules.get("first_last"))
	if fl and len(punches) == 1:
		from xpos.xpos_restaurant import staff as S

		# A lone punch at a shift's leaving time (05:20 after a night): that shift, no arriving time.
		ex = S.exit_shift(t_in, branch or rules.branch)
		if ex:
			out.update(day=ex[1].date(), shift=ex[0], shift_start=ex[1], out=first.time, status="Missing in")
			out["in"] = None
			return out
	if fl:
		# From the first punch to the last, whatever each punch was marked (in / out).
		out["in"] = first.time
	if first.log_type == "OUT" and len(punches) == 1 and not fl:
		out["out"] = first.time
		out["status"] = "Missing in"
		return out
	if start:
		out["late"] = max(int((t_in - start).total_seconds() // 60), 0)
		out["early"] = max(int((start - t_in).total_seconds() // 60), 0)
	out["required"] = int(rules.shift_hours * 60) if rules.shift_hours else (_minutes(start, end) if start else 0)
	if fl:
		ended = len(punches) > 1 and not (last.log_type == "OUT" and last.get("xpos_kind") == "Leave")
	else:
		ended = last.log_type == "OUT" and last.get("xpos_kind") != "Leave" and len(punches) > 1
	if not ended:
		out["status"] = "On leave" if (last.log_type == "OUT" and len(punches) > 1) else "Missing out"
		return out
	out["out"] = last.time
	count_early = bool(rules.count_early or first.get("xpos_count_early"))
	out["count_early"] = 1 if count_early else 0
	begin = t_in if (count_early or not start or t_in >= start) else start
	leave = 0
	for i, p in enumerate(punches):
		if p.log_type == "OUT" and p.get("xpos_kind") == "Leave":
			back = next((q for q in punches[i + 1 :] if q.log_type == "IN"), None)
			if back:
				leave += _minutes(max(get_datetime(p.time), begin), min(get_datetime(back.time), get_datetime(last.time)))
	stayed = max(_minutes(begin, last.time) - leave, 0)
	out["leave_minutes"] = leave
	out["stayed"] = stayed
	req = out["required"] or stayed
	out["minutes"] = min(stayed, req)
	out["extra"] = max(stayed - req, 0)
	out["status"] = "Complete"
	return out


# ---------------------------------------------------------------- approved months stay as approved
# When the owner approves a month's salaries, its attendance is kept as it was counted then
# (Staff Payroll.xpos_snapshot): later changes to shifts, rates or rules don't change that month.


def _month_of(day) -> str:
	return str(getdate(day))[:7]


def _snapshots(employee: str, month: str) -> list:
	"""The approved payrolls of the month that may hold this employee (their branch, or all)."""
	if not frappe.get_meta("Staff Payroll").has_field("xpos_snapshot"):
		return []
	cache = getattr(frappe.local, "xpos_frozen_months", None)
	if cache is None:
		cache = frappe.local.xpos_frozen_months = {}
	key = month
	if key not in cache:
		cache[key] = frappe.get_all("Staff Payroll", filters={"month": month, "status": "Approved"}, fields=["name", "branch", "xpos_snapshot"])
	return cache[key]


def frozen(employee: str, month: str) -> dict | None:
	"""The employee's attendance of an approved month, as approved (None = counted live)."""
	import json

	for p in _snapshots(employee, month):
		try:
			snap = json.loads(p.xpos_snapshot or "{}")
		except Exception:
			continue
		got = (snap.get("attendance") or {}).get(employee)
		if got:
			return got
	return None


def _thaw(row: dict) -> frappe._dict:
	r = frappe._dict(row)
	r["day"] = getdate(r["day"])
	r["punches"] = [frappe._dict(p) for p in (r.get("punches") or [])]
	return r


def freeze_rows(rows: list) -> list:
	"""Sessions as plain data (kept in the approved month)."""
	out = []
	for r in rows:
		d = {k: (str(v) if k in ("day", "in", "out", "shift_start") and v is not None else v) for k, v in r.items() if k != "punches"}
		d["punches"] = [
			{
				"name": p.get("name"),
				"time": str(p.get("time")),
				"log_type": p.get("log_type"),
				"xpos_kind": p.get("xpos_kind") or "",
				"device_id": p.get("device_id") or "",
				"xpos_manual_by": p.get("xpos_manual_by") or "",
				"xpos_manual_reason": p.get("xpos_manual_reason") or "",
			}
			for p in (r.get("punches") or [])
		]
		out.append(d)
	return out


def employee_snapshot(employee: str, month: str) -> dict:
	"""What is kept for one employee when a month is approved (counted live now)."""
	start = getdate(f"{month}-01")
	end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
	rules = employee_rules(employee)
	rows = sessions(employee, start, end, rules, live=True)
	money = month_money(employee, start, end, rows, rules, live=True)
	return {"sessions": freeze_rows(rows), "money": money, "rate": rules.rate, "changed_after": 0}


def sessions(employee: str, start, end, rules: frappe._dict | None = None, live: bool = False) -> list[dict]:
	"""The employee's sessions whose day is in [start, end], counted by the rules (an approved
	month as it was approved, unless live)."""
	if not live:
		months = sorted({str(getdate(start))[:7], str(getdate(end))[:7]} | {str(getdate(start) + timedelta(days=d))[:7] for d in range(0, (getdate(end) - getdate(start)).days + 1, 27)})
		kept = {m: frozen(employee, m) for m in months}
		if any(kept.values()):
			live_rows = [r for r in sessions(employee, start, end, rules, live=True) if not kept.get(_month_of(r["day"]))]
			old = [_thaw(r) for m, k in kept.items() if k for r in k["sessions"] if getdate(start) <= getdate(r["day"]) <= getdate(end)]
			return sorted(live_rows + old, key=lambda r: (getdate(r["day"]), str(r.get("in") or r.get("out") or "")))
	from xpos.xpos_restaurant import staff as S

	rules = rules or employee_rules(employee)
	meta = frappe.get_meta("Employee Checkin")
	fields = ["name", "time", "log_type", "shift", "device_id"]
	for f in ("xpos_kind", "xpos_branch", "xpos_count_early", "xpos_manual_by", "xpos_manual_reason"):
		if meta.has_field(f):
			fields.append(f)
	checkins = frappe.get_all(
		"Employee Checkin",
		filters={"employee": employee, "time": ["between", [f"{getdate(start) - timedelta(days=1)} 00:00:00", f"{getdate(end) + timedelta(days=1)} 23:59:59"]]},
		fields=fields,
		order_by="time asc",
	)
	groups: list[list] = []
	for c in checkins:
		if not groups or S.new_session(
			groups[-1],
			get_datetime(c.time),
			bool(rules.get("first_last")),
			branch=c.get("xpos_branch") or rules.branch,
			prev_end=groups[-2][-1].time if len(groups) > 1 else None,
		):
			groups.append([c])
		else:
			groups[-1].append(c)
	out = []
	for g in groups:
		r = evaluate(g, rules, g[0].get("xpos_branch"))
		r["branch"] = g[0].get("xpos_branch") or rules.branch
		if getdate(start) <= getdate(r["day"]) <= getdate(end):
			out.append(r)
	return out


def overtime_for(employee: str, session_punches: list) -> None:
	"""Put the session's extra time in Overtime (waiting for approval); decided ones stay."""
	rules = employee_rules(employee)
	r = evaluate(session_punches, rules, session_punches[0].get("xpos_branch"))
	s = settings()
	shift = r["shift"]
	if not shift:
		return
	frappe.db.delete("Staff Overtime", {"employee": employee, "attendance_date": r["day"], "shift_type": shift, "status": "Pending"})
	decided = frappe.db.exists("Staff Overtime", {"employee": employee, "attendance_date": r["day"], "shift_type": shift, "status": ["!=", "Pending"]})
	if r["status"] == "Complete" and r["extra"] >= s.min_ot and not decided:
		frappe.get_doc(
			{
				"doctype": "Staff Overtime",
				"employee": employee,
				"attendance_date": r["day"],
				"shift_type": shift,
				"kind": "After shift",
				"minutes": int(r["extra"]),
				"approved_minutes": int(r["extra"]),
				"multiplier": s.multiplier,
				"status": "Pending",
			}
		).insert(ignore_permissions=True)


def month_money(employee: str, start, end, rows: list, rules: frappe._dict | None = None, live: bool = False) -> dict:
	"""Late minutes, absence days and what they do to the salary (each rule optional); an approved
	month as it was approved."""
	if not live and str(getdate(start))[:7] == str(getdate(end))[:7]:
		kept = frozen(employee, str(getdate(start))[:7])
		if kept and kept.get("money"):
			return dict(kept["money"])
	rules = rules or employee_rules(employee)
	s = settings()
	today = getdate()
	late = sum(max(r["late"] - s.late_grace, 0) for r in rows if r["late"] > 0)
	late_deduction = round(late / 60 * rules.rate * s.late_factor, 2) if s.late_deduct and rules.rate else 0
	worked = {str(r["day"]) for r in rows}
	leave_days = set(
		str(d)
		for d in frappe.get_all(
			"Staff Request", filters={"employee": employee, "kind": "Paid leave", "status": "Approved", "date": ["between", [start, end]]}, pluck="date"
		)
	)
	first = max(getdate(start), rules.joined or getdate(start))
	last = min(getdate(end), today - timedelta(days=1), rules.left or getdate(end))
	absent: list[str] = []
	d = first
	while d <= last:
		if str(d) not in worked and str(d) not in leave_days and WEEKDAYS[d.weekday()] not in rules.weekly_off:
			absent.append(str(d))
		d += timedelta(days=1)
	day_wage = (rules.shift_hours or s.leave_day_hours) * rules.rate
	allowed = rules.allowed_absence
	over = max(len(absent) - allowed, 0)
	pay = round(min(len(absent), allowed) * day_wage, 2) if s.absence_pay_allowed else 0
	deduction = 0
	if s.absence_deduct_over and over:
		deduction = round(over * (day_wage if s.absence_deduct_kind == "Day wage" else s.absence_amount), 2)
	return {
		"late_minutes": late,
		"late_deduction": late_deduction,
		"absent_days": absent,
		"allowed_absence": allowed,
		"over_absence": over,
		"absence_pay": pay,
		"absence_deduction": deduction,
	}
