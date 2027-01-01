"""Shift reports: every cashier shift (open or closed) — what it sold, by payment method and order
type, the closing (expected / counted / over-short), every item sold (extras and returns apart),
expenses from the drawer, drivers settled, discounts and staff meals.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from xpos.xpos_restaurant.branches import user_branches

VIEW_ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner"}


def _guard():
	from xpos.xpos_restaurant.access import require

	require("shift_reports", False, lambda: bool(VIEW_ROLES & set(frappe.get_roles())), _("Only a manager can see the shift reports."))


def _till_branch() -> dict[str, str]:
	return {p.name: p.xpos_branch or "" for p in frappe.get_all("POS Profile", fields=["name", "xpos_branch"])}


def _allowed_tills(branch: str | None) -> list[str] | None:
	"""Tills this user may see (None: all)."""
	mine = user_branches()
	tills = _till_branch()
	if branch:
		if mine is not None and branch not in mine:
			frappe.throw(_("You manage {0} only.").format(", ".join(mine)), frappe.PermissionError)
		return [t for t, b in tills.items() if b == branch]
	if mine is None:
		return None
	return [t for t, b in tills.items() if b in mine]


def _check_shift(name: str):
	till = frappe.db.get_value("POS Opening Shift", name, "pos_profile")
	if not till:
		frappe.throw(_("Shift not found."))
	allowed = _allowed_tills(None)
	if allowed is not None and till not in allowed:
		frappe.throw(_("You can't open this shift."), frappe.PermissionError)
	return till


def _sales_by_shift(names: list[str]) -> dict:
	if not names:
		return {}
	rows = frappe.db.sql(
		"""SELECT pos_opening_shift AS shift, is_return, COUNT(*) AS n, SUM(grand_total) AS total
		FROM `tabSales Invoice` WHERE docstatus = 1 AND pos_opening_shift IN %(names)s
		GROUP BY pos_opening_shift, is_return""",
		{"names": names},
		as_dict=True,
	)
	out = {}
	for r in rows:
		s = out.setdefault(r.shift, {"orders": 0, "sales": 0.0, "returns": 0.0})
		if cint(r.is_return):
			s["returns"] += flt(r.total)
		else:
			s["orders"] += cint(r.n)
			s["sales"] += flt(r.total)
	return out


@frappe.whitelist()
def get_shifts(
	branch: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
	cashier: str | None = None,
	status: str | None = None,
) -> dict:
	_guard()
	end = getdate(to_date or nowdate())
	start = getdate(from_date or add_days(end, -6))
	tills = _allowed_tills(branch)
	filters = {"docstatus": 1, "period_start_date": ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]]}
	if tills is not None:
		filters["pos_profile"] = ["in", tills or [""]]
	if cashier:
		filters["user"] = cashier
	if status in ("Open", "Closed"):
		filters["status"] = status
	shifts = frappe.get_all(
		"POS Opening Shift",
		filters=filters,
		fields=["name", "pos_profile", "user", "period_start_date", "status"],
		order_by="period_start_date desc",
		limit_page_length=300,
	)
	names = [s.name for s in shifts]
	sales = _sales_by_shift(names)
	closings = {}
	if names:
		for c in frappe.get_all(
			"POS Closing Shift",
			filters={"pos_opening_shift": ["in", names], "docstatus": 1},
			fields=["name", "pos_opening_shift", "period_end_date"],
		):
			diff = sum(
				flt(d)
				for d in frappe.get_all("POS Closing Shift Detail", filters={"parent": c.name}, pluck="difference")
			)
			closings[c.pos_opening_shift] = {"closed": str(c.period_end_date or "")[:16], "difference": round(diff, 2)}
	branches = _till_branch()
	rows = []
	for s in shifts:
		sold = sales.get(s.name, {})
		closing = closings.get(s.name, {})
		rows.append(
			{
				"name": s.name,
				"till": s.pos_profile,
				"branch": branches.get(s.pos_profile, ""),
				"cashier": frappe.utils.get_fullname(s.user),
				"user": s.user,
				"opened": str(s.period_start_date or "")[:16],
				"closed": closing.get("closed", ""),
				"status": "Open" if s.status == "Open" else "Closed",
				"orders": sold.get("orders", 0),
				"sales": round(sold.get("sales", 0.0), 2),
				"returns": round(sold.get("returns", 0.0), 2),
				"difference": closing.get("difference"),
			}
		)
	mine = user_branches()
	all_branches = frappe.get_all("Branch", pluck="name", order_by="name asc")
	cashiers = sorted({(s.user, frappe.utils.get_fullname(s.user)) for s in shifts}, key=lambda x: x[1])
	return {
		"rows": rows,
		"branches": all_branches if mine is None else [b for b in all_branches if b in mine],
		"cashiers": [{"user": u, "name": n} for u, n in cashiers],
		"from_date": str(start),
		"to_date": str(end),
	}


@frappe.whitelist()
def get_shift(name: str) -> dict:
	"""Everything about one shift, ready to read or print."""
	_guard()
	return _shift_data(name)


@frappe.whitelist()
def print_shift(name: str) -> dict:
	"""The full shift report printed at closing / drawer count (branch option): the shift's own
	cashier may print theirs; anyone else needs shift reports or the drawer count."""
	from xpos.xpos_restaurant.access import require
	from xpos.xpos_restaurant.cashier_rules import actor

	if frappe.db.get_value("POS Opening Shift", name, "user") != actor():
		try:
			_guard()
		except frappe.PermissionError:
			require(["drawer", "closings"], False, lambda: bool(VIEW_ROLES & set(frappe.get_roles())), _("Only a manager can see the shift reports."))
	data = _shift_data(name)
	till = frappe.db.get_value("POS Opening Shift", name, "pos_profile")
	data["full_close"] = frappe.utils.cint(frappe.db.get_value("POS Profile", till, "xpos_full_close_report")) if frappe.get_meta("POS Profile").has_field("xpos_full_close_report") else 0
	return data


def _meals(name: str) -> list[dict]:
	try:
		from xpos.api.staff_meals import shift_meals

		return shift_meals(name)
	except Exception:
		return []


def _shift_data(name: str) -> dict:
	till = _check_shift(name)
	op = frappe.get_doc("POS Opening Shift", name)
	closing_name = frappe.db.get_value("POS Closing Shift", {"pos_opening_shift": name, "docstatus": 1}, "name")
	closing = frappe.get_doc("POS Closing Shift", closing_name) if closing_name else None

	invoices = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "pos_opening_shift": name},
		fields=["name", "is_return", "grand_total", "discount_amount", "xpos_order_type", "xpos_driver", "xpos_delivery_status", "return_against"]
		+ (["xpos_return_kind", "xpos_return_reason"] if frappe.get_meta("Sales Invoice").has_field("xpos_return_kind") else []),
		limit_page_length=0,
	)
	sales = [i for i in invoices if not cint(i.is_return)]
	returns = [i for i in invoices if cint(i.is_return)]
	names = [i.name for i in invoices] or [""]

	# Payments by method (sales and returns together: a return pays back)
	pays = frappe.db.sql(
		"""SELECT mode_of_payment AS mode, SUM(amount) AS amount FROM `tabSales Invoice Payment`
		WHERE parent IN %(names)s GROUP BY mode_of_payment ORDER BY amount DESC""",
		{"names": names},
		as_dict=True,
	)
	change = flt(
		frappe.db.sql("SELECT SUM(change_amount) FROM `tabSales Invoice` WHERE name IN %(names)s", {"names": names})[0][0]
	)
	# Change handed back comes out of the drawer: taken off the cash method (paid 500 for 200 = 200).
	if change:
		by_mode = {p.mode: p for p in pays}
		for inv_name, amt in frappe.db.sql(
			"SELECT name, change_amount FROM `tabSales Invoice` WHERE name IN %(names)s AND change_amount > 0", {"names": names}
		):
			modes = frappe.get_all("Sales Invoice Payment", filters={"parent": inv_name, "amount": [">", 0]}, pluck="mode_of_payment", order_by="idx asc")
			cash = next((m for m in modes if frappe.get_cached_value("Mode of Payment", m, "type") == "Cash"), modes[0] if modes else None)
			if cash in by_mode:
				by_mode[cash].amount = flt(by_mode[cash].amount) - flt(amt)
		pays = sorted(pays, key=lambda p: -flt(p.amount))

	# Order types
	types = {}
	for i in sales:
		t = types.setdefault(i.xpos_order_type or "Takeaway", {"type": i.xpos_order_type or "Takeaway", "orders": 0, "amount": 0.0})
		t["orders"] += 1
		t["amount"] += flt(i.grand_total)

	# Items: main items, extras (modifiers) and returns apart
	lines = frappe.db.sql(
		"""SELECT sii.item_code, sii.item_name, sii.qty, sii.amount, sii.discount_amount, si.is_return,
			IFNULL(sii.xpos_modifier_of, '') AS modifier_of
		FROM `tabSales Invoice Item` sii INNER JOIN `tabSales Invoice` si ON si.name = sii.parent
		WHERE si.name IN %(names)s""",
		{"names": names},
		as_dict=True,
	)
	groups = {"items": {}, "extras": {}, "returns": {}}
	item_discounts = 0.0
	for line in lines:
		key = "returns" if cint(line.is_return) else "extras" if line.modifier_of else "items"
		g = groups[key].setdefault(line.item_code, {"item": line.item_code, "name": line.item_name, "qty": 0.0, "amount": 0.0})
		g["qty"] += abs(flt(line.qty))
		g["amount"] += abs(flt(line.amount))
		if key != "returns":
			item_discounts += flt(line.discount_amount) * abs(flt(line.qty))
	item_groups = {k: sorted(v.values(), key=lambda x: (-x["qty"], x["name"])) for k, v in groups.items()}

	# Expenses / deposits from the drawer
	moves = frappe.get_all(
		"POS Cash Movement",
		filters={"pos_opening_shift": name, "docstatus": 1},
		fields=["movement_type", "amount", "remarks", "expense_account", "creation"],
		order_by="creation asc",
	) if frappe.db.exists("DocType", "POS Cash Movement") else []

	# Orders that went out with a driver in this shift (settled, or still out), by driver, each
	# marked shop driver / outside driver, and the two kinds added up.
	out_now = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 0, "pos_opening_shift": name, "xpos_driver": ["is", "set"], "xpos_delivery_status": "Out"},
		fields=["name", "grand_total", "xpos_driver"],
		limit_page_length=0,
	) if frappe.get_meta("Sales Invoice").has_field("xpos_driver") else []
	drivers = {}
	for i, still_out in [(i, False) for i in sales if i.xpos_driver] + [(i, True) for i in out_now]:
		d = drivers.setdefault(i.xpos_driver, {"driver": i.xpos_driver, "orders": 0, "amount": 0.0, "out": 0})
		d["orders"] += 1
		d["amount"] += flt(i.grand_total)
		if still_out:
			d["out"] += 1
	kinds = {"Shop": {"type": "Shop", "orders": 0, "amount": 0.0}, "External": {"type": "External", "orders": 0, "amount": 0.0}}
	for d in drivers.values():
		info = frappe.db.get_value("Delivery Driver", d["driver"], ["driver_name", "driver_type"], as_dict=True) or {}
		d["name"] = info.get("driver_name") or d["driver"]
		d["type"] = "External" if info.get("driver_type") == "External" else "Shop"
		d["amount"] = round(d["amount"], 2)
		kinds[d["type"]]["orders"] += d["orders"]
		kinds[d["type"]]["amount"] = round(kinds[d["type"]]["amount"] + d["amount"], 2)

	# Staff meals handed over by this cashier during the shift
	end = closing.period_end_date if closing else frappe.utils.now_datetime()
	meals = frappe.get_all(
		"Staff Meal",
		filters={"given_by": op.user, "status": "Given", "given_at": ["between", [op.period_start_date, end]]},
		fields=["employee_name", "item", "qty", "given_at"],
		order_by="given_at asc",
	) if frappe.db.exists("DocType", "Staff Meal") else []
	for m in meals:
		m["item_name"] = frappe.db.get_value("Item", m.item, "item_name") or m.item
		m["given_at"] = str(m.given_at)[11:16]

	closing_rows = []
	if closing:
		for d in closing.get("payment_reconciliation") or []:
			closing_rows.append(
				{
					"mode": d.mode_of_payment,
					"opening": flt(d.opening_amount),
					"expected": flt(d.expected_amount),
					"counted": flt(d.closing_amount),
					"difference": flt(d.difference),
				}
			)
	gross = sum(flt(i.grand_total) for i in sales)
	# Returns of this shift's orders, free orders, and money paid back here for orders of earlier
	# shifts (out of this drawer like a payout, not taken off this shift's sales).
	from xpos.api.order_returns import shift_returns

	sorted_returns = shift_returns(name, returns)
	ret = sorted_returns["own"]["amount"]
	free_total = sum(f["amount"] for f in sorted_returns["free"])
	invoice_discounts = sum(flt(i.discount_amount) for i in sales)
	return {
		"name": op.name,
		"till": till,
		"branch": frappe.db.get_value("POS Profile", till, "xpos_branch") or "",
		"cashier": frappe.utils.get_fullname(op.user),
		"opened": str(op.period_start_date or "")[:16],
		"closed": str(closing.period_end_date)[:16] if closing else "",
		"closed_by": frappe.utils.get_fullname(closing.owner) if closing else "",
		"status": "Closed" if closing else "Open",
		"opening": [{"mode": b.mode_of_payment, "amount": flt(b.amount)} for b in (op.get("balance_details") or [])],
		"totals": {
			"orders": len(sales),
			"sales": round(gross, 2),
			"returns": round(ret, 2),
			"returns_count": sorted_returns["own"]["count"],
			"free": round(free_total, 2),
			"free_count": len(sorted_returns["free"]),
			"old_refunds": round(sum(o["amount"] for o in sorted_returns["old"]), 2),
			"net": round(gross - ret - free_total, 2),
			"discounts": round(invoice_discounts + item_discounts, 2),
			"average": round(gross / len(sales), 2) if sales else 0,
			"change": round(change, 2),
		},
		"payments": [{"mode": p.mode, "amount": round(flt(p.amount), 2)} for p in pays],
		"order_types": sorted(types.values(), key=lambda x: -x["amount"]),
		"closing": closing_rows,
		"items": item_groups["items"],
		"extras": item_groups["extras"],
		"returned_items": item_groups["returns"],
		"cash_moves": [
			{
				"type": m.movement_type,
				"amount": flt(m.amount),
				"note": m.remarks or "",
				"account": (m.expense_account or "").rsplit(" - ", 1)[0],
				"time": str(m.creation)[11:16],
			}
			for m in moves
		],
		"drivers": sorted(drivers.values(), key=lambda x: -x["amount"]),
		"driver_types": [k for k in kinds.values() if k["orders"]],
		"meals": [{"employee": m.employee_name, "item": m.item_name, "qty": flt(m.qty) or 1, "employee_name": m.employee_name, "item_name": m.item_name, "given_at": m.given_at} for m in meals],
		# Money out of the drawer (the same section the cashier's paper has).
		"payouts": [
			{"label": (m.remarks or (m.expense_account or "").rsplit(" - ", 1)[0] or _("Expense")), "amount": flt(m.amount)}
			for m in moves
			if m.movement_type != "Deposit"
		],
		# The invoices counted here (the cashier adds only what is not among them).
		"invoices": [i.name for i in invoices],
		"free_orders": sorted_returns["free"],
		"old_refunds": sorted_returns["old"],
		# Returns made on the cashier that the server has (the cashier adds only the others).
		"return_ids": sorted_returns["ids"],
		# Orders still out with a driver when this was read (already in the drivers list here).
		"out_invoices": [i.name for i in out_now],
		# Orders of this shift returned / made free later, in another shift (this closing stays as it was).
		"returned_later": [
			{"invoice": r.invoice, "kind": r.kind, "amount": flt(r.refund_amount), "shift": r.pos_opening_shift or "", "at": str(r.at or "")[:16]}
			for r in frappe.get_all(
				"XPOS Order Return",
				filters={"original_shift": name, "pos_opening_shift": ["!=", name]},
				fields=["invoice", "kind", "refund_amount", "pos_opening_shift", "at"],
				order_by="at asc",
			)
		] if frappe.db.exists("DocType", "XPOS Order Return") else [],
	}
