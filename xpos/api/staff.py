# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""The manager's simple staff screens: employees, today, overtime, the month and payroll."""

from datetime import timedelta

import json

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_datetime, get_first_day, get_last_day, getdate, nowdate

from xpos.xpos_restaurant import staff as S

ADVANCE_ACCOUNT = "سلف الموظفين"


def _pay_guard() -> None:
	"""Salaries and hourly rates only for who may see them (Jobs: "See salaries")."""
	from xpos.xpos_restaurant.access import can_see_pay

	if not can_see_pay():
		frappe.throw(_("Your job doesn't include salaries."), frappe.PermissionError)


def _guard(write: bool = False, part=None):
	from xpos.xpos_restaurant.access import require

	def legacy():
		if not S.hr_installed():
			frappe.throw(_("Install Frappe HR first."))
		if not set(frappe.get_roles()) & {"System Manager", "Restaurant Manager", "HR Manager"}:
			frappe.throw(_("Only a manager can see staff."), frappe.PermissionError)
		return True

	require(part or 'staff', write, legacy)


def _scope(branch: str | None):
	"""Branch filter for this manager: the branch asked for (if theirs), else their branches."""
	from xpos.xpos_restaurant.branches import check_branch, user_branches

	if branch:
		check_branch(branch)
		return branch
	allowed = user_branches()
	if allowed is None:
		return None
	return allowed[0] if len(allowed) == 1 else ["in", allowed]


def _company() -> str:
	return frappe.defaults.get_user_default("company") or frappe.get_all("Company", pluck="name")[0]


# ------------------------------------------------------------------ employees


@frappe.whitelist()
def get_employees(branch: str | None = None) -> list[dict]:
	_guard(False, ['staff'])
	scope = _scope(branch)
	rows = frappe.get_all(
		"Employee",
		filters={"branch": scope} if scope else {},
		fields=["name", "employee_name", "first_name", "cell_number", "branch", "status", "xpos_hourly_rate", "attendance_device_id", "xpos_meal_item", "xpos_meal_qty"] + (["xpos_meal_fixed"] if frappe.get_meta("Employee").has_field("xpos_meal_fixed") else [])
		+ [f for f in ("xpos_shift_hours", "xpos_allowed_absence", "xpos_weekly_off", "xpos_count_early", "xpos_first_last") if frappe.get_meta("Employee").has_field(f)],
		order_by="employee_name asc",
		ignore_permissions=True,
	)
	from frappe.utils.password import get_decrypted_password

	from xpos.xpos_restaurant.access import can_see_pay

	pay = can_see_pay()
	for r in rows:
		if not pay:
			r.pop("xpos_hourly_rate", None)
		r["has_pin"] = bool(get_decrypted_password("Employee", r.name, "xpos_pin", raise_exception=False))
		r["other_branches"] = frappe.get_all(
			"Staff Branch", filters={"parent": r.name, "parenttype": "Employee"}, pluck="branch", order_by="idx asc"
		)
	return rows


@frappe.whitelist(methods=["POST"])
def save_employee(data) -> dict:
	_guard(True, 'staff_info')
	data = frappe.parse_json(data) if isinstance(data, str) else data
	name = data.get("name")
	doc = frappe.get_doc("Employee", name) if name else frappe.new_doc("Employee")
	if doc.is_new():
		if not (data.get("first_name") or "").strip():
			frappe.throw(_("Write the employee's name."))
		doc.update(
			{
				"company": _company(),
				"gender": frappe.db.get_value("Gender", {}, "name") or "Male",
				"date_of_birth": "2000-01-01",
				"date_of_joining": nowdate(),
				"status": "Active",
			}
		)
	branch = (data.get("branch") or "").strip()
	from xpos.xpos_restaurant.branches import check_branch

	check_branch(branch or None)
	if data.get("name"):
		old_branch = frappe.db.get_value("Employee", data.get("name"), "branch")
		check_branch(old_branch)
		if "branch" in data and branch and old_branch and branch != old_branch:
			_transfer(doc, old_branch, data.get("transfer_date"))
	if branch and not frappe.db.exists("Branch", branch):
		frappe.get_doc({"doctype": "Branch", "branch": branch}).insert(ignore_permissions=True)
	for field in ("first_name", "cell_number", "branch", "attendance_device_id"):
		if field in data:
			doc.set(field, (data.get(field) or "").strip() or None)
	from xpos.xpos_restaurant.access import can_see_pay

	if "xpos_hourly_rate" in data and can_see_pay():
		doc.xpos_hourly_rate = flt(data.get("xpos_hourly_rate"))
	if "xpos_shift_hours" in data:
		doc.xpos_shift_hours = max(flt(data.get("xpos_shift_hours")), 0)
	if "xpos_allowed_absence" in data:
		doc.xpos_allowed_absence = max(cint(data.get("xpos_allowed_absence")), 0)
	if "xpos_weekly_off" in data:
		from xpos.xpos_restaurant.attendance_rules import WEEKDAYS

		days = data.get("xpos_weekly_off") or []
		days = days.split(",") if isinstance(days, str) else days
		doc.xpos_weekly_off = ",".join(d.strip() for d in days if d.strip() in WEEKDAYS)
	if "xpos_count_early" in data:
		doc.xpos_count_early = 1 if cint(data.get("xpos_count_early")) else 0
	if "xpos_first_last" in data and doc.meta.has_field("xpos_first_last"):
		doc.xpos_first_last = 1 if cint(data.get("xpos_first_last")) else 0
	if "xpos_meal_item" in data:
		item = (data.get("xpos_meal_item") or "").strip() or None
		if item and not frappe.db.exists("Item", item):
			item = frappe.db.get_value("Item", {"item_name": item}, "name")
			if not item:
				frappe.throw(_("Choose the meal from the items list."))
		doc.xpos_meal_item = item
		doc.xpos_meal_qty = flt(data.get("xpos_meal_qty")) or 1
		if doc.meta.has_field("xpos_meal_fixed") and "xpos_meal_fixed" in data:
			doc.xpos_meal_fixed = cint(data.get("xpos_meal_fixed"))
	if "status" in data and data["status"] in ("Active", "Left", "Inactive", "Suspended"):
		doc.status = data["status"]
	if data.get("pin"):
		pin = str(data["pin"]).strip()
		if not pin.isdigit() or not 4 <= len(pin) <= 8:
			frappe.throw(_("The PIN is 4 to 8 digits."))
		from xpos.api.attendance import _find_by_pin

		other = _find_by_pin(pin, doc.branch or "")
		if other and other != doc.name:
			frappe.throw(_("Another employee has this PIN."))
		doc.xpos_pin = pin
	if "other_branches" in data:
		others = data.get("other_branches") or []
		others = frappe.parse_json(others) if isinstance(others, str) else others
		doc.set("xpos_other_branches", [])
		for b in others:
			if b and b != doc.branch and frappe.db.exists("Branch", b):
				doc.append("xpos_other_branches", {"branch": b})
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save()
	return {"name": doc.name}


