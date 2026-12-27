"""The simple Sales & profit screen: invoices, sales and profit of each item, profit and loss of
each branch, the sales trend, and kitchen tickets. A branch manager sees their branch only."""

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, flt, getdate, nowdate

from xpos.xpos_restaurant.branches import branch_profiles, check_branch, user_branches, visible_branches

ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner", "Accounts Manager", "Accounts User", "Sales Manager"}


def _hm(t) -> str:
	parts = str(t or "0:00").split(":")
	return f"{int(parts[0]):02d}:{parts[1][:2]}" if len(parts) > 1 else str(t)


def _guard(write: bool = False, part=None):
	from xpos.xpos_restaurant.access import require

	def legacy():
		if not ROLES & set(frappe.get_roles()):
			frappe.throw(_("Only a manager can see the reports."), frappe.PermissionError)
		return True

	require(part or 'reports', write, legacy)


def _company() -> str:
	return frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")


def _dates(from_date, to_date):
	to_date = getdate(to_date or nowdate())
	return getdate(from_date or to_date), to_date


def _branches(branch: str | None) -> list[str]:
	if branch:
		check_branch(branch)
		return [branch]
	return visible_branches()


def _profiles(branch: str | None) -> list[str]:
	return [p for b in _branches(branch) for p in branch_profiles(b)] or [""]


def _cost_centers(branch: str | None) -> list[str]:
	ccs = {frappe.db.get_value("POS Profile", p, "cost_center") for p in _profiles(branch)}
	return [c for c in ccs if c] or [""]


@frappe.whitelist()
def get_report_context() -> dict:
	_guard(False, ['reports'])
	return {"branches": visible_branches()}


@frappe.whitelist()
def get_invoices(branch: str | None = None, from_date: str | None = None, to_date: str | None = None, search: str | None = None) -> dict:
	_guard(False, 'sales_reports')
	start, end = _dates(from_date, to_date)
	filters = {"docstatus": 1, "posting_date": ["between", [start, end]], "pos_profile": ["in", _profiles(branch)]}
	fields = ["name", "posting_date", "posting_time", "customer_name", "grand_total", "is_return", "pos_profile", "owner"]
	meta = frappe.get_meta("Sales Invoice")
	for f in ("xpos_receipt_no", "xpos_order_type"):
		if meta.has_field(f):
			fields.append(f)
	rows = frappe.get_all("Sales Invoice", filters=filters, fields=fields, order_by="posting_date desc, posting_time desc", limit_page_length=1000)
	q = (search or "").strip().lower()
	if q:
		rows = [r for r in rows if q in (r.name or "").lower() or q in (r.get("xpos_receipt_no") or "").lower() or q in (r.customer_name or "").lower()]
	pays = {}
	for p in frappe.get_all("Sales Invoice Payment", filters={"parent": ["in", [r.name for r in rows] or [""]], "amount": ["!=", 0]}, fields=["parent", "mode_of_payment"]):
		pays.setdefault(p.parent, set()).add(p.mode_of_payment)
	branch_of = {p: frappe.db.get_value("POS Profile", p, "xpos_branch") for p in {r.pos_profile for r in rows}}
	out = [
		{
			"name": r.name,
			"receipt": r.get("xpos_receipt_no") or "",
			"time": f"{r.posting_date} {_hm(r.posting_time)}",
			"customer": r.customer_name,
			"type": r.get("xpos_order_type") or "",
			"total": flt(r.grand_total),
			"is_return": bool(r.is_return),
			"paid_by": " + ".join(sorted(pays.get(r.name, []))),
			"branch": branch_of.get(r.pos_profile) or "",
			"cashier": frappe.utils.get_fullname(r.owner),
		}
		for r in rows
	]
	return {"rows": out, "total": round(sum(r["total"] for r in out), 2), "count": len([r for r in out if not r["is_return"]])}


