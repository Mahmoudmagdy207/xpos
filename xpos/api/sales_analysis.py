"""Sales analysis on the Sales & profit screen: busy hours, order kinds, cashiers, and the menu
(which items sell and which earn).

Everything is from what was actually sold: the amount on each invoice line (the price at that
time, after discounts) and the stock value that left for it at that time. A price changed today
does not change yesterday's sales or profit. Costs and profit are shown only to a job that may
see costs."""

import frappe
from frappe import _
from frappe.utils import flt

from xpos.api.reports_simple import _dates, _guard, _profiles


def _can_costs() -> bool:
	from xpos.xpos_restaurant.access import can_see

	return can_see("costs")


def _branch_of() -> dict:
	return {p.name: p.xpos_branch or "" for p in frappe.get_all("POS Profile", fields=["name", "xpos_branch"])}


def _fields(*names) -> str:
	meta = frappe.get_meta("Sales Invoice")
	return ", ".join(f"s.{n}" if meta.has_field(n) else f"NULL AS {n}" for n in names)


# ------------------------------------------------------------------ busy hours


@frappe.whitelist()
def get_peak_hours(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Orders and sales by hour of the day and day of the week (to plan staff and preparation)."""
	_guard(False, "sales_reports")
	start, end = _dates(from_date, to_date)
	rows = frappe.db.sql(
		"""SELECT HOUR(s.posting_time) h, DAYOFWEEK(s.posting_date) d, COUNT(*) n, SUM(s.grand_total) amount
		FROM `tabSales Invoice` s
		WHERE s.docstatus = 1 AND s.is_return = 0 AND s.posting_date BETWEEN %(s)s AND %(e)s AND s.pos_profile IN %(p)s
		GROUP BY HOUR(s.posting_time), DAYOFWEEK(s.posting_date)""",
		{"s": start, "e": end, "p": _profiles(branch)},
		as_dict=True,
	)
	# MySQL: 1 = Sunday … 7 = Saturday. The screen starts the week on Saturday.
	order = [7, 1, 2, 3, 4, 5, 6]
	grid = {(r.d, r.h): r for r in rows}
	hours = sorted({r.h for r in rows})
	days = len({r.d for r in rows}) or 1
	cells = [
		{"day": i, "hours": [{"hour": h, "orders": int(grid[(d, h)].n) if (d, h) in grid else 0, "amount": round(flt(grid[(d, h)].amount), 2) if (d, h) in grid else 0} for h in hours]}
		for i, d in enumerate(order)
	]
	by_hour = []
	for h in hours:
		n = sum(int(r.n) for r in rows if r.h == h)
		a = sum(flt(r.amount) for r in rows if r.h == h)
		by_hour.append({"hour": h, "orders": n, "amount": round(a, 2), "avg": round(a / n, 2) if n else 0})
	n_days = (end - start).days + 1
	return {"hours": hours, "days": cells, "by_hour": by_hour, "period_days": n_days, "weekdays_seen": days}


# ------------------------------------------------------------------ order kinds


def _kind(r) -> str:
	if r.xpos_source == "WhatsApp":
		return "Online pickup" if r.xpos_pickup else "Online delivery"
	if r.xpos_pickup:
		return "Phone pickup"
	return r.xpos_order_type or "Takeaway"


@frappe.whitelist()
def get_order_kinds(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Dine in / takeaway / delivery / online / pickup: how many, how much, the average order."""
	_guard(False, "sales_reports")
	start, end = _dates(from_date, to_date)
	rows = frappe.db.sql(
		f"""SELECT s.pos_profile, s.grand_total, s.is_return, {_fields("xpos_order_type", "xpos_source", "xpos_pickup")}
		FROM `tabSales Invoice` s
		WHERE s.docstatus = 1 AND s.posting_date BETWEEN %(s)s AND %(e)s AND s.pos_profile IN %(p)s""",
		{"s": start, "e": end, "p": _profiles(branch)},
		as_dict=True,
	)
	branch_of = _branch_of()
	kinds, per_branch = {}, {}
	for r in rows:
		k = _kind(r)
		b = branch_of.get(r.pos_profile, "")
		for key, bucket in ((k, kinds), ((b, k), per_branch)):
			x = bucket.setdefault(key, {"orders": 0, "amount": 0.0, "returns": 0.0})
			if r.is_return:
				x["returns"] += -flt(r.grand_total)
			else:
				x["orders"] += 1
			x["amount"] += flt(r.grand_total)
	total = sum(x["amount"] for x in kinds.values()) or 1
	out = [
		{"kind": k, "orders": x["orders"], "amount": round(x["amount"], 2), "returns": round(x["returns"], 2), "avg": round(x["amount"] / x["orders"], 2) if x["orders"] else 0, "share": round(x["amount"] / total * 100, 1)}
		for k, x in kinds.items()
	]
	out.sort(key=lambda r: -r["amount"])
	branches = [
		{"branch": b, "kind": k, "orders": x["orders"], "amount": round(x["amount"], 2), "avg": round(x["amount"] / x["orders"], 2) if x["orders"] else 0}
		for (b, k), x in sorted(per_branch.items(), key=lambda kv: (kv[0][0], -kv[1]["amount"]))
	]
	return {"rows": out, "branches": branches}


# ------------------------------------------------------------------ cashiers


@frappe.whitelist()
def get_cashiers(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Each cashier: orders, sales, the average order, discounts given, returns, cancelled
	invoices, and the drawer over / short at closing."""
	_guard(False, "sales_reports")
	start, end = _dates(from_date, to_date)
	args = {"s": start, "e": end, "p": _profiles(branch)}
	inv = frappe.db.sql(
		"""SELECT s.owner, s.docstatus, s.is_return, COUNT(*) n, SUM(s.grand_total) amount, SUM(s.discount_amount) disc
		FROM `tabSales Invoice` s
		WHERE s.docstatus IN (1, 2) AND s.posting_date BETWEEN %(s)s AND %(e)s AND s.pos_profile IN %(p)s
		GROUP BY s.owner, s.docstatus, s.is_return""",
		args,
		as_dict=True,
	)
	# Discounts on the lines (a price lowered on one item).
	line_disc = dict(
		frappe.db.sql(
			"""SELECT s.owner, SUM(GREATEST(i.price_list_rate - i.rate, 0) * i.qty)
			FROM `tabSales Invoice Item` i INNER JOIN `tabSales Invoice` s ON s.name = i.parent
			WHERE s.docstatus = 1 AND s.is_return = 0 AND s.posting_date BETWEEN %(s)s AND %(e)s AND s.pos_profile IN %(p)s
				AND i.price_list_rate > 0
			GROUP BY s.owner""",
			args,
		)
	)
	people = {}

	def p(user):
		return people.setdefault(user, {"user": user, "name": frappe.utils.get_fullname(user), "orders": 0, "sales": 0.0, "discounts": 0.0, "returns": 0, "returned": 0.0, "cancelled": 0, "shifts": 0, "over_short": 0.0})

	for r in inv:
		x = p(r.owner)
		if r.docstatus == 2:
			x["cancelled"] += int(r.n)
		elif r.is_return:
			x["returns"] += int(r.n)
			x["returned"] += -flt(r.amount)
		else:
			x["orders"] += int(r.n)
			x["sales"] += flt(r.amount)
			x["discounts"] += flt(r.disc)
	for user, v in line_disc.items():
		p(user)["discounts"] += flt(v)
	from xpos.xpos_restaurant.access import can_see

	see_drawer = can_see("closings")
	if see_drawer:
		for c in frappe.db.sql(
			"""SELECT c.user, COUNT(DISTINCT c.name) n, SUM(d.difference) diff
			FROM `tabPOS Closing Shift` c LEFT JOIN `tabPOS Closing Shift Detail` d ON d.parent = c.name
			WHERE c.docstatus = 1 AND DATE(c.period_end_date) BETWEEN %(s)s AND %(e)s AND c.pos_profile IN %(p)s
			GROUP BY c.user""",
			args,
			as_dict=True,
		):
			x = p(c.user)
			x["shifts"] = int(c.n)
			x["over_short"] = flt(c.diff)
	rows = []
	for x in people.values():
		x["avg"] = round(x["sales"] / x["orders"], 2) if x["orders"] else 0
		x["discount_pct"] = round(x["discounts"] / (x["sales"] + x["discounts"]) * 100, 1) if x["sales"] + x["discounts"] else 0
		for k in ("sales", "discounts", "returned", "over_short"):
			x[k] = round(x[k], 2)
		rows.append(x)
	rows.sort(key=lambda r: -r["sales"])
	return {"rows": rows, "drawer": 1 if see_drawer else 0}


# ------------------------------------------------------------------ menu


def _current_unit_costs(items: set[str]) -> tuple[dict, set]:
	"""What one unit of each material is worth now in the stores (weighted by quantity), and the
	materials whose stock is below zero (their cost can't be trusted)."""
	if not items:
		return {}, set()
	rates, negative = {}, set()
	for code, qty, value, rate, neg in frappe.db.sql(
		"""SELECT item_code, SUM(GREATEST(actual_qty, 0)), SUM(GREATEST(actual_qty, 0) * valuation_rate), MAX(valuation_rate), MIN(actual_qty)
		FROM `tabBin` WHERE item_code IN %(i)s GROUP BY item_code""",
		{"i": list(items)},
	):
		rates[code] = flt(value) / flt(qty) if flt(qty) > 0 else flt(rate)
		if flt(neg) < 0:
			negative.add(code)
	for code in items - set(rates):
		rates[code] = flt(frappe.db.get_value("Item", code, "valuation_rate"))
	return rates, negative


@frappe.whitelist()
def get_menu_engineering(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Each item: how much it sold against the others, what it earned on each one sold (at the
	prices and costs of that time), its price now, and what its recipe would cost now.

	Groups (the usual menu-engineering way): Star = sells a lot and earns a lot; Workhorse = sells
	a lot, earns little; Puzzle = earns a lot, sells little; Weak = both low."""
	_guard(False, "sales_reports")
	from xpos.api.menu_simple import price_list
	from xpos.api.reports_simple import get_items

	start, end = _dates(from_date, to_date)
	args = {"s": start, "e": end, "p": _profiles(branch)}
	base = get_items(branch, from_date, to_date)
	costs = _can_costs()
	prices = frappe.db.sql(
		"""SELECT i.item_code, MIN(i.rate), MAX(i.rate),
			SUBSTRING_INDEX(GROUP_CONCAT(i.rate ORDER BY s.posting_date DESC, s.posting_time DESC), ',', 1)
		FROM `tabSales Invoice Item` i INNER JOIN `tabSales Invoice` s ON s.name = i.parent
		WHERE s.docstatus = 1 AND s.is_return = 0 AND s.posting_date BETWEEN %(s)s AND %(e)s AND s.pos_profile IN %(p)s
		GROUP BY i.item_code""",
		args,
	)
	price_range = {c: (flt(lo), flt(hi), flt(last)) for c, lo, hi, last in prices}
	codes = [r["item"] for r in base["rows"]]
	pl = price_list()
	now_price = dict(frappe.get_all("Item Price", filters={"price_list": pl, "selling": 1, "item_code": ["in", codes or [""]]}, fields=["item_code", "price_list_rate"], as_list=True))
	bundles = {b.new_item_code: b.name for b in frappe.get_all("Product Bundle", filters={"disabled": 0, "new_item_code": ["in", codes or [""]]}, fields=["name", "new_item_code"])}
	lines = frappe.get_all("Product Bundle Item", filters={"parent": ["in", list(bundles.values()) or [""]]}, fields=["parent", "item_code", "qty"])
	recipe = {}
	for ln in lines:
		recipe.setdefault(ln.parent, []).append(ln)
	stock_items = set(frappe.get_all("Item", filters={"name": ["in", codes or [""]], "is_stock_item": 1}, pluck="name"))
	materials = {ln.item_code for ln in lines} | stock_items
	rates, negative = _current_unit_costs(materials) if costs else ({}, set())

	rows = []
	for r in base["rows"]:
		code, qty = r["item"], flt(r["qty"])
		lo, hi, last = price_range.get(code, (0, 0, 0))
		row = {
			"item": code,
			"item_name": r["item_name"],
			"group": r["group"],
			"qty": qty,
			"amount": r["amount"],
			"avg_price": round(r["amount"] / qty, 2) if qty else 0,
			"min_price": lo,
			"max_price": hi,
			"last_price": last,
			"price_now": flt(now_price.get(code)),
			"notes": [],
		}
		if row["price_now"] and last and abs(row["price_now"] - last) > 0.009:
			row["notes"].append("price_changed")
		if hi - lo > 0.009:
			row["notes"].append("price_varied")
		if costs:
			b = bundles.get(code)
			has_recipe = bool(b) or code in stock_items
			parts = recipe.get(b, []) if b else ([frappe._dict(item_code=code, qty=1)] if code in stock_items else [])
			row["cost"] = r["cost"]
			row["unit_cost"] = round(r["cost"] / qty, 2) if qty else 0
			row["unit_margin"] = round((r["amount"] - r["cost"]) / qty, 2) if qty else 0
			row["profit"] = r["profit"]
			row["margin"] = r["margin"]
			row["recipe_cost_now"] = round(sum(flt(p.qty) * flt(rates.get(p.item_code)) for p in parts), 2) if parts else 0
			if not has_recipe:
				row["notes"].append("no_recipe")
			elif r["cost"] <= 0 or any(p.item_code in negative for p in parts):
				row["notes"].append("cost_missing")
			if row["price_now"] and row["recipe_cost_now"]:
				row["margin_now"] = round((row["price_now"] - row["recipe_cost_now"]) / row["price_now"] * 100, 1)
		rows.append(row)

	n = len(rows)
	total_qty = sum(r["qty"] for r in rows) or 1
	pop_line = 0.7 / n if n else 0  # an item "sells a lot" above 70% of an equal share
	trusted = [r for r in rows if costs and "cost_missing" not in r["notes"] and "no_recipe" not in r["notes"]]
	margin_line = (sum(r["amount"] - r["cost"] for r in trusted) / (sum(r["qty"] for r in trusted) or 1)) if trusted else 0
	for r in rows:
		r["share"] = round(r["qty"] / total_qty * 100, 1)
		popular = r["qty"] / total_qty >= pop_line
		if costs and r in trusted:
			high = r["unit_margin"] >= margin_line
			r["class"] = "Star" if popular and high else "Workhorse" if popular else "Puzzle" if high else "Weak"
		else:
			r["class"] = "Popular" if popular else "Slow"
	rows.sort(key=lambda r: -r["qty"])
	counts = {}
	for r in rows:
		counts[r["class"]] = counts.get(r["class"], 0) + 1
	return {"rows": rows, "costs": 1 if costs else 0, "margin_line": round(margin_line, 2), "popularity_line": round(pop_line * 100, 1), "counts": counts}