def _transfer(doc, old_branch: str, transfer_date=None):
	"""Moving someone to another branch is the owner's call; the old branch is kept in the
	employee's work history up to the day before, so that month's cost splits right."""
	from xpos.xpos_restaurant.owner import is_owner

	if not is_owner():
		frappe.throw(_("Moving an employee to another branch needs the owner."), frappe.PermissionError)
	when = getdate(transfer_date or nowdate())
	history = doc.get("internal_work_history") or []
	since = max([getdate(h.to_date) for h in history if h.to_date] or [getdate(doc.date_of_joining or when)])
	if history:
		since = since + timedelta(days=1)
	doc.append(
		"internal_work_history",
		{"branch": old_branch, "from_date": min(since, when - timedelta(days=1)), "to_date": when - timedelta(days=1)},
	)
	doc.add_comment("Info", _("Moved from {0} to {1} on {2}").format(old_branch, doc.branch, when))


def _home_branch_on(history: list, current: str | None, day) -> str | None:
	day = getdate(day)
	for h in history:
		if h.branch and h.from_date and h.to_date and getdate(h.from_date) <= day <= getdate(h.to_date):
			return h.branch
	return current


def _split_mode() -> str:
	return frappe.db.get_single_value("Staff Settings", "salary_cost_split") or "Home branch"


@frappe.whitelist()
def get_branches() -> list[str]:
	_guard(False, ['staff'])
	from xpos.xpos_restaurant.branches import visible_branches

	return visible_branches()


@frappe.whitelist()
def get_branch_places() -> list[dict]:
	_guard(False, 'attendance')
	from xpos.xpos_restaurant.branches import visible_branches

	return frappe.get_all(
		"Branch",
		filters={"name": ["in", visible_branches() or [""]]},
		fields=["name", "xpos_lat", "xpos_lng", "xpos_radius", "xpos_area"],
		order_by="name asc",
	)


@frappe.whitelist(methods=["POST"])
def save_branch_place(branch: str, lat, lng, radius=200, area=None) -> dict:
	"""Where the branch staff may clock in (set on the map): a circle (point + radius), or an area
	drawn by hand (its corners; the point becomes its middle)."""
	import json

	_guard(True, 'attendance')
	_scope(branch)
	if not frappe.db.exists("Branch", branch):
		frappe.throw(_("Choose the branch."))
	radius = max(min(cint(radius) or 200, 2000), 20)
	corners = []
	if area:
		raw = frappe.parse_json(area) if isinstance(area, str) else area
		corners = [[flt(p[0]), flt(p[1])] for p in (raw or []) if isinstance(p, (list, tuple)) and len(p) >= 2]
		if len(corners) < 3:
			frappe.throw(_("Draw the place on the map (at least 3 points)."))
		lat = sum(p[0] for p in corners) / len(corners)
		lng = sum(p[1] for p in corners) / len(corners)
	frappe.db.set_value(
		"Branch", branch, {"xpos_lat": flt(lat), "xpos_lng": flt(lng), "xpos_radius": radius, "xpos_area": json.dumps(corners) if corners else None}
	)
	return {"ok": True}


@frappe.whitelist()
def get_settings() -> dict:
	_guard(False, ['staff'])
	s = frappe.get_single("Staff Settings")
	from xpos.xpos_restaurant.owner import is_owner

	return {
		"meal_expiry_enabled": cint(s.meal_expiry_enabled),
		"meal_expiry_time": str(s.meal_expiry_time or "07:00:00")[:5],
		"meal_on_manual_punch": cint(s.get("meal_on_manual_punch")) if s.meta.has_field("meal_on_manual_punch") else 0,
		"salary_cost_split": s.get("salary_cost_split") or "Home branch",
		"late_deduct": cint(s.get("late_deduct")),
		"late_grace_minutes": cint(s.get("late_grace_minutes")),
		"late_factor": flt(s.get("late_factor") or 1),
		"absence_pay_allowed": cint(s.get("absence_pay_allowed")),
		"absence_deduct_over": cint(s.get("absence_deduct_over")),
		"absence_deduct_kind": s.get("absence_deduct_kind") or "Day wage",
		"absence_amount": flt(s.get("absence_amount")),
		"is_owner": is_owner(),
	}


