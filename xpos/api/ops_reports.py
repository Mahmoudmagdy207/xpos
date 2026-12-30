"""Operations reports on the Sales & profit screen: what the materials were used for (recipes
against counts), customers, delivery, waste, and what we paid for each material over time.

Quantities come from the stock ledger of each branch's store, values at the cost of that time.
Values are shown only to a job that may see costs."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_datetime, time_diff_in_seconds

from xpos.api.reports_simple import _branches, _dates, _profiles
from xpos.xpos_restaurant.access import can_see, require


def _guard(parts):
	from xpos.api.reports_simple import ROLES

	def legacy():
		if not ROLES & set(frappe.get_roles()):
			frappe.throw(_("Only a manager can see the reports."), frappe.PermissionError)
		return True

	require(parts, False, legacy)


def _stores(branch: str | None) -> list[str]:
	from xpos.api.stock_simple import branch_store

	return [s for s in {branch_store(b) for b in _branches(branch)} if s] or [""]


# ------------------------------------------------------------------ materials


SOLD = ("Sales Invoice", "POS Invoice", "Delivery Note")
RECEIVED = ("Purchase Invoice", "Purchase Receipt")


@frappe.whitelist()
def get_consumption(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Each material in the period: at the start, received, transferred, used by the recipes of
	what was sold, wasted, the count difference (what went missing or was found), at the end.

	The count difference is the gap between the recipes and reality: a minus means more was used
	than the recipes say (waste not written, recipes too small, or loss)."""
	_guard(["stock_balance", "stock"])
	start, end = _dates(from_date, to_date)
	stores = _stores(branch)
	costs = can_see("costs")
	rows = frappe.db.sql(
		"""SELECT sle.item_code, sle.voucher_type, se.purpose, SIGN(sle.actual_qty) sgn,
			SUM(sle.actual_qty) qty, SUM(sle.stock_value_difference) value
		FROM `tabStock Ledger Entry` sle
		LEFT JOIN `tabStock Entry` se ON se.name = sle.voucher_no AND sle.voucher_type = 'Stock Entry'
		WHERE sle.is_cancelled = 0 AND sle.warehouse IN %(w)s AND sle.posting_date BETWEEN %(s)s AND %(e)s
		GROUP BY sle.item_code, sle.voucher_type, se.purpose, SIGN(sle.actual_qty)""",
		{"w": stores, "s": start, "e": end},
		as_dict=True,
	)
	def balance(cond: str, day) -> dict:
		"""The quantity in the stores at a moment (the last ledger line of each store)."""
		return {
			code: flt(q)
			for code, q in frappe.db.sql(
				f"""SELECT item_code, SUM(qty_after_transaction) FROM (
					SELECT item_code, qty_after_transaction, ROW_NUMBER() OVER (PARTITION BY item_code, warehouse ORDER BY posting_date DESC, posting_time DESC, creation DESC) rn
					FROM `tabStock Ledger Entry` WHERE is_cancelled = 0 AND warehouse IN %(w)s AND posting_date {cond} %(d)s) t
				WHERE rn = 1 GROUP BY item_code""",
				{"w": stores, "d": day},
			)
		}

	opening = {k: (v, 0) for k, v in balance("<", start).items()}
	closing_qty = balance("<=", end)
	# A count's ledger line carries no quantity moved: the difference is from the count itself.
	counted = {
		code: flt(q)
		for code, q in frappe.db.sql(
			"""SELECT i.item_code, SUM(i.qty - i.current_qty) FROM `tabStock Reconciliation` r
			INNER JOIN `tabStock Reconciliation Item` i ON i.parent = r.name
			WHERE r.docstatus = 1 AND i.warehouse IN %(w)s AND r.posting_date BETWEEN %(s)s AND %(e)s GROUP BY i.item_code""",
			{"w": stores, "s": start, "e": end},
		)
	}
	items = {}

	def it(code):
		return items.setdefault(code, {k: 0.0 for k in ("received", "transfer_in", "transfer_out", "sold", "waste", "count", "other", "sold_value", "waste_value", "count_value")})

	for r in rows:
		x = it(r.item_code)
		q, v = flt(r.qty), flt(r.value)
		if r.voucher_type in SOLD:
			x["sold"] += -q
			x["sold_value"] += -v
		elif r.voucher_type in RECEIVED or r.purpose == "Material Receipt":
			x["received"] += q
		elif r.purpose == "Material Transfer":
			x["transfer_in" if q > 0 else "transfer_out"] += abs(q)
		elif r.purpose == "Material Issue":
			x["waste"] += -q
			x["waste_value"] += -v
		elif r.voucher_type == "Stock Reconciliation":
			x["count_value"] += v
		else:
			x["other"] += q
	for code, q in counted.items():
		it(code)["count"] = q
	for code in opening:
		if opening[code][0]:
			it(code)
	info = {
		i.name: i
		for i in frappe.get_all("Item", filters={"name": ["in", list(items) or [""]]}, fields=["name", "item_name", "stock_uom", "item_group", "is_stock_item"])
	}
	negative = set(
		frappe.get_all("Bin", filters={"item_code": ["in", list(items) or [""]], "warehouse": ["in", stores], "actual_qty": ["<", 0]}, pluck="item_code")
	)
	out = []
	for code, x in items.items():
		i = info.get(code)
		if not i or not i.is_stock_item:
			continue
		op = opening.get(code, (0, 0))[0]
		closing = closing_qty.get(code, op + x["received"] + x["transfer_in"] - x["transfer_out"] - x["sold"] - x["waste"] + x["count"] + x["other"])
		used = x["sold"] + x["waste"] - x["count"]  # what really left: sold + waste + what went missing
		row = {
			"item": code,
			"item_name": i.item_name,
			"uom": i.stock_uom,
			"group": i.item_group,
			"opening": round(op, 3),
			"received": round(x["received"], 3),
			"transfer_in": round(x["transfer_in"], 3),
			"transfer_out": round(x["transfer_out"], 3),
			"sold": round(x["sold"], 3),
			"waste": round(x["waste"], 3),
			"count": round(x["count"], 3),
			"closing": round(closing, 3),
			"used": round(used, 3),
			"gap_pct": round(-x["count"] / x["sold"] * 100, 1) if x["sold"] > 0 and x["count"] else 0,
			"negative": code in negative or closing < -0.0005,
		}
		if costs:
			row.update(sold_value=round(x["sold_value"], 2), waste_value=round(x["waste_value"], 2), count_value=round(x["count_value"], 2))
		out.append(row)
	out.sort(key=lambda r: (r["count"], -r["sold"]))  # the most missing first
	total = {}
	if costs:
		total = {k: round(sum(r[k] for r in out), 2) for k in ("sold_value", "waste_value", "count_value")}
	return {"rows": out, "costs": 1 if costs else 0, "total": total, "negative": sum(1 for r in out if r["negative"])}


