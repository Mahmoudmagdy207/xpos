"""An advance or a bonus paid to an employee from the cashier drawer.

* Someone the owner gave the power (Jobs: "staff_cash") allows it with their own user and
  password, or gives it themselves. A person who has that power never allows it for themselves,
  nor for another who has it: then only the owner or the admin.
* An advance is at most what the employee earned this month so far (hours they worked x their hourly
  rate, plus approved overtime) less the advances and deductions of the month. It is taken off the
  salary. A bonus is handed over now and is not paid again with the salary.
* Works without internet: the cashier keeps the list (what each one may still take) and the
  payment goes up later; the server then records it as it happened (marked when it broke a rule).
Every payment is a Staff Request (Staff > Advances & leave) and a payout from the drawer.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime, nowdate

PART = "staff_cash"
BONUS_ACCOUNT = "مكافآت الموظفين"
KINDS = ("Advance", "Bonus")


def _till(pos_profile: str) -> None:
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)


def _power(user: str | None) -> bool:
	from xpos.api.active_orders import may_approve

	return bool(user) and may_approve(user, PART)


def _owner(user: str | None) -> bool:
	from xpos.xpos_restaurant.owner import is_owner

	return bool(user) and frappe.db.get_value("User", user, "enabled") and is_owner(user)


def _bonus_account(company: str) -> str:
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{BONUS_ACCOUNT} - {abbr}"
	if frappe.db.exists("Account", name):
		return name
	parent = (
		frappe.db.get_value("Account", {"company": company, "root_type": "Expense", "is_group": 1, "account_name": ["like", "%Indirect Expenses%"]}, "name")
		or frappe.db.get_value("Account", {"company": company, "root_type": "Expense", "is_group": 1}, "name")
	)
	frappe.get_doc(
		{"doctype": "Account", "account_name": BONUS_ACCOUNT, "company": company, "parent_account": parent, "is_group": 0, "root_type": "Expense", "account_type": "Expense Account"}
	).insert(ignore_permissions=True)
	return name


def _room(emp: dict, today) -> dict:
	"""What the employee earned this month so far and may still take as an advance."""
	from xpos.api.staff import _approved_requests, _shifts_of

	start = today.replace(day=1)
	minutes = sum(r["minutes"] for r in _shifts_of(emp["name"], start, today))
	ot = frappe.get_all(
		"Staff Overtime",
		filters={"employee": emp["name"], "status": "Approved", "attendance_date": ["between", [start, today]]},
		fields=["approved_minutes", "multiplier"],
	)
	ot_hours = sum(flt(o.approved_minutes) / 60 * (flt(o.multiplier) or 1) for o in ot)
	rate = flt(emp.get("xpos_hourly_rate"))
	earned = round((minutes / 60 + ot_hours) * rate, 2)
	req = _approved_requests(emp["name"], start, today)
	taken = round(flt(req["Advance"]) + flt(req["Deduction"]), 2)
	return {"hours": round(minutes / 60, 2), "rate": rate, "earned": earned, "taken": taken, "room": round(max(earned - taken, 0), 2)}


@frappe.whitelist()
def get_staff_cash(pos_profile: str) -> dict:
	"""The till's employees and what each may still take (kept on the cashier for offline)."""
	_till(pos_profile)
	branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
	filters = {"status": "Active"}
	if branch:
		filters["branch"] = branch
	today = getdate(nowdate())
	out = []
	for emp in frappe.get_all("Employee", filters=filters, fields=["name", "employee_name", "user_id", "xpos_hourly_rate"], order_by="employee_name"):
		out.append(
			{
				"employee": emp.name,
				"employee_name": emp.employee_name,
				"user_id": emp.user_id or "",
				# Has the power to allow these: only the owner / admin allows theirs.
				"power": _power(emp.user_id),
				# Only what may still be taken: the cashier never sees pay or hours.
				"room": _room(emp, today)["room"],
			}
		)
	company = frappe.db.get_value("POS Profile", pos_profile, "company")
	abbr = frappe.get_cached_value("Company", company, "abbr") if company else ""
	from xpos.api.staff import ADVANCE_ACCOUNT

	return {
		"month": str(today)[:7],
		"at": str(now_datetime())[:16],
		"employees": out,
		# Their payouts show under these in the drawer list.
		"advance_account": f"{ADVANCE_ACCOUNT} - {abbr}",
		"bonus_account": f"{BONUS_ACCOUNT} - {abbr}",
	}


def _check(employee: dict, kind: str, amount: float, approver: str, room: float) -> str:
	"""The rule this payment breaks ('' when none)."""
	if not _power(approver):
		return _("{0} does not have the power to approve this.").format(frappe.db.get_value("User", approver, "full_name") or approver)
	if (employee.get("user_id") and employee["user_id"] == approver and not _owner(approver)) or (
		_power(employee.get("user_id")) and not _owner(approver)
	):
		return _("Only the owner or the admin can approve this for someone who has the power to approve it.")
	if kind == "Advance" and amount - room > 0.005:
		# No figure: the cashier must not learn what the employee earns or has left.
		return _("This amount is more than this employee can take now.")
	return ""