@frappe.whitelist(methods=["POST"])
def save_settings(meal_expiry_enabled=0, meal_expiry_time: str | None = None, salary_cost_split: str | None = None, rules=None, meal_on_manual_punch=None) -> dict:
	_guard(True, 'staff_info')
	s = frappe.get_single("Staff Settings")
	if rules:
		# Late / absence money rules: the owner's call.
		from xpos.xpos_restaurant.owner import is_owner

		if not is_owner():
			frappe.throw(_("Only the owner changes the late and absence rules."), frappe.PermissionError)
		r = frappe.parse_json(rules) if isinstance(rules, str) else rules
		for f in ("late_deduct", "absence_pay_allowed", "absence_deduct_over"):
			if f in r:
				s.set(f, 1 if cint(r[f]) else 0)
		if "late_grace_minutes" in r:
			s.late_grace_minutes = max(cint(r["late_grace_minutes"]), 0)
		if "late_factor" in r:
			s.late_factor = max(flt(r["late_factor"]), 0) or 1
		if r.get("absence_deduct_kind") in ("Day wage", "Fixed amount"):
			s.absence_deduct_kind = r["absence_deduct_kind"]
		if "absence_amount" in r:
			s.absence_amount = max(flt(r["absence_amount"]), 0)
	if salary_cost_split and salary_cost_split != (s.get("salary_cost_split") or "Home branch"):
		from xpos.xpos_restaurant.owner import is_owner

		if not is_owner():
			frappe.throw(_("Only the owner changes how salaries are split on branches."), frappe.PermissionError)
		if salary_cost_split in ("Home branch", "By hours"):
			s.salary_cost_split = salary_cost_split
	s.meal_expiry_enabled = cint(meal_expiry_enabled)
	if meal_on_manual_punch is not None and s.meta.has_field("meal_on_manual_punch"):
		s.meal_on_manual_punch = cint(meal_on_manual_punch)
	if meal_expiry_time:
		s.meal_expiry_time = meal_expiry_time if len(meal_expiry_time) > 5 else meal_expiry_time + ":00"
	s.flags.ignore_permissions = True
	s.save()
	# Meals already waiting follow the new rule.
	from xpos.api.attendance import _meal_expiry

	for m in frappe.get_all("Staff Meal", filters={"status": "Waiting"}, fields=["name", "creation"]):
		frappe.db.set_value("Staff Meal", m.name, "expires_at", _meal_expiry(get_datetime(m.creation)))
	return get_settings()


@frappe.whitelist()
def get_meal_items() -> list[dict]:
	_guard(False, ['staff'])
	# Menu items and the staff-only meals (made here from a recipe, or bought from outside).
	from xpos.api.meal_plan import _items

	return [{"name": i["item"], "item_name": i["item_name"], "kind": i["kind"]} for i in _items()]


# ------------------------------------------------------------------ days and months


def _shifts_of(employee: str, start, end) -> list[dict]:
	"""The employee's shifts (first punch to last) counted by the owner's rules: [{day, shift, in,
	out, minutes (paid normally), late, early, stayed, extra, status, leave_minutes, on_leave}]."""
	from xpos.xpos_restaurant import attendance_rules as R

	rows = R.sessions(employee, start, end)
	for r in rows:
		r["on_leave"] = r["status"] == "On leave"
	return rows


@frappe.whitelist()
def get_day(day: str | None = None, branch: str | None = None) -> list[dict]:
	"""Who is in, who came late, who left, who is missing."""
	_guard(False, 'attendance')
	day = getdate(day or nowdate())
	filters = {"status": "Active"}
	scope = _scope(branch)
	if scope:
		filters["branch"] = scope
	result = []
	for emp in frappe.get_all("Employee", filters=filters, fields=["name", "employee_name", "branch"]):
		shifts = _shifts_of(emp.name, day, day)
		if not shifts:
			result.append({**emp, "state": "absent"})
			continue
		for sh in shifts:
			late = int(sh.get("late") or 0)
			photo = frappe.db.get_value(
				"Employee Checkin", {"employee": emp.name, "time": sh["in"], "log_type": "IN"}, "xpos_photo"
			) if sh["in"] else None
			result.append(
				{
					**emp,
					"state": "out" if sh["out"] else "leave" if sh["on_leave"] else "in",
					"leave_minutes": sh["leave_minutes"],
					"shift": sh["shift"],
					"time_in": str(sh["in"] or ""),
					"time_out": str(sh["out"] or ""),
					"late_minutes": late,
					"minutes": sh["minutes"],
					"photo": photo,
				}
			)
	return result


@frappe.whitelist()
def get_overtime(status: str = "Pending", branch: str | None = None) -> list[dict]:
	_guard(False, 'attendance')
	filters = {"status": ["in", ["Approved", "Rejected"]]} if status == "Decided" else ({"status": status} if status else {})
	scope = _scope(branch)
	if scope:
		filters["employee"] = ["in", frappe.get_all("Employee", filters={"branch": scope}, pluck="name") or [""]]
	return frappe.get_all(
		"Staff Overtime",
		filters=filters,
		fields=["name", "employee", "employee_name", "attendance_date", "shift_type", "kind", "minutes", "approved_minutes", "multiplier", "status"],
		order_by="attendance_date desc",
		limit_page_length=500,
	)


