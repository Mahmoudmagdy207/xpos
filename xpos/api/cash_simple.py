"""The simple Expenses & Cash screen: record an expense, the drawers' expenses, each cash box /
payment method's book with its running balance, shift closings with over/short, and drawer counts.

Expenses are saved as Journal Entries on the branch's cost center, so the profit of each branch
stays right. A branch manager sees and records for their branch only.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from xpos.xpos_restaurant.branches import branch_profiles, check_branch, user_branches, visible_branches

ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner", "Accounts Manager", "Accounts User"}


def _guard(write: bool = False, part=None):
	from xpos.xpos_restaurant.access import require

	def legacy():
		if not ROLES & set(frappe.get_roles()):
			frappe.throw(_("Only a manager can use this screen."), frappe.PermissionError)
		return True

	require(part or 'cash', write, legacy)


def _company() -> str:
	return frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")


def _dates(from_date, to_date):
	to_date = getdate(to_date or nowdate())
	return getdate(from_date or add_days(to_date, -6)), to_date


def _profiles(branch: str | None) -> list[str] | None:
	"""The tills to look at: the branch's, or every till this user may see (None = all)."""
	if branch:
		check_branch(branch)
		return branch_profiles(branch) or [""]
	mine = user_branches()
	if mine is None:
		return None
	return [p for b in mine for p in branch_profiles(b)] or [""]


def _branch_cost_center(branch: str | None) -> str | None:
	if not branch:
		return None
	return frappe.db.get_value("POS Profile", {"xpos_branch": branch, "disabled": 0}, "cost_center", order_by="creation asc")


def _modes() -> list[dict]:
	company = _company()
	out = []
	for m in frappe.get_all("Mode of Payment", filters={"enabled": 1}, fields=["name", "type"], order_by="name asc"):
		acc = frappe.db.get_value("Mode of Payment Account", {"parent": m.name, "company": company}, "default_account")
		if acc:
			out.append({"mode": m.name, "type": m.type, "account": acc})
	return out


@frappe.whitelist()
def get_cash_context() -> dict:
	_guard(False, ['cash'])
	company = _company()
	expense_accounts = frappe.get_all(
		"Account",
		filters={"company": company, "root_type": "Expense", "is_group": 0, "disabled": 0, "account_type": ["not in", ["Cost of Goods Sold", "Stock Adjustment", "Depreciation"]]},
		fields=["name", "account_name"],
		order_by="account_name asc",
	)
	return {
		"branches": visible_branches(),
		"modes": _modes(),
		"expense_accounts": [{"account": a.name, "name": a.account_name} for a in expense_accounts],
	}


def _expense_account(company: str, account: str) -> str:
	"""An expense account, or a new kind of expense (e.g. "Electricity") made under Indirect Expenses."""
	account = (account or "").strip()
	if not account:
		frappe.throw(_("Choose the kind of expense."))
	if frappe.db.get_value("Account", account, ["company", "root_type"]) == (company, "Expense"):
		return account
	found = frappe.db.get_value("Account", {"company": company, "account_name": account, "root_type": "Expense", "is_group": 0}, "name")
	if found:
		return found
	parent = frappe.db.get_value("Account", {"company": company, "account_name": "Indirect Expenses", "is_group": 1}, "name") or frappe.db.get_value(
		"Account", {"company": company, "root_type": "Expense", "is_group": 1}, "name", order_by="lft desc"
	)
	acc = frappe.get_doc({"doctype": "Account", "account_name": account, "parent_account": parent, "company": company, "is_group": 0})
	acc.flags.ignore_permissions = True
	acc.insert()
	return acc.name


@frappe.whitelist(methods=["POST"])
def add_expense(branch: str, account: str, amount: float, mode: str, date: str | None = None, note: str | None = None, replaces: str | None = None) -> dict:
	"""An expense paid from a cash box / payment method, on the branch's cost center. With
	``replaces``: a correction (the old expense is cancelled once this one is saved)."""
	_guard(True, 'expenses')
	check_branch(branch)
	if replaces:
		from xpos.api.undo import _check

		_check("expenses")
	amount = flt(amount)
	if amount <= 0:
		frappe.throw(_("Write the amount."))
	company = _company()
	from xpos.xpos_restaurant.approvals import check as needs_owner

	pending = needs_owner(
		"expense",
		amount,
		branch,
		"xpos.api.cash_simple.add_expense",
		{"branch": branch, "account": account, "amount": amount, "mode": mode, "date": date, "note": note, "replaces": replaces},
		f"{account} · {mode}" + (f" · {note}" if note else ""),
	)
	if pending:
		return pending
	account = _expense_account(company, account)
	paid_from = frappe.db.get_value("Mode of Payment Account", {"parent": mode, "company": company}, "default_account")
	if not paid_from:
		frappe.throw(_("{0} has no account set.").format(mode))
	cc = _branch_cost_center(branch) or frappe.get_cached_value("Company", company, "cost_center")
	je = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": company,
			"posting_date": getdate(date or nowdate()),
			"user_remark": ((note or "").strip() + f" — {branch}").strip(" —"),
			"accounts": [
				{"account": account, "debit_in_account_currency": amount, "cost_center": cc},
				{"account": paid_from, "credit_in_account_currency": amount, "cost_center": cc},
			],
		}
	)
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	if replaces:
		from xpos.api.undo import cancel_expense

		cancel_expense(replaces, _("Corrected: replaced by {0}").format(je.name))
	return {"name": je.name}