@frappe.whitelist(methods=["POST"])
def pay_staff(payload: str | dict) -> dict:
	"""Pay an advance / a bonus from the drawer. Safe to send twice (client_request_id)."""
	from xpos.api.active_orders import _take_token
	from xpos.api.cash_movements import _create_cash_movement_record, ensure_cash_movement_allowed
	from xpos.api.profiles import resolve_pos_profile
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import get_mode_of_payment_account as get_bank_cash_account  # no Company permission check (see staff_cash)

	p = json.loads(payload) if isinstance(payload, str) else dict(payload or {})
	pos_profile = p.get("pos_profile")
	_till(pos_profile)
	client_id = str(p.get("client_request_id") or "")[:140]
	if client_id:
		done = frappe.db.get_value("Staff Request", {"xpos_client_id": client_id}, ["name", "status"], as_dict=True)
		if done:
			return {"name": done.name, "duplicate": True}
	kind = p.get("kind")
	if kind not in KINDS:
		frappe.throw(_("Choose advance or bonus."))
	amount = round(flt(p.get("amount")), 2)
	if amount <= 0:
		frappe.throw(_("Write the amount."))
	emp = frappe.db.get_value("Employee", p.get("employee"), ["name", "employee_name", "user_id", "branch", "xpos_hourly_rate", "company"], as_dict=True)
	if not emp:
		frappe.throw(_("Choose the employee."))
	reason = str(p.get("reason") or "").strip()[:300]
	offline = 1 if cint(p.get("offline")) else 0
	if p.get("token"):
		data = _take_token(p["token"], "staff_cash")
		approver = data["user"]
		reason = reason or data.get("reason") or ""
	else:
		approver = str(p.get("approver") or "")
		# Online without a token: only the signed-in user allowing it themselves.
		if not offline and approver != frappe.session.user:
			frappe.throw(_("The approval expired. Ask for it again."), frappe.PermissionError)
	try:
		when = get_datetime(p.get("at")) if p.get("at") else now_datetime()
	except Exception:
		when = now_datetime()
	room = _room(emp, getdate(when))["room"]
	broken = _check({"user_id": emp.user_id, "employee_name": emp.employee_name}, kind, amount, approver, room)
	if broken and not offline:
		frappe.throw(broken, frappe.PermissionError)
	# Paid without internet already: it is recorded as it happened, the broken rule written on it.
	note = f" ⚠ {broken}" if broken else ""

	opening_name = p.get("pos_opening_shift")
	opening = frappe.get_doc("POS Opening Shift", opening_name) if opening_name and frappe.db.exists("POS Opening Shift", opening_name) else None
	profile = resolve_pos_profile(pos_profile)
	ensure_cash_movement_allowed(profile, "Expense")
	if not offline:
		from xpos.api.cash_movements import ensure_drawer_has

		ensure_drawer_has(opening, amount)
	company = opening.company if opening else profile.company
	from xpos.api.staff import _advance_account

	account = _advance_account(company) if kind == "Advance" else _bonus_account(company)
	cost_center = profile.get("cost_center") or frappe.db.get_value("Company", company, "cost_center")
	cash_account = profile.get("default_source_account") or get_bank_cash_account(profile.get("cash_mode_of_payment") or "Cash", company).get("account")
	label = _("Advance") if kind == "Advance" else _("Bonus")
	remarks = f"{label}: {emp.employee_name}" + (f" — {reason}" if reason else "")
	je = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"posting_date": getdate(when) if offline else nowdate(),
			"company": company,
			"user_remark": remarks,
			"accounts": [
				{"account": account, "debit_in_account_currency": amount, "cost_center": cost_center, "user_remark": remarks},
				{"account": cash_account, "credit_in_account_currency": amount, "cost_center": cost_center, "user_remark": remarks},
			],
		}
	)
	je.insert(ignore_permissions=True)
	je.submit()
	movement = None
	if opening:
		movement = _create_cash_movement_record(
			pos_profile=pos_profile,
			pos_opening_shift=opening.name,
			source_account=cash_account,
			target_account=account,
			expense_account=account,
			movement_type="Expense",
			amount=amount,
			remarks=remarks,
			journal_entry=je.name,
			company=company,
			client_request_id=client_id or None,
		)
	doc = frappe.get_doc(
		{
			"doctype": "Staff Request",
			"employee": emp.name,
			"branch": emp.branch,
			"date": getdate(when),
			"kind": kind,
			"amount": amount,
			"reason": (reason + note).strip(),
			"status": "Approved",
			"requested_by": frappe.session.user,
			"decided_by": approver if frappe.db.exists("User", approver) else None,
			"xpos_paid_cash": 1,
			"xpos_pos_profile": pos_profile,
			"xpos_offline": offline,
			"xpos_client_id": client_id or None,
			"xpos_cash_movement": (movement or {}).get("name"),
		}
	)
	doc.insert(ignore_permissions=True)
	# Sent after its shift was closed (no internet then): the closing shows it now.
	if movement and opening.status == "Closed":
		from xpos.api.shifts import refresh_closing_expected

		refresh_closing_expected(opening.name)
	return {"name": doc.name, "room": round(room - amount, 2) if kind == "Advance" else room}