@frappe.whitelist(methods=["POST"])
def decide_overtime(name: str, status: str, approved_minutes=None, multiplier=None) -> dict:
	_guard(True, 'overtime_approve')
	if status not in ("Approved", "Rejected", "Pending"):
		frappe.throw(_("Choose approve or reject."))
	doc = frappe.get_doc("Staff Overtime", name)
	from xpos.xpos_restaurant.branches import check_branch

	check_branch(frappe.db.get_value("Employee", doc.employee, "branch"))
	if doc.status != "Pending" or status == "Pending":
		# Changing a decision: not in a month whose salaries are approved (only the owner).
		from xpos.api.staff_attendance import _locked
		from xpos.xpos_restaurant.owner import is_owner

		if _locked(doc.employee, str(doc.attendance_date)[:7]) and not is_owner():
			frappe.throw(_("The salaries of this month are approved: only the owner changes its punches."), frappe.PermissionError)
	doc.status = status
	if approved_minutes is not None:
		doc.approved_minutes = max(cint(approved_minutes), 0)
	if multiplier is not None:
		doc.multiplier = max(flt(multiplier), 0)
	doc.approved_by = frappe.session.user
	doc.flags.ignore_permissions = True
	doc.save()
	return {"name": doc.name, "status": doc.status}


def _month_bounds(month: str):
	first = getdate(f"{month}-01")
	return first, get_last_day(first)


@frappe.whitelist()
def get_month(month: str | None = None, branch: str | None = None) -> dict:
	"""Per employee: paid hours, approved overtime, advances given in the month, gross and net."""
	_guard(False, 'payroll')
	_pay_guard()
	month = month or nowdate()[:7]
	start, end = _month_bounds(month)
	filters = {"status": ["in", ["Active", "Left"]]}
	scope = _scope(branch)
	if scope:
		filters["branch"] = scope
	rows = []
	mode = _split_mode()
	leave_hours = flt(frappe.db.get_single_value("Staff Settings", "leave_day_hours")) or 8
	# Employees whose month is approved already (any branch's payroll): as approved.
	approved_rows: dict = {}
	for p in frappe.get_all("Staff Payroll", filters={"month": month, "status": "Approved"}, pluck="name"):
		for r in frozen_payroll_rows(p) or []:
			approved_rows.setdefault(r["employee"], r)
	for emp in frappe.get_all("Employee", filters=filters, fields=["name", "employee_name", "branch", "xpos_hourly_rate"]):
		if emp.name in approved_rows:
			rows.append(approved_rows[emp.name])
			continue
		shifts = _shifts_of(emp.name, start, end)
		minutes = sum(r["minutes"] for r in shifts)
		history = frappe.get_all(
			"Employee Internal Work History", filters={"parent": emp.name, "parenttype": "Employee"}, fields=["branch", "from_date", "to_date"]
		)
		by_branch: dict[str, float] = {}
		for r in shifts:
			home = _home_branch_on(history, emp.branch, r["day"])
			b = (r.get("branch") or home) if mode == "By hours" else home
			by_branch[b or ""] = by_branch.get(b or "", 0) + r["minutes"]
		ot = frappe.get_all(
			"Staff Overtime",
			filters={"employee": emp.name, "status": "Approved", "attendance_date": ["between", [start, end]]},
			fields=["approved_minutes", "multiplier"],
		)
		ot_hours = sum(flt(o.approved_minutes) / 60 * (flt(o.multiplier) or 1) for o in ot)
		req = _approved_requests(emp.name, start, end)
		advances = req["Advance"]
		rate = flt(emp.xpos_hourly_rate)
		hours = round(minutes / 60, 2)
		leave_days = req["Paid leave"]
		leave_pay = round(leave_days * leave_hours * rate, 2)
		from xpos.xpos_restaurant import attendance_rules as R

		money = R.month_money(emp.name, start, end, shifts)
		gross = round((hours + ot_hours) * rate + leave_pay + req["Bonus"] + money["absence_pay"], 2)
		deductions = round(req["Deduction"] + money["late_deduction"] + money["absence_deduction"], 2)
		if not minutes and not ot_hours and not advances and not gross and not deductions:
			continue
		rows.append(
			{
				"employee": emp.name,
				"employee_name": emp.employee_name,
				"branch": emp.branch,
				"hours": hours,
				"overtime_hours": round(ot_hours, 2),
				"rate": rate,
				"gross": gross,
				"leave_days": leave_days,
				"bonus": req["Bonus"],
				"deductions": deductions,
				"late_minutes": money["late_minutes"],
				"late_deduction": money["late_deduction"],
				"absent": len(money["absent_days"]),
				"allowed_absence": money["allowed_absence"],
				"absence_pay": money["absence_pay"],
				"absence_deduction": money["absence_deduction"],
				"advances": advances,
				"net": round(gross - advances - deductions, 2),
				"by_branch": {b: round(gross * m / minutes, 2) for b, m in by_branch.items()} if minutes else {emp.branch or "": gross},
			}
		)
	payroll = frappe.db.get_value(
		"Staff Payroll", {"month": month, "branch": branch or ""}, ["name", "status", "prepared_by", "approved_by"], as_dict=True
	)
	if payroll and payroll.status == "Approved":
		# Approved: shown exactly as approved (today's rates and shifts don't change it).
		kept = frozen_payroll_rows(payroll.name)
		if kept is not None:
			rows = kept
	if payroll and payroll.status == "Prepared":
		# The owner sees what the manager typed.
		typed = dict(frappe.get_all("Staff Payroll Row", filters={"parent": payroll.name}, fields=["employee", "advances"], as_list=True))
		for r in rows:
			if r["employee"] in typed:
				r["advances"] = flt(typed.get(r["employee"]))
			r["net"] = round(r["gross"] - r["advances"] - r["deductions"], 2)
	from xpos.xpos_restaurant.owner import is_owner

	return {"month": month, "rows": rows, "payroll": payroll, "is_owner": is_owner()}


