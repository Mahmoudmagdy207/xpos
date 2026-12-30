"""The owner's / manager's restaurant dashboard, branch by branch.

One call returns, for every branch the user may see (a branch manager: theirs only):
today's sales, orders, average order and rough profit, compared with yesterday, the same day
last week and the average of the last four same weekdays; what is going on right now (open
shifts, orders out with drivers, kitchen tickets, staff in, staff late, materials running low);
and two charts (last 7 days per branch, today by hour).
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from xpos.xpos_restaurant.branches import branch_profiles, visible_branches

MANAGER_ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner"}
OLD_TICKET_HOURS = 12  # a kitchen ticket still open after this was left behind


def _sales(profiles: list[str], day) -> tuple[float, int]:
	if not profiles:
		return 0.0, 0
	row = frappe.db.sql(
		"""SELECT COALESCE(SUM(grand_total), 0), COUNT(*) FROM `tabSales Invoice`
		WHERE docstatus = 1 AND is_return = 0 AND posting_date = %(d)s AND pos_profile IN %(p)s""",
		{"d": day, "p": profiles},
	)[0]
	returns = frappe.db.sql(
		"""SELECT COALESCE(SUM(grand_total), 0) FROM `tabSales Invoice`
		WHERE docstatus = 1 AND is_return = 1 AND posting_date = %(d)s AND pos_profile IN %(p)s""",
		{"d": day, "p": profiles},
	)[0][0]
	return flt(row[0]) + flt(returns), cint(row[1])


def _profit(cost_centers: list[str], day) -> float:
	"""Income minus cost of goods booked to the branch's cost centers that day (rough profit)."""
	if not cost_centers:
		return 0.0
	row = frappe.db.sql(
		"""SELECT
			COALESCE(SUM(CASE WHEN a.root_type = 'Income' THEN g.credit - g.debit ELSE 0 END), 0),
			COALESCE(SUM(CASE WHEN a.account_type = 'Cost of Goods Sold' THEN g.debit - g.credit ELSE 0 END), 0)
		FROM `tabGL Entry` g INNER JOIN `tabAccount` a ON a.name = g.account
		WHERE g.is_cancelled = 0 AND g.posting_date = %(d)s AND g.cost_center IN %(c)s""",
		{"d": day, "c": cost_centers},
	)[0]
	return flt(row[0]) - flt(row[1])


def _now(branch: str, profiles: list[str], warehouses: list[str]) -> dict:
	"""What is going on in the branch right now."""
	out = {"open_shifts": 0, "out_orders": 0, "out_total": 0.0, "kitchen": 0, "staff_in": 0, "staff_late": 0, "low_stock": []}
	if profiles:
		out["open_shifts"] = frappe.db.count("POS Opening Shift", {"status": "Open", "docstatus": 1, "pos_profile": ["in", profiles]})
		if frappe.get_meta("Sales Invoice").has_field("xpos_delivery_status"):
			row = frappe.db.sql(
				"""SELECT COUNT(*), COALESCE(SUM(grand_total), 0) FROM `tabSales Invoice`
				WHERE docstatus = 0 AND xpos_delivery_status = 'Out' AND pos_profile IN %(p)s""",
				{"p": profiles},
			)[0]
			out["out_orders"], out["out_total"] = cint(row[0]), flt(row[1])
		if frappe.db.exists("DocType", "Kitchen Order"):
			# Tickets of the last hours; older ones still open were left behind (shown apart).
			since = frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-OLD_TICKET_HOURS)
			open_ = {"status": ["in", ("New", "Preparing", "Ready")], "pos_profile": ["in", profiles]}
			out["kitchen"] = frappe.db.count("Kitchen Order", {**open_, "creation": [">=", since]})
			out["kitchen_old"] = frappe.db.count("Kitchen Order", {**open_, "creation": ["<", since]})
	# Staff: who is in now (last punch today is IN) and who came late today.
	if frappe.db.exists("DocType", "Employee Checkin"):
		employees = frappe.get_all("Employee", filters={"branch": branch, "status": "Active"}, pluck="name")
		if employees:
			last = frappe.db.sql(
				"""SELECT c.employee, c.log_type FROM `tabEmployee Checkin` c
				INNER JOIN (SELECT employee, MAX(time) t FROM `tabEmployee Checkin`
					WHERE DATE(time) = %(d)s AND employee IN %(e)s GROUP BY employee) m
				ON m.employee = c.employee AND m.t = c.time""",
				{"d": nowdate(), "e": employees},
			)
			out["staff_in"] = sum(1 for _e, kind in last if kind == "IN")
			if frappe.db.exists("DocType", "Attendance") and frappe.get_meta("Attendance").has_field("late_entry"):
				out["staff_late"] = frappe.db.count(
					"Attendance",
					{"employee": ["in", employees], "attendance_date": nowdate(), "late_entry": 1, "docstatus": ["<", 2]},
				)
	# Materials at or under the branch store's re-order level (Item > Auto re-order, per store).
	if warehouses and frappe.db.exists("DocType", "Item Reorder"):
		out["low_stock"] = [
			{"item": r[0], "item_name": r[1], "qty": flt(r[2]), "min": flt(r[3]), "warehouse": r[4]}
			for r in frappe.db.sql(
				"""SELECT r.parent, i.item_name, COALESCE(b.actual_qty, 0), r.warehouse_reorder_level, r.warehouse
				FROM `tabItem Reorder` r
				INNER JOIN `tabItem` i ON i.name = r.parent
				LEFT JOIN `tabBin` b ON b.item_code = r.parent AND b.warehouse = r.warehouse
				WHERE r.warehouse IN %(w)s AND r.warehouse_reorder_level > 0
					AND COALESCE(b.actual_qty, 0) <= r.warehouse_reorder_level
				ORDER BY i.item_name LIMIT 30""",
				{"w": warehouses},
			)
		]
	return out