@frappe.whitelist()
def get_invoice(name: str) -> dict:
	_guard(False, 'sales_reports')
	doc = frappe.get_doc("Sales Invoice", name)
	if doc.pos_profile not in _profiles(None):
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	return {
		"name": doc.name,
		"receipt": doc.get("xpos_receipt_no") or "",
		"customer": doc.customer_name,
		"time": f"{doc.posting_date} {_hm(doc.posting_time)}",
		"lines": [{"item_name": d.item_name, "qty": flt(d.qty), "rate": flt(d.rate), "amount": flt(d.amount)} for d in doc.items],
		"taxes": [{"name": t.description, "amount": flt(t.tax_amount)} for t in doc.taxes],
		"discount": flt(doc.discount_amount),
		"total": flt(doc.grand_total),
		"payments": [{"mode": p.mode_of_payment, "amount": flt(p.amount)} for p in doc.payments if flt(p.amount)],
	}


@frappe.whitelist()
def get_items(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Each item sold: quantity, sales, what its materials cost (from the stock taken), profit."""
	_guard(False, 'sales_reports')
	start, end = _dates(from_date, to_date)
	args = {"s": start, "e": end, "p": _profiles(branch)}
	sales = frappe.db.sql(
		"""SELECT i.item_code, i.item_name, i.item_group, SUM(i.qty) qty, SUM(i.base_net_amount) amount
		FROM `tabSales Invoice Item` i INNER JOIN `tabSales Invoice` s ON s.name = i.parent
		WHERE s.docstatus = 1 AND s.posting_date BETWEEN %(s)s AND %(e)s AND s.pos_profile IN %(p)s
		GROUP BY i.item_code, i.item_name, i.item_group""",
		args,
		as_dict=True,
	)
	# Cost: the stock value that left for each sold item (its recipe materials, or itself).
	cost = {}
	for code, value in frappe.db.sql(
		"""SELECT COALESCE(pk.parent_item, sii.item_code), SUM(-sle.stock_value_difference)
		FROM `tabStock Ledger Entry` sle
		INNER JOIN `tabSales Invoice` s ON s.name = sle.voucher_no
		LEFT JOIN `tabPacked Item` pk ON pk.name = sle.voucher_detail_no
		LEFT JOIN `tabSales Invoice Item` sii ON sii.name = sle.voucher_detail_no
		WHERE sle.voucher_type = 'Sales Invoice' AND sle.is_cancelled = 0 AND s.docstatus = 1
			AND s.posting_date BETWEEN %(s)s AND %(e)s AND s.pos_profile IN %(p)s
		GROUP BY COALESCE(pk.parent_item, sii.item_code)""",
		args,
	):
		if code:
			cost[code] = flt(value)
	rows = []
	for r in sales:
		c = round(cost.get(r.item_code, 0), 2)
		amount = round(flt(r.amount), 2)
		rows.append(
			{
				"item": r.item_code,
				"item_name": r.item_name,
				"group": r.item_group,
				"qty": flt(r.qty),
				"amount": amount,
				"cost": c,
				"profit": round(amount - c, 2),
				"margin": round((amount - c) / amount * 100, 1) if amount else 0,
			}
		)
	rows.sort(key=lambda x: -x["amount"])
	from xpos.xpos_restaurant.access import can_see

	if not can_see("costs"):  # this job sees what sold, not what it cost
		for r in rows:
			r["cost"] = r["profit"] = 0
		return {"rows": rows, "total": round(sum(r["amount"] for r in rows), 2), "cost": 0, "profit": 0, "hide_costs": 1}
	return {
		"rows": rows,
		"total": round(sum(r["amount"] for r in rows), 2),
		"cost": round(sum(r["cost"] for r in rows), 2),
		"profit": round(sum(r["profit"] for r in rows), 2),
	}


@frappe.whitelist()
def get_profit_and_loss(from_date: str | None = None, to_date: str | None = None) -> dict:
	"""For each branch: sales, cost of materials, gross profit, each kind of expense, net profit."""
	_guard(False, 'costs')
	start, end = _dates(from_date, to_date)
	company = _company()
	out = []
	for b in _branches(None):
		ccs = _cost_centers(b)
		rows = frappe.db.sql(
			"""SELECT a.root_type, a.account_type, a.account_name, SUM(g.credit - g.debit) amt
			FROM `tabGL Entry` g INNER JOIN `tabAccount` a ON a.name = g.account
			WHERE g.is_cancelled = 0 AND g.company = %(c)s AND g.posting_date BETWEEN %(s)s AND %(e)s
				AND g.cost_center IN %(cc)s AND a.root_type IN ('Income', 'Expense')
			GROUP BY a.root_type, a.account_type, a.account_name""",
			{"c": company, "s": start, "e": end, "cc": ccs},
			as_dict=True,
		)
		income = sum(flt(r.amt) for r in rows if r.root_type == "Income")
		cogs = -sum(flt(r.amt) for r in rows if r.root_type == "Expense" and r.account_type == "Cost of Goods Sold")
		expenses = [
			{"name": r.account_name, "amount": round(-flt(r.amt), 2)}
			for r in rows
			if r.root_type == "Expense" and r.account_type != "Cost of Goods Sold" and abs(flt(r.amt)) > 0.005
		]
		total_exp = sum(e["amount"] for e in expenses)
		# Of the sales: orders made free after a complaint (already off the sales; shown to see
		# what complaints cost).
		comp = frappe.db.sql(
			"""SELECT COUNT(*), SUM(refund_amount) FROM `tabXPOS Order Return` WHERE kind = 'Free' AND branch = %s AND DATE(at) BETWEEN %s AND %s""",
			(b, start, end),
		) if frappe.db.exists("DocType", "XPOS Order Return") else [(0, 0)]
		out.append(
			{
				"branch": b,
				"sales": round(income, 2),
				"cogs": round(cogs, 2),
				"gross": round(income - cogs, 2),
				"expenses": sorted(expenses, key=lambda e: -e["amount"]),
				"total_expenses": round(total_exp, 2),
				"net": round(income - cogs - total_exp, 2),
				"compensation": {"count": int(comp[0][0] or 0), "amount": round(flt(comp[0][1]), 2)},
			}
		)
	return {"from": str(start), "to": str(end), "branches": out}


@frappe.whitelist()
def get_trend(from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Sales of each day for each branch."""
	_guard(False, 'sales_reports')
	to_date = getdate(to_date or nowdate())
	from_date = getdate(from_date or add_days(to_date, -29))
	if date_diff(to_date, from_date) > 370:
		frappe.throw(_("Choose a year or less."))
	days = [str(add_days(from_date, i)) for i in range(date_diff(to_date, from_date) + 1)]
	series = []
	for b in _branches(None):
		data = dict(
			(str(d), flt(t))
			for d, t in frappe.db.sql(
				"""SELECT posting_date, SUM(grand_total) FROM `tabSales Invoice` WHERE docstatus = 1
				AND posting_date BETWEEN %(s)s AND %(e)s AND pos_profile IN %(p)s GROUP BY posting_date""",
				{"s": from_date, "e": to_date, "p": branch_profiles(b) or [""]},
			)
		)
		series.append({"branch": b, "values": [round(data.get(d, 0), 2) for d in days]})
	return {"days": days, "series": series}


@frappe.whitelist()
def get_kitchen_tickets(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> list[dict]:
	_guard(False, ['sales_reports', 'kitchen_report'])
	start, end = _dates(from_date, to_date)
	rows = frappe.get_all(
		"Kitchen Order",
		filters={"creation": ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]], "pos_profile": ["in", _profiles(branch)]},
		fields=["name", "ticket_no", "status", "order_type", "table_no", "customer_name", "kitchen_station", "creation", "started_at", "ready_at", "served_at", "is_cancellation"],
		order_by="creation desc",
		limit_page_length=500,
	)

	def minutes(a, b):
		return round((frappe.utils.get_datetime(b) - frappe.utils.get_datetime(a)).total_seconds() / 60) if a and b else None

	return [
		{
			"name": r.name,
			"ticket": r.ticket_no,
			"time": str(r.creation)[:16],
			"status": r.status,
			"type": r.order_type or "",
			"table": r.table_no or "",
			"customer": r.customer_name or "",
			"station": r.kitchen_station or "",
			"prep_minutes": minutes(r.creation, r.ready_at),
			"cancelled": bool(r.is_cancellation),
		}
		for r in rows
	]