def _advance_account(company: str, create: bool = True) -> str | None:
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{ADVANCE_ACCOUNT} - {abbr}"
	if frappe.db.exists("Account", name):
		return name
	if not create:
		return None
	parent = frappe.db.get_value(
		"Account", {"company": company, "root_type": "Asset", "is_group": 1, "account_name": ["like", "%Current Assets%"]}, "name"
	) or frappe.db.get_value("Account", {"company": company, "root_type": "Asset", "is_group": 1}, "name")
	frappe.get_doc(
		{"doctype": "Account", "account_name": ADVANCE_ACCOUNT, "company": company, "parent_account": parent, "is_group": 0, "root_type": "Asset"}
	).insert(ignore_permissions=True)
	return name


def _approved_requests(employee: str, start, end) -> dict:
	"""Approved advances, deductions, bonuses (amounts) and paid leave (days) in the month."""
	out = {"Advance": 0.0, "Deduction": 0.0, "Bonus": 0.0, "Paid leave": 0.0, "Bonus paid": 0.0}
	cash = frappe.get_meta("Staff Request").has_field("xpos_paid_cash")
	for row in frappe.get_all(
		"Staff Request",
		filters={"employee": employee, "status": "Approved", "date": ["between", [start, end]]},
		fields=["kind", "amount", "days"] + (["xpos_paid_cash"] if cash else []),
	):
		kind = row.kind
		# A bonus paid from the cashier drawer was handed over already: not paid again with the salary.
		if kind == "Bonus" and row.get("xpos_paid_cash"):
			kind = "Bonus paid"
		out[kind] = out.get(kind, 0) + (flt(row.days) if kind == "Paid leave" else flt(row.amount))
	return out


# ------------------------------------------------------------------ advances, deductions, bonuses, leave


REQUEST_KINDS = ("Advance", "Deduction", "Bonus", "Paid leave")


def leave_balance(employee: str, year: int | None = None) -> dict:
	year = year or getdate(nowdate()).year
	allowed = cint(frappe.db.get_single_value("Staff Settings", "leave_days_per_year") or 21)
	used = flt(
		frappe.db.sql(
			"""SELECT COALESCE(SUM(days), 0) FROM `tabStaff Request` WHERE employee = %s AND kind = 'Paid leave'
			AND status = 'Approved' AND YEAR(date) = %s""",
			(employee, year),
		)[0][0]
	)
	return {"allowed": allowed, "used": used, "left": round(allowed - used, 2)}


@frappe.whitelist()
def get_requests(status: str | None = None, branch: str | None = None) -> dict:
	_guard(False, ['requests', 'requests_approve'])
	from xpos.xpos_restaurant.owner import is_owner

	filters = {"status": status} if status else {}
	scope = _scope(branch)
	if scope:
		filters["branch"] = scope
	rows = frappe.get_all(
		"Staff Request",
		filters=filters,
		fields=["name", "employee", "employee_name", "branch", "date", "kind", "amount", "days", "reason", "status", "requested_by", "decided_by", "creation"]
		+ (["xpos_paid_cash", "xpos_offline", "xpos_pos_profile"] if frappe.get_meta("Staff Request").has_field("xpos_paid_cash") else []),
		order_by="creation desc",
		limit_page_length=300,
	)
	names: dict = {}
	for r in rows:
		for f in ("requested_by", "decided_by"):
			u = r.get(f)
			if u and u not in names:
				names[u] = frappe.db.get_value("User", u, "full_name") or u
			r[f"{f}_name"] = names.get(u, "") if u else ""
		r["creation"] = str(r.get("creation") or "")[:16]
	return {"rows": rows, "is_owner": is_owner()}


@frappe.whitelist()
def get_leave_balances(branch: str | None = None) -> list[dict]:
	_guard(False, ['requests', 'requests_approve', 'payroll'])
	scope = _scope(branch)
	emps = frappe.get_all("Employee", filters={"status": "Active", **({"branch": scope} if scope else {})}, fields=["name", "employee_name", "branch"])
	return [{**e, **leave_balance(e.name)} for e in emps]