def _hours(profiles: list[str], day) -> list[float]:
	hours = [0.0] * 24
	if not profiles:
		return hours
	for h, total in frappe.db.sql(
		"""SELECT HOUR(posting_time), COALESCE(SUM(grand_total), 0) FROM `tabSales Invoice`
		WHERE docstatus = 1 AND posting_date = %(d)s AND pos_profile IN %(p)s GROUP BY HOUR(posting_time)""",
		{"d": day, "p": profiles},
	):
		if h is not None:
			hours[cint(h)] = flt(total)
	return hours


@frappe.whitelist()
def get_dashboard() -> dict:
	from xpos.xpos_restaurant.access import require

	require("dashboard", False, lambda: bool(MANAGER_ROLES & set(frappe.get_roles())), _("Only a manager can see the dashboard."))
	from xpos.xpos_restaurant.access import can_see

	show_costs = can_see("costs")
	today = getdate(nowdate())
	days7 = [add_days(today, -i) for i in range(6, -1, -1)]
	weeks4 = [add_days(today, -7 * i) for i in range(1, 5)]
	branches = []
	for b in visible_branches():
		profiles = branch_profiles(b)
		if not profiles:
			continue  # a branch with no till yet sells nothing
		ccs = sorted({c for c in frappe.get_all("POS Profile", filters={"name": ["in", profiles]}, pluck="cost_center") if c})
		whs = sorted({w for w in frappe.get_all("POS Profile", filters={"name": ["in", profiles]}, pluck="warehouse") if w})
		sales, orders = _sales(profiles, today)
		yesterday = _sales(profiles, add_days(today, -1))[0]
		last_week = _sales(profiles, add_days(today, -7))[0]
		avg4 = sum(_sales(profiles, d)[0] for d in weeks4) / 4
		branches.append(
			{
				"branch": b,
				"sales": sales,
				"orders": orders,
				"avg_order": sales / orders if orders else 0,
				"profit": _profit(ccs, today) if show_costs else None,
				"compare": {"yesterday": yesterday, "last_week": last_week, "avg4": avg4},
				"now": _now(b, profiles, whs),
				"days": [_sales(profiles, d)[0] for d in days7],
				"hours": _hours(profiles, today),
			}
		)
	company = frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
	currency = frappe.db.get_value("Company", company, "default_currency") if company else ""
	return {"date": str(today), "days": [str(d) for d in days7], "currency": currency, "branches": branches}


@frappe.whitelist(methods=["POST"])
def close_old_tickets() -> dict:
	"""Kitchen tickets left open for hours (never served on the screen): marked served, for the
	branches this manager sees. Nothing else changes (orders and invoices stay as they are)."""
	if not MANAGER_ROLES & set(frappe.get_roles()):
		frappe.throw(_("Not allowed"), frappe.PermissionError)
	profiles = [p for b in visible_branches() for p in branch_profiles(b)]
	if not profiles:
		return {"closed": 0}
	since = frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-OLD_TICKET_HOURS)
	names = frappe.get_all(
		"Kitchen Order",
		filters={"status": ["in", ("New", "Preparing", "Ready")], "pos_profile": ["in", profiles], "creation": ["<", since]},
		pluck="name",
	)
	for n in names:
		frappe.db.set_value("Kitchen Order", n, "status", "Served", update_modified=False)
	return {"closed": len(names)}