@frappe.whitelist()
def get_expense(name: str) -> dict:
	"""One expense, to correct it (the form is filled with it)."""
	_guard(False, 'expenses')
	je = frappe.get_doc("Journal Entry", name)
	debit = next((a for a in je.accounts if flt(a.debit) > 0), None)
	credit = next((a for a in je.accounts if flt(a.credit) > 0), None)
	if not debit or not credit:
		frappe.throw(_("Not found."))
	mode = frappe.db.get_value("Mode of Payment Account", {"default_account": credit.account, "company": je.company}, "parent") or ""
	branch = next((b for b in frappe.get_all("Branch", pluck="name") if _branch_cost_center(b) == debit.cost_center), "")
	note = (je.user_remark or "")
	if branch and note.endswith(f" — {branch}"):
		note = note[: -len(f" — {branch}")]
	elif note == branch:
		note = ""
	return {
		"name": je.name,
		"branch": branch,
		"account": debit.account,
		"kind": frappe.db.get_value("Account", debit.account, "account_name"),
		"amount": flt(debit.debit),
		"mode": mode,
		"date": str(je.posting_date),
		"note": note,
		"docstatus": je.docstatus,
	}


@frappe.whitelist()
def get_expenses(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> list[dict]:
	"""Expenses recorded here and the drawers' expenses, newest first."""
	_guard(False, 'expenses')
	start, end = _dates(from_date, to_date)
	company = _company()
	ccs = None
	if branch:
		check_branch(branch)
		ccs = [_branch_cost_center(branch) or ""]
	elif user_branches() is not None:
		ccs = [_branch_cost_center(b) or "" for b in user_branches()]
	cc_branch = {_branch_cost_center(b): b for b in frappe.get_all("Branch", pluck="name")}
	rows = frappe.db.sql(
		f"""SELECT je.name, je.posting_date, je.user_remark, je.owner, jea.account, jea.debit, jea.cost_center
		FROM `tabJournal Entry` je INNER JOIN `tabJournal Entry Account` jea ON jea.parent = je.name
		INNER JOIN `tabAccount` a ON a.name = jea.account
		WHERE je.docstatus = 1 AND je.company = %(c)s AND je.posting_date BETWEEN %(s)s AND %(e)s
			AND a.root_type = 'Expense' AND jea.debit > 0 {"AND jea.cost_center IN %(cc)s" if ccs else ""}
		ORDER BY je.posting_date DESC, je.creation DESC LIMIT 500""",
		{"c": company, "s": start, "e": end, "cc": ccs},
		as_dict=True,
	)
	names = dict(frappe.get_all("Account", filters={"company": company, "root_type": "Expense"}, fields=["name", "account_name"], as_list=True))
	return [
		{
			"name": r.name,
			"date": str(r.posting_date),
			"kind": names.get(r.account, r.account),
			"amount": flt(r.debit),
			"branch": cc_branch.get(r.cost_center, ""),
			"note": (r.user_remark or "").replace("POS Expense", _("POS Expense")),
			"by": frappe.utils.get_fullname(r.owner),
			"from_drawer": bool(frappe.db.exists("POS Cash Movement", {"journal_entry": r.name})),
		}
		for r in rows
	]


@frappe.whitelist()
def get_cash_book(mode: str, from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Every in and out of one cash box / payment method, with the balance after each."""
	_guard(False, 'cash_book')
	company = _company()
	account = frappe.db.get_value("Mode of Payment Account", {"parent": mode, "company": company}, "default_account")
	if not account:
		frappe.throw(_("{0} has no account set.").format(mode))
	start, end = _dates(from_date, to_date)
	opening = flt(
		frappe.db.sql(
			"""SELECT SUM(debit - credit) FROM `tabGL Entry` WHERE account=%s AND is_cancelled=0 AND posting_date < %s""",
			(account, start),
		)[0][0]
	)
	rows = frappe.get_all(
		"GL Entry",
		filters={"account": account, "is_cancelled": 0, "posting_date": ["between", [start, end]]},
		fields=["posting_date", "voucher_type", "voucher_no", "debit", "credit", "remarks", "party"],
		order_by="posting_date asc, creation asc",
		limit_page_length=3000,
	)
	bal, out = opening, []
	labels = {
		"Sales Invoice": "Sales",
		"POS Invoice": "Sales",
		"Journal Entry": "Expense / entry",
		"Payment Entry": "Payment",
		"Purchase Invoice": "Purchase",
		"POS Closing Shift": "Shift closing",
	}
	for r in rows:
		bal += flt(r.debit) - flt(r.credit)
		out.append(
			{
				"date": str(r.posting_date),
				"kind": labels.get(r.voucher_type, r.voucher_type),
				"doc": r.voucher_no,
				"party": r.party or "",
				"in": flt(r.debit),
				"out": flt(r.credit),
				"balance": round(bal, 2),
			}
		)
	out.reverse()
	return {"mode": mode, "opening": round(opening, 2), "closing": round(bal, 2), "rows": out}


@frappe.whitelist()
def get_closings(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> list[dict]:
	"""Closed shifts with what was expected, counted, and over/short for each payment method."""
	_guard(False, 'closings')
	start, end = _dates(from_date, to_date)
	profiles = _profiles(branch)
	filters = {"docstatus": 1, "posting_date": ["between", [start, end]]}
	if profiles is not None:
		filters["pos_profile"] = ["in", profiles]
	out = []
	for c in frappe.get_all(
		"POS Closing Shift",
		filters=filters,
		fields=["name", "posting_date", "period_end_date", "pos_profile", "user", "grand_total"],
		order_by="period_end_date desc",
		limit_page_length=300,
	):
		lines = frappe.get_all(
			"POS Closing Shift Detail",
			filters={"parent": c.name},
			fields=["mode_of_payment", "expected_amount", "closing_amount", "difference"],
		)
		diff = sum(flt(x.difference) for x in lines)
		out.append(
			{
				"name": c.name,
				"date": str(c.period_end_date or c.posting_date)[:16],
				"till": c.pos_profile,
				"branch": frappe.db.get_value("POS Profile", c.pos_profile, "xpos_branch") or "",
				"cashier": frappe.utils.get_fullname(c.user),
				"sales": flt(c.grand_total),
				"difference": round(diff, 2),
				"lines": [{"mode": x.mode_of_payment, "expected": flt(x.expected_amount), "counted": flt(x.closing_amount), "difference": flt(x.difference)} for x in lines],
			}
		)
	return out


@frappe.whitelist()
def get_drawer_counts(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> list[dict]:
	"""Surprise drawer counts during shifts."""
	_guard(False, 'closings')
	start, end = _dates(from_date, to_date)
	profiles = _profiles(branch)
	filters = {"count_time": ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]]}
	if profiles is not None:
		filters["pos_profile"] = ["in", profiles]
	return [
		{
			"name": d.name,
			"time": str(d.count_time)[:16],
			"till": d.pos_profile,
			"cashier": frappe.utils.get_fullname(d.cashier),
			"counted_by": frappe.utils.get_fullname(d.counted_by),
			"mode": d.mode_of_payment,
			"expected": flt(d.expected_amount),
			"counted": flt(d.counted_amount),
			"difference": flt(d.difference),
			"result": d.result,
			"notes": d.notes or "",
		}
		for d in frappe.get_all(
			"Drawer Count",
			filters=filters,
			fields=["name", "count_time", "pos_profile", "cashier", "counted_by", "mode_of_payment", "expected_amount", "counted_amount", "difference", "result", "notes"],
			order_by="count_time desc",
			limit_page_length=300,
		)
	]


@frappe.whitelist(methods=["POST"])
def fund_returns_safe(branch: str, amount: float, mode: str, note: str | None = None) -> dict:
	"""Money put in the branch's returns safe, taken from another cash box (e.g. the cash)."""
	_guard(True, "cash_book")
	check_branch(branch)
	amount = flt(amount)
	if amount <= 0:
		frappe.throw(_("Write the amount."))
	from xpos.api.order_returns import returns_safe

	company = _company()
	safe = returns_safe(branch)
	to_acc = frappe.db.get_value("Mode of Payment Account", {"parent": safe, "company": company}, "default_account")
	from_acc = frappe.db.get_value("Mode of Payment Account", {"parent": mode, "company": company}, "default_account")
	if not from_acc:
		frappe.throw(_("{0} has no account set.").format(mode))
	if from_acc == to_acc:
		frappe.throw(_("Choose another cash box to take the money from."))
	cc = _branch_cost_center(branch) or frappe.get_cached_value("Company", company, "cost_center")
	je = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": company,
			"posting_date": nowdate(),
			"user_remark": (_("Into the returns safe") + (f" — {note.strip()}" if (note or "").strip() else "") + f" — {branch}"),
			"accounts": [
				{"account": to_acc, "debit_in_account_currency": amount, "cost_center": cc},
				{"account": from_acc, "credit_in_account_currency": amount, "cost_center": cc},
			],
		}
	)
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	from xpos.api.order_returns import safe_balance

	return {"name": je.name, "safe": safe, "balance": round(safe_balance(branch), 2)}