@frappe.whitelist()
def get_kitchen_times(branch: str | None = None, from_date: str | None = None, to_date: str | None = None, late_minutes: int | None = None) -> dict:
	"""How long the kitchen takes (only when the kitchen screen is used: times come from its
	Start / Ready buttons): each order, each section and branch, each item, and the late ones."""
	_guard(False, ['sales_reports', 'kitchen_report'])
	from frappe.utils import cint, get_datetime

	from xpos.api.kitchen import station_label

	start, end = _dates(from_date, to_date)
	if not late_minutes:
		late_minutes = cint(frappe.db.get_value("Branch", branch, "xpos_late_minutes")) if branch and frappe.get_meta("Branch").has_field("xpos_late_minutes") else 0
	late = cint(late_minutes) or 15
	till_branch = {}
	for b in _branches(branch):
		for p in branch_profiles(b):
			till_branch[p] = b
	tickets = frappe.get_all(
		"Kitchen Order",
		filters={
			"creation": ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]],
			"pos_profile": ["in", list(till_branch) or [""]],
			"is_cancellation": 0,
			"status": ["!=", "Cancelled"],
		},
		fields=["name", "ticket_no", "order_no", "kitchen_station", "pos_profile", "order_type", "table_no", "customer_name", "creation", "started_at", "ready_at"],
		order_by="creation asc",
		limit_page_length=5000,
	)

	def mins(a, b):
		if not (a and b):
			return None
		m = round((get_datetime(b) - get_datetime(a)).total_seconds() / 60, 1)
		# A negative or over-3-hour time is a clock change (winter time) or a ticket left open: left out.
		return m if 0 <= m <= 180 else None

	labels: dict[str, str] = {}
	orders: dict[tuple, dict] = {}
	sections: dict[tuple, list] = {}
	branches: dict[str, list] = {}
	items: dict[str, dict] = {}
	for t in tickets:
		label = labels.setdefault(t.kitchen_station, station_label(t.kitchen_station))
		total = mins(t.creation, t.ready_at)
		wait = mins(t.creation, t.started_at)
		cook = mins(t.started_at or t.creation, t.ready_at)
		b = till_branch.get(t.pos_profile, "")
		key = (str(t.creation)[:10], t.order_no or t.ticket_no, b)
		o = orders.setdefault(
			key,
			{"ticket": t.order_no or t.ticket_no, "day": key[0], "time": str(t.creation)[11:16], "branch": b, "type": t.order_type or "", "who": t.table_no or t.customer_name or "", "sections": [], "total": None, "wait": None},
		)
		o["sections"].append({"label": label, "minutes": total, "wait": wait, "cook": cook})
		if total is not None:
			o["total"] = max(o["total"] or 0, total)
			sections.setdefault((label, b), []).append(total)
		if wait is not None:
			o["wait"] = max(o["wait"] or 0, wait)
		if total is None:
			continue
		for row in frappe.get_all("Kitchen Order Item", filters={"parent": t.name}, fields=["item_name", "qty"]):
			i = items.setdefault(row.item_name, {"item": row.item_name, "times": [], "qty": 0})
			i["times"].append(total)
			i["qty"] += float(row.qty or 0)

	for o in orders.values():
		if o["total"] is not None:
			branches.setdefault(o["branch"], []).append(o["total"])
		o["late"] = bool(o["total"] is not None and o["total"] > late)

	def stats(xs):
		return {"count": len(xs), "avg": round(sum(xs) / len(xs), 1) if xs else 0, "max": max(xs) if xs else 0, "late": sum(1 for x in xs if x > late)}

	order_rows = sorted(orders.values(), key=lambda o: (o["day"], o["time"]), reverse=True)
	done = [o["total"] for o in order_rows if o["total"] is not None]
	return {
		"late_minutes": late,
		"summary": {**stats(done), "orders": len(order_rows), "open": sum(1 for o in order_rows if o["total"] is None)},
		"orders": order_rows[:500],
		"late": [o for o in order_rows if o["late"]][:200],
		"sections": sorted(({"label": k[0], "branch": k[1], **stats(v)} for k, v in sections.items()), key=lambda r: -r["avg"]),
		"branches": sorted(({"branch": k, **stats(v)} for k, v in branches.items()), key=lambda r: -r["avg"]),
		"items": sorted(({"item": i["item"], "qty": i["qty"], **stats(i["times"])} for i in items.values()), key=lambda r: -r["avg"])[:200],
	}