@frappe.whitelist(methods=["POST"])
def add_request(employee: str, kind: str, amount=0, days=0, date: str | None = None, reason: str | None = None) -> dict:
	"""The manager records it; advances, deductions and bonuses wait for the owner, leave is
	recorded straight away if the employee has the days left."""
	_guard(True, 'requests')
	from xpos.xpos_restaurant.branches import check_branch
	from xpos.xpos_restaurant.owner import is_owner

	if kind not in REQUEST_KINDS:
		frappe.throw(_("Choose the kind."))
	branch = frappe.db.get_value("Employee", employee, "branch")
	if branch is None and not frappe.db.exists("Employee", employee):
		frappe.throw(_("Choose the employee."))
	check_branch(branch)
	amount, days = flt(amount), flt(days)
	if kind == "Paid leave":
		if days <= 0:
			frappe.throw(_("Write the number of days."))
		left = leave_balance(employee, getdate(date or nowdate()).year)["left"]
		if days > left:
			frappe.throw(_("Only {0} leave days are left.").format(left))
		amount = 0
	elif amount <= 0:
		frappe.throw(_("Write the amount."))
	auto = kind == "Paid leave" or is_owner()
	doc = frappe.get_doc(
		{
			"doctype": "Staff Request",
			"employee": employee,
			"branch": branch,
			"date": getdate(date or nowdate()),
			"kind": kind,
			"amount": amount,
			"days": days,
			"reason": (reason or "").strip(),
			"status": "Approved" if auto else "Pending",
			"requested_by": frappe.session.user,
			"decided_by": frappe.session.user if auto else None,
		}
	)
	doc.insert(ignore_permissions=True)
	return {"name": doc.name, "status": doc.status}


@frappe.whitelist(methods=["POST"])
def decide_request(name: str, status: str) -> dict:
	_guard(True, 'requests_approve')
	from xpos.xpos_restaurant.owner import is_owner

	if not is_owner():
		frappe.throw(_("Only the owner approves this."), frappe.PermissionError)
	if status not in ("Approved", "Rejected"):
		frappe.throw(_("Choose approve or reject."))
	doc = frappe.get_doc("Staff Request", name)
	if doc.status != "Pending" and doc.kind != "Paid leave":
		frappe.throw(_("This was already decided."))
	if _in_approved_month(doc):
		frappe.throw(_("This month's salaries are already approved."))
	doc.status = status
	doc.decided_by = frappe.session.user
	doc.save(ignore_permissions=True)
	return {"name": doc.name, "status": doc.status}


def _in_approved_month(doc) -> bool:
	month = str(doc.date)[:7]
	return bool(
		frappe.db.exists("Staff Payroll", {"month": month, "branch": ["in", [doc.branch or "", ""]], "status": "Approved"})
	)


@frappe.whitelist(methods=["POST"])
def approve_payroll(month: str, branch: str | None = None, advances=None) -> dict:
	"""Lock the month: salaries become an expense owed to the staff (Payroll Payable); advances the
	manager typed are taken off (credited back to the advances account)."""
	_pay_guard()
	_guard(True, 'payroll')
	if isinstance(_scope(branch), list):
		frappe.throw(_("Choose the branch first."))
	branch = branch or (_scope(branch) or None)
	data = get_month(month, branch)
	typed = frappe.parse_json(advances) if isinstance(advances, str) else (advances or {})
	for r in data["rows"]:
		if r["employee"] in typed:
			r["advances"] = round(max(flt(typed.get(r["employee"])), 0), 2)
		r["advances"] = round(min(r["advances"], max(r["gross"] - r["deductions"], 0)), 2)
		r["net"] = round(r["gross"] - r["deductions"] - r["advances"], 2)
	if not data["rows"]:
		frappe.throw(_("Nothing to pay this month."))
	if data["payroll"] and data["payroll"].status == "Approved":
		frappe.throw(_("This month is already approved."))
	from xpos.xpos_restaurant.owner import is_owner

	company = _company()
	gross = sum(r["gross"] for r in data["rows"])
	advances = sum(r["advances"] for r in data["rows"])
	deductions = sum(r["deductions"] for r in data["rows"])
	row_fields = ("employee", "employee_name", "hours", "overtime_hours", "rate", "gross", "leave_days", "bonus", "deductions", "advances", "net")
	rows = [{k: r[k] for k in row_fields} for r in data["rows"]]
	doc = frappe.get_doc("Staff Payroll", data["payroll"].name) if data["payroll"] else frappe.get_doc(
		{"doctype": "Staff Payroll", "month": month, "branch": branch or "", "company": company}
	)
	doc.set("rows", rows)
	doc.total_net = round(gross - deductions - advances, 2)
	if not is_owner():
		# The branch manager prepares the month; the owner approves and pays.
		doc.status = "Prepared"
		doc.prepared_by = frappe.session.user
		doc.flags.ignore_permissions = True
		doc.save()
		return {"name": doc.name, "status": doc.status, "total_net": doc.total_net}

	abbr = frappe.get_cached_value("Company", company, "abbr")
	salary_account = frappe.db.get_value("Account", {"company": company, "account_name": "Salary", "is_group": 0}, "name") or frappe.db.get_value(
		"Account", {"company": company, "root_type": "Expense", "is_group": 0}, "name"
	)
	payable = frappe.db.get_value("Account", {"company": company, "account_name": "Payroll Payable", "is_group": 0}, "name") or f"Payroll Payable - {abbr}"
	advance_account = _advance_account(company)
	# The salary expense goes on each branch's cost center (from its tills).
	by_cc: dict[str, float] = {}
	for r in data["rows"]:
		for b, amount in (r.get("by_branch") or {}).items():
			cc = _branch_cost_center(b) or ""
			by_cc[cc] = by_cc.get(cc, 0) + amount
	lines = [
		{"account": salary_account, "debit_in_account_currency": round(v, 2), **({"cost_center": cc} if cc else {})}
		for cc, v in by_cc.items()
		if round(v, 2)
	]
	diff = round(gross - sum(x["debit_in_account_currency"] for x in lines), 2)
	if diff and lines:
		lines[0]["debit_in_account_currency"] = round(lines[0]["debit_in_account_currency"] + diff, 2)
	if deductions:
		cc = _branch_cost_center(branch) or (lines[0].get("cost_center") if lines else None)
		lines.append({"account": salary_account, "credit_in_account_currency": round(deductions, 2), "user_remark": _("Deductions"), **({"cost_center": cc} if cc else {})})
	if round(gross - deductions - advances, 2):
		lines.append({"account": payable, "credit_in_account_currency": round(gross - deductions - advances, 2)})
	if advances:
		lines.append({"account": advance_account, "credit_in_account_currency": advances, "user_remark": _("Advances taken off")})
	je = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": company,
			"posting_date": min(getdate(nowdate()), get_last_day(getdate(f"{month}-01"))),
			"user_remark": _("Salaries {0}").format(month) + (f" — {branch}" if branch else ""),
			"accounts": lines,
		}
	)
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	doc.status = "Approved"
	doc.approved_by = frappe.session.user
	doc.journal_entry = je.name
	# The month as approved: later changes to rates, shifts or rules don't change it.
	if doc.meta.has_field("xpos_snapshot"):
		doc.xpos_snapshot = json.dumps(freeze_month(month, data["rows"]), ensure_ascii=False, default=str)
	doc.flags.ignore_permissions = True
	doc.save()
	return {"name": doc.name, "status": doc.status, "journal_entry": je.name, "total_net": doc.total_net}