# ------------------------------------------------------------------ waste


@frappe.whitelist()
def get_waste(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Waste in the period: by reason (what was written when it was recorded) and by material."""
	_guard(["stock_waste", "stock_balance", "stock"])
	start, end = _dates(from_date, to_date)
	costs = can_see("costs")
	lines = frappe.db.sql(
		"""SELECT se.name, se.posting_date, se.remarks, se.owner, d.item_code, d.item_name, d.qty, d.uom, d.amount
		FROM `tabStock Entry` se INNER JOIN `tabStock Entry Detail` d ON d.parent = se.name
		WHERE se.docstatus = 1 AND se.purpose = 'Material Issue' AND d.s_warehouse IN %(w)s AND se.posting_date BETWEEN %(s)s AND %(e)s
		ORDER BY se.posting_date DESC""",
		{"w": _stores(branch), "s": start, "e": end},
		as_dict=True,
	)
	reasons, materials, docs = {}, {}, {}
	for ln in lines:
		reason = (ln.remarks or "").strip() or _("No reason")
		r = reasons.setdefault(reason, {"reason": reason, "times": set(), "value": 0.0})
		r["times"].add(ln.name)
		r["value"] += flt(ln.amount)
		m = materials.setdefault(ln.item_code, {"item": ln.item_code, "item_name": ln.item_name, "uom": ln.uom, "qty": 0.0, "value": 0.0, "times": set()})
		m["qty"] += flt(ln.qty)
		m["value"] += flt(ln.amount)
		m["times"].add(ln.name)
		d = docs.setdefault(ln.name, {"name": ln.name, "date": str(ln.posting_date), "reason": reason, "by": frappe.utils.get_fullname(ln.owner), "lines": 0, "value": 0.0})
		d["lines"] += 1
		d["value"] += flt(ln.amount)

	def clean(rows, key):
		out = []
		for r in rows:
			if "times" in r:
				r["times"] = len(r["times"])
			r["value"] = round(r["value"], 2) if costs else 0
			out.append(r)
		out.sort(key=lambda r: -(r["value"] if costs else r.get(key, 0)))
		return out

	return {
		"reasons": clean(list(reasons.values()), "times"),
		"materials": clean(list(materials.values()), "qty"),
		"docs": clean(list(docs.values()), "lines")[:100],
		"total": round(sum(flt(ln.amount) for ln in lines), 2) if costs else 0,
		"costs": 1 if costs else 0,
	}


# ------------------------------------------------------------------ purchase prices


@frappe.whitelist()
def get_purchase_prices(branch: str | None = None, from_date: str | None = None, to_date: str | None = None, item: str | None = None) -> dict:
	"""What we paid for each material: every supplier invoice line in the period, and for each
	material its first and last price, the lowest and highest, and the change."""
	_guard(["purchase_invoices", "supplier_statement", "costs"])
	start, end = _dates(from_date, to_date)
	args = {"w": _stores(branch), "s": start, "e": end}
	cond = ""
	if item:
		cond = " AND i.item_code = %(i)s"
		args["i"] = item
	lines = frappe.db.sql(
		f"""SELECT p.name, p.posting_date, p.supplier_name, i.item_code, i.item_name, i.qty, i.uom, i.rate, i.conversion_factor
		FROM `tabPurchase Invoice` p INNER JOIN `tabPurchase Invoice Item` i ON i.parent = p.name
		WHERE p.docstatus = 1 AND p.is_return = 0 AND i.warehouse IN %(w)s AND p.posting_date BETWEEN %(s)s AND %(e)s{cond}
		ORDER BY p.posting_date ASC, p.creation ASC""",
		args,
		as_dict=True,
	)
	# The price before the period, to see the change.
	before = {}
	for code, rate in frappe.db.sql(
		"""SELECT i.item_code, SUBSTRING_INDEX(GROUP_CONCAT(i.rate / IFNULL(NULLIF(i.conversion_factor, 0), 1) ORDER BY p.posting_date DESC, p.creation DESC), ',', 1)
		FROM `tabPurchase Invoice` p INNER JOIN `tabPurchase Invoice Item` i ON i.parent = p.name
		WHERE p.docstatus = 1 AND p.is_return = 0 AND i.warehouse IN %(w)s AND p.posting_date < %(s)s
		GROUP BY i.item_code""",
		args,
	):
		before[code] = flt(rate)
	uoms = dict(frappe.get_all("Item", filters={"name": ["in", list({ln.item_code for ln in lines}) or [""]]}, fields=["name", "stock_uom"], as_list=True))
	mats = {}
	out_lines = []
	for ln in lines:
		unit = flt(ln.rate) / (flt(ln.conversion_factor) or 1)  # per stock unit, so purchases in boxes compare
		m = mats.setdefault(ln.item_code, {"item": ln.item_code, "item_name": ln.item_name, "uom": uoms.get(ln.item_code, ln.uom), "rates": [], "qty": 0.0, "suppliers": set()})
		m["rates"].append(unit)
		m["qty"] += flt(ln.qty) * (flt(ln.conversion_factor) or 1)
		m["suppliers"].add(ln.supplier_name)
		out_lines.append({"date": str(ln.posting_date), "invoice": ln.name, "supplier": ln.supplier_name, "item": ln.item_code, "item_name": ln.item_name, "qty": flt(ln.qty), "uom": ln.uom, "rate": flt(ln.rate), "unit_rate": round(unit, 2)})
	rows = []
	for code, m in mats.items():
		first = before.get(code) or m["rates"][0]
		last = m["rates"][-1]
		rows.append(
			{
				"item": code,
				"item_name": m["item_name"],
				"uom": m["uom"],
				"times": len(m["rates"]),
				"qty": round(m["qty"], 3),
				"before": round(before[code], 2) if code in before else None,
				"first": round(m["rates"][0], 2),
				"last": round(last, 2),
				"low": round(min(m["rates"]), 2),
				"high": round(max(m["rates"]), 2),
				"change_pct": round((last - first) / first * 100, 1) if first else 0,
				"suppliers": sorted(m["suppliers"]),
			}
		)
	rows.sort(key=lambda r: -abs(r["change_pct"]))
	out_lines.reverse()
	return {"rows": rows, "lines": out_lines[:300]}


# ------------------------------------------------------------------ customers


def _walk_in() -> set:
	return {c for c in frappe.get_all("POS Profile", pluck="customer") if c}


@frappe.whitelist()
def get_customers(branch: str | None = None, from_date: str | None = None, to_date: str | None = None, lapsed_days: int = 30) -> dict:
	"""Customers who ordered in the period (the walk-in customer left out): the best ones, new
	against returning, and good customers who stopped ordering."""
	_guard(["sales_reports"])
	start, end = _dates(from_date, to_date)
	profiles = _profiles(branch)
	walk_in = list(_walk_in()) or [""]
	period = frappe.db.sql(
		"""SELECT s.customer, s.customer_name, COUNT(*) n, SUM(s.grand_total) amount, MAX(s.posting_date) last
		FROM `tabSales Invoice` s
		WHERE s.docstatus = 1 AND s.is_return = 0 AND s.posting_date BETWEEN %(s)s AND %(e)s AND s.pos_profile IN %(p)s AND s.customer NOT IN %(w)s
		GROUP BY s.customer, s.customer_name""",
		{"s": start, "e": end, "p": profiles, "w": walk_in},
		as_dict=True,
	)
	ever = {
		c: (first, int(n), flt(amount), last)
		for c, first, n, amount, last in frappe.db.sql(
			"""SELECT s.customer, MIN(s.posting_date), COUNT(*), SUM(s.grand_total), MAX(s.posting_date) FROM `tabSales Invoice` s
			WHERE s.docstatus = 1 AND s.is_return = 0 AND s.pos_profile IN %(p)s AND s.customer NOT IN %(w)s GROUP BY s.customer""",
			{"p": profiles, "w": walk_in},
		)
	}
	phones = dict(frappe.get_all("Customer", filters={"name": ["in", list(ever) or [""]]}, fields=["name", "mobile_no"], as_list=True))
	new = [r for r in period if ever.get(r.customer, (start,))[0] >= start]
	top = sorted(period, key=lambda r: -flt(r.amount))[:50]
	lapse_from = add_days(end, -int(lapsed_days or 30))
	lapsed = [
		{"customer": c, "name": frappe.db.get_value("Customer", c, "customer_name"), "phone": phones.get(c) or "", "orders": n, "amount": round(a, 2), "last": str(last)}
		for c, (first, n, a, last) in ever.items()
		if n >= 2 and last < lapse_from and last >= add_days(end, -180)
	]
	lapsed.sort(key=lambda r: -r["amount"])
	orders = sum(int(r.n) for r in period)
	return {
		"summary": {
			"customers": len(period),
			"new": len(new),
			"returning": len(period) - len(new),
			"orders": orders,
			"per_customer": round(orders / len(period), 2) if period else 0,
			"amount": round(sum(flt(r.amount) for r in period), 2),
		},
		"top": [
			{
				"customer": r.customer,
				"name": r.customer_name,
				"phone": phones.get(r.customer) or "",
				"orders": int(r.n),
				"amount": round(flt(r.amount), 2),
				"avg": round(flt(r.amount) / int(r.n), 2),
				"last": str(r.last),
				"new": ever.get(r.customer, (start,))[0] >= start,
				"all_orders": ever.get(r.customer, (0, 0))[1],
			}
			for r in top
		],
		"lapsed": lapsed[:50],
		"lapsed_days": int(lapsed_days or 30),
	}


# ------------------------------------------------------------------ delivery


@frappe.whitelist()
def get_delivery(branch: str | None = None, from_date: str | None = None, to_date: str | None = None) -> dict:
	"""Delivery orders by zone and by driver: how many, how much, how long until it went out
	(from the order), how long the driver was out (until he settled), and the ones brought back."""
	_guard(["sales_reports", "delivery"])
	start, end = _dates(from_date, to_date)
	meta = frappe.get_meta("Sales Invoice")
	want = ["pos_delivery_charges", "xpos_driver", "xpos_dispatched_at", "xpos_settled_at", "xpos_delivery_status", "xpos_driver_fee", "xpos_source"]
	have = [f for f in want if meta.has_field(f)]
	rows = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "is_return": 0, "posting_date": ["between", [start, end]], "pos_profile": ["in", _profiles(branch)], "xpos_order_type": "Delivery"},
		fields=["name", "creation", "grand_total"] + have,
		limit_page_length=20000,
	)
	labels = dict(frappe.get_all("Delivery Charges", fields=["name", "label"], as_list=True))
	drivers = {}
	if "xpos_driver" in have:
		ids = list({r.xpos_driver for r in rows if r.get("xpos_driver")})
		for d in ids:
			drivers[d] = frappe.db.get_value("Delivery Driver", d, "driver_name") or d
	zones, people = {}, {}

	def add(bucket, key, label, r):
		x = bucket.setdefault(key, {"key": key, "label": label, "orders": 0, "amount": 0.0, "out_min": [], "trip_min": [], "returned": 0, "fees": 0.0})
		x["orders"] += 1
		x["amount"] += flt(r.grand_total)
		x["fees"] += flt(r.get("xpos_driver_fee"))
		if r.get("xpos_delivery_status") == "Returned":
			x["returned"] += 1
		if r.get("xpos_dispatched_at"):
			m = time_diff_in_seconds(get_datetime(r.xpos_dispatched_at), get_datetime(r.creation)) / 60
			if 0 <= m < 600:
				x["out_min"].append(m)
			if r.get("xpos_settled_at"):
				t = time_diff_in_seconds(get_datetime(r.xpos_settled_at), get_datetime(r.xpos_dispatched_at)) / 60
				if 0 <= t < 600:
					x["trip_min"].append(t)

	for r in rows:
		z = r.get("pos_delivery_charges") or ""
		add(zones, z, labels.get(z) or z or _("No zone"), r)
		d = r.get("xpos_driver") or ""
		add(people, d, drivers.get(d) or d or _("No driver"), r)

	def done(bucket):
		out = []
		for x in bucket.values():
			om, tm = x.pop("out_min"), x.pop("trip_min")
			x["avg_out"] = round(sum(om) / len(om)) if om else None
			x["avg_trip"] = round(sum(tm) / len(tm)) if tm else None
			x["amount"] = round(x["amount"], 2)
			x["fees"] = round(x["fees"], 2)
			x["avg"] = round(x["amount"] / x["orders"], 2) if x["orders"] else 0
			out.append(x)
		out.sort(key=lambda r: -r["orders"])
		return out

	return {"zones": done(zones), "drivers": done(people), "orders": len(rows), "amount": round(sum(flt(r.grand_total) for r in rows), 2)}