def freeze_month(month: str, rows: list) -> dict:
	"""Salaries (every figure shown on the page) and each employee's attendance, as approved."""
	from xpos.xpos_restaurant import attendance_rules as R

	return {"rows": rows, "attendance": {r["employee"]: R.employee_snapshot(r["employee"], month) for r in rows}, "at": str(frappe.utils.now_datetime())}


def frozen_payroll_rows(payroll_name: str) -> list | None:
	"""An approved month's rows as approved (from its snapshot, else from the rows kept then)."""
	doc = frappe.get_doc("Staff Payroll", payroll_name)
	if doc.get("xpos_snapshot"):
		try:
			return json.loads(doc.xpos_snapshot).get("rows")
		except Exception:
			pass
	out = []
	for r in doc.rows:
		branch = frappe.db.get_value("Employee", r.employee, "branch")
		out.append(
			{
				"employee": r.employee,
				"employee_name": r.employee_name,
				"branch": branch,
				"hours": flt(r.hours),
				"overtime_hours": flt(r.overtime_hours),
				"rate": flt(r.rate),
				"gross": flt(r.gross),
				"leave_days": flt(r.leave_days),
				"bonus": flt(r.bonus),
				"deductions": flt(r.deductions),
				"late_minutes": 0,
				"late_deduction": 0,
				"absent": 0,
				"allowed_absence": 0,
				"absence_pay": 0,
				"absence_deduction": 0,
				"advances": flt(r.advances),
				"net": flt(r.net),
				"by_branch": {branch or "": flt(r.gross)},
			}
		)
	return out


def _branch_cost_center(branch: str | None) -> str | None:
	if not branch:
		return None
	return frappe.db.get_value("POS Profile", {"xpos_branch": branch, "disabled": 0}, "cost_center", order_by="creation asc")


# ------------------------------------------------------------------ reports


def _late_minutes(sh: dict) -> int:
	return int(sh.get("late") or 0)


@frappe.whitelist()
def report_attendance(month: str | None = None, branch: str | None = None) -> list[dict]:
	"""Each employee in the month: days worked, hours, times late, minutes late, leave days."""
	_guard(False, 'staff_reports')
	month = month or nowdate()[:7]
	start, end = _month_bounds(month)
	scope = _scope(branch)
	filters = {"status": "Active", **({"branch": scope} if scope else {})}
	out = []
	for emp in frappe.get_all("Employee", filters=filters, fields=["name", "employee_name", "branch"], order_by="branch asc, employee_name asc"):
		shifts = _shifts_of(emp.name, start, end)
		lates = [m for m in (_late_minutes(s) for s in shifts) if m > 0]
		req = _approved_requests(emp.name, start, end)
		out.append(
			{
				**emp,
				"days": len({str(s["day"]) for s in shifts}),
				"hours": round(sum(s["minutes"] for s in shifts) / 60, 2),
				"late_times": len(lates),
				"late_minutes": sum(lates),
				"leave_days": req["Paid leave"],
			}
		)
	return out


@frappe.whitelist()
def report_cost(month: str | None = None, branch: str | None = None) -> list[dict]:
	"""Salary cost of each branch against its sales in the month."""
	_guard(False, 'staff_reports')
	_pay_guard()
	from xpos.xpos_restaurant.branches import branch_profiles, visible_branches

	month = month or nowdate()[:7]
	start, end = _month_bounds(month)
	cost: dict[str, float] = {}
	for b in visible_branches():
		for r in get_month(month, b)["rows"]:
			for rb, amount in (r.get("by_branch") or {}).items():
				cost[rb or b] = cost.get(rb or b, 0) + amount
			cost[b] = cost.get(b, 0) - flt(r.get("deductions"))
	out = []
	for b in visible_branches():
		if branch and b != branch:
			continue
		profiles = branch_profiles(b)
		sales = flt(
			frappe.db.sql(
				"""SELECT COALESCE(SUM(net_total), 0) FROM `tabSales Invoice` WHERE docstatus = 1
				AND posting_date BETWEEN %(s)s AND %(e)s AND pos_profile IN %(p)s""",
				{"s": start, "e": end, "p": profiles or [""]},
			)[0][0]
		)
		c = round(cost.get(b, 0), 2)
		out.append({"branch": b, "salaries": c, "sales": round(sales, 2), "percent": round(c / sales * 100, 1) if sales else None})
	return out


@frappe.whitelist()
def report_statement(employee: str, year: int | None = None) -> dict:
	"""One employee's account: each month's salary, and every advance, deduction, bonus, leave and meal."""
	_guard(False, 'staff_reports')
	_pay_guard()
	from xpos.xpos_restaurant.branches import check_branch

	emp = frappe.db.get_value("Employee", employee, ["name", "employee_name", "branch", "xpos_hourly_rate"], as_dict=True)
	if not emp:
		frappe.throw(_("Choose the employee."))
	check_branch(emp.branch)
	year = cint(year) or getdate(nowdate()).year
	lines = []
	for p in frappe.get_all(
		"Staff Payroll Row",
		filters={"employee": employee, "parenttype": "Staff Payroll"},
		fields=["parent", "hours", "overtime_hours", "gross", "deductions", "advances", "net"],
	):
		head = frappe.db.get_value("Staff Payroll", p.parent, ["month", "status"], as_dict=True)
		if head and head.status == "Approved" and head.month.startswith(str(year)):
			lines.append({"date": f"{head.month}-28", "kind": "Salary", "amount": flt(p.net), "detail": _("{0} hours, gross {1}").format(flt(p.hours), flt(p.gross))})
	for r in frappe.get_all(
		"Staff Request",
		filters={"employee": employee, "date": ["between", [f"{year}-01-01", f"{year}-12-31"]]},
		fields=["date", "kind", "amount", "days", "reason", "status"],
	):
		lines.append({"date": str(r.date), "kind": r.kind, "amount": flt(r.amount), "days": flt(r.days), "detail": r.reason or "", "status": r.status})
	for m in frappe.get_all(
		"Staff Meal",
		filters={"employee": employee, "status": "Given", "meal_date": ["between", [f"{year}-01-01", f"{year}-12-31"]]},
		fields=["meal_date", "item", "qty"],
	):
		lines.append({"date": str(m.meal_date), "kind": "Meal", "amount": 0, "detail": f"{frappe.db.get_value('Item', m.item, 'item_name') or m.item} × {flt(m.qty)}"})
	lines.sort(key=lambda x: x["date"], reverse=True)
	return {"employee": emp, "year": year, "lines": lines, "leave": leave_balance(employee, year)}


@frappe.whitelist()
def report_meals(month: str | None = None, branch: str | None = None) -> list[dict]:
	"""Staff meals of the month by branch: given, skipped, expired, and what the given ones cost."""
	_guard(False, 'staff_reports')
	month = month or nowdate()[:7]
	start, end = _month_bounds(month)
	scope = _scope(branch)
	filters = {"meal_date": ["between", [start, end]], **({"branch": scope} if scope else {})}
	out: dict[str, dict] = {}
	for m in frappe.get_all("Staff Meal", filters=filters, fields=["branch", "status", "item", "qty", "stock_entry"]):
		row = out.setdefault(m.branch or "", {"branch": m.branch or "", "Given": 0, "Skipped": 0, "Expired": 0, "Waiting": 0, "cost": 0.0})
		row[m.status] = row.get(m.status, 0) + 1
		if m.status == "Given" and m.stock_entry:
			row["cost"] += flt(frappe.db.get_value("Stock Entry", m.stock_entry, "total_outgoing_value"))
	return [{**r, "cost": round(r["cost"], 2)} for r in out.values()]


@frappe.whitelist()
def get_punches(date: str | None = None, branch: str | None = None, employee: str | None = None) -> list[dict]:
	"""Every clock-in / out / permission of a day, with the photo the phone took, newest first."""
	_guard(False, 'attendance')
	day = getdate(date or nowdate())
	scope = _scope(branch)
	filters = {"time": ["between", [f"{day} 00:00:00", f"{day} 23:59:59"]]}
	if employee:
		filters["employee"] = employee
	meta = frappe.get_meta("Employee Checkin")
	fields = ["name", "employee", "employee_name", "time", "log_type", "device_id"]
	for f in ("xpos_photo", "xpos_kind", "xpos_branch"):
		if meta.has_field(f):
			fields.append(f)
	rows = frappe.get_all("Employee Checkin", filters=filters, fields=fields, order_by="time desc", limit_page_length=500)
	if scope:
		allowed = set(scope) if isinstance(scope, (list, tuple)) else {scope}
		if isinstance(scope, list) and scope and scope[0] == "in":
			allowed = set(scope[1])
		emp_branch = dict(frappe.get_all("Employee", filters={"name": ["in", list({r.employee for r in rows}) or [""]]}, fields=["name", "branch"], as_list=True))
		rows = [r for r in rows if (r.get("xpos_branch") or emp_branch.get(r.employee)) in allowed]
	return [
		{
			"name": r.name,
			"employee": r.employee,
			"employee_name": r.employee_name,
			"time": str(r.time),
			"log_type": r.log_type,
			"kind": r.get("xpos_kind") or "",
			"branch": r.get("xpos_branch") or "",
			"photo": r.get("xpos_photo") or "",
			"source": r.device_id or "",
		}
		for r in rows
	]
