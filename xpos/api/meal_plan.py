# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""The branch's staff meal plan: a meal for each weekday and for special dates. Each employee who
clocks in gets the day's meal, or their own fixed meal (e.g. does not eat chicken); with no meal set
for the day, the employee's own meal. A meal is a menu item, a meal made here from its own recipe
(not sold), or a meal bought from outside (kept in stock, bought from Purchases)."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from xpos.api.staff_setup import _guard
from xpos.xpos_restaurant.branches import check_branch, visible_branches

MEAL_GROUP = "Staff Meals"
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _plan(branch: str | None) -> dict:
	raw = frappe.db.get_value("Branch", branch, "xpos_meal_plan") if branch and frappe.get_meta("Branch").has_field("xpos_meal_plan") else None
	try:
		plan = json.loads(raw) if raw else {}
	except ValueError:
		plan = {}
	return {"week": dict(plan.get("week") or {}), "days": dict(plan.get("days") or {})}


def meal_for(employee: str, day, branch: str | None = None) -> tuple[str | None, float]:
	"""(item, qty) of an employee's meal on a day."""
	fields = ["xpos_meal_item", "xpos_meal_qty", "branch"]
	if frappe.get_meta("Employee").has_field("xpos_meal_fixed"):
		fields.append("xpos_meal_fixed")
	row = frappe.db.get_value("Employee", employee, fields, as_dict=True) or frappe._dict()
	own, qty = row.get("xpos_meal_item"), flt(row.get("xpos_meal_qty")) or 1
	if own and cint(row.get("xpos_meal_fixed")):
		return own, qty
	plan = _plan(branch or row.get("branch"))
	day = getdate(day)
	planned = plan["days"].get(str(day)) or plan["week"].get(str(day.weekday()))
	if planned and frappe.db.exists("Item", {"name": planned, "disabled": 0}):
		return planned, 1
	return own, qty


def _items() -> list[dict]:
	"""What can be a meal: menu items and the staff-only meals (made here or bought outside)."""
	meta = frappe.get_meta("Item")
	fields = ["name", "item_name", "is_stock_item", "valuation_rate", "is_sales_item"]
	if meta.has_field("xpos_staff_meal"):
		fields.append("xpos_staff_meal")
	rows = frappe.get_all("Item", filters={"disabled": 0, "has_variants": 0}, or_filters={"is_sales_item": 1, **({"xpos_staff_meal": ["in", ["Inside", "Outside"]]} if meta.has_field("xpos_staff_meal") else {})}, fields=fields, order_by="item_name asc", limit_page_length=3000)
	bundles = {b.new_item_code: b.name for b in frappe.get_all("Product Bundle", filters={"disabled": 0}, fields=["name", "new_item_code"])}
	out = []
	for r in rows:
		kind = r.get("xpos_staff_meal") or ""
		if not kind and not cint(r.is_sales_item):
			continue
		out.append({"item": r.name, "item_name": r.item_name, "kind": kind or "Menu", "has_recipe": r.name in bundles, "rate": flt(r.valuation_rate)})
	return out


@frappe.whitelist()
def get_plan(branch: str | None = None) -> dict:
	_guard(False, "shifts")
	branches = visible_branches()
	branch = branch or (branches[0] if branches else None)
	if branch:
		check_branch(branch)
	plan = _plan(branch)
	today = getdate(nowdate())
	return {
		"branch": branch,
		"branches": branches,
		"week": plan["week"],
		"days": [{"date": d, "item": i} for d, i in sorted(plan["days"].items()) if getdate(d) >= add_days(today, -7)],
		"items": _items(),
		"materials": [
			{"item": m.name, "item_name": m.item_name, "uom": m.stock_uom}
			for m in frappe.get_all("Item", filters={"is_stock_item": 1, "disabled": 0, "has_variants": 0}, fields=["name", "item_name", "stock_uom"], order_by="item_name asc", limit_page_length=5000)
		],
	}


@frappe.whitelist(methods=["POST"])
def save_plan(branch: str, week=None, days=None) -> dict:
	"""The meal of each weekday (0 = Monday) and of special dates of a branch."""
	_guard(True, "shifts")
	check_branch(branch)
	week = frappe.parse_json(week) if isinstance(week, str) else (week or {})
	days = frappe.parse_json(days) if isinstance(days, str) else (days or [])
	clean_week = {str(k): v for k, v in week.items() if v and str(k) in [str(i) for i in range(7)] and frappe.db.exists("Item", v)}
	clean_days = {}
	for d in days:
		if d.get("date") and d.get("item") and frappe.db.exists("Item", d["item"]):
			clean_days[str(getdate(d["date"]))] = d["item"]
	frappe.db.set_value("Branch", branch, "xpos_meal_plan", json.dumps({"week": clean_week, "days": clean_days}, ensure_ascii=False))
	return get_plan(branch)


def _meal_group() -> str:
	if not frappe.db.exists("Item Group", MEAL_GROUP):
		parent = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name") or "All Item Groups"
		frappe.get_doc({"doctype": "Item Group", "item_group_name": MEAL_GROUP, "parent_item_group": parent, "is_group": 0}).insert(ignore_permissions=True)
	return MEAL_GROUP


@frappe.whitelist(methods=["POST"])
def save_meal_item(data) -> dict:
	"""A staff meal that is not sold. Inside: made here from its recipe (materials leave stock when it
	is handed over). Outside: bought from outside, kept in stock (bought from Purchases, one leaves
	stock with each meal)."""
	_guard(True, "shifts")
	from xpos.api.menu_simple import _set_recipe

	data = frappe._dict(frappe.parse_json(data) if isinstance(data, str) else data)
	name = (data.get("item_name") or "").strip()
	kind = data.get("kind") if data.get("kind") in ("Inside", "Outside") else "Inside"
	if not name:
		frappe.throw(_("Write the meal's name."))
	if data.get("item"):
		doc = frappe.get_doc("Item", data.item)
		if (doc.get("xpos_staff_meal") or "") not in ("Inside", "Outside"):
			frappe.throw(_("Only staff meals are changed here (menu items from the Menu)."))
		doc.item_name = name
	else:
		n = frappe.db.count("Item", {"name": ["like", "MEAL-%"]}) + 1
		while frappe.db.exists("Item", f"MEAL-{n:04d}"):
			n += 1
		doc = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"MEAL-{n:04d}",
				"item_name": name,
				"item_group": _meal_group(),
				"stock_uom": "Nos",
				"is_stock_item": 1 if kind == "Outside" else 0,
				"is_sales_item": 0,
				"is_purchase_item": 1 if kind == "Outside" else 0,
				"include_item_in_manufacturing": 0,
				"xpos_staff_meal": kind,
				"xpos_hide_in_pos": 1,
			}
		)
	doc.flags.ignore_permissions = True
	doc.save()
	if doc.get("xpos_staff_meal") == "Inside" and data.get("recipe") is not None:
		_set_recipe(doc, data.get("recipe") or [])
	return {"item": doc.name, "items": _items()}


@frappe.whitelist()
def get_meal_item(item: str) -> dict:
	_guard(False, "shifts")
	doc = frappe.get_doc("Item", item)
	bundle = frappe.db.get_value("Product Bundle", {"new_item_code": item}, "name")
	recipe = frappe.get_all("Product Bundle Item", filters={"parent": bundle}, fields=["item_code as item", "qty"], order_by="idx") if bundle else []
	return {"item": doc.name, "item_name": doc.item_name, "kind": doc.get("xpos_staff_meal") or "Menu", "recipe": recipe}


@frappe.whitelist()
def report_grid(start: str | None = None, days: int = 7, branch: str | None = None) -> dict:
	"""Staff meals of a week (or a month): every employee by day, the meal, where it came from and
	what it cost; totals per employee and per day."""
	from xpos.api.staff import _scope

	_guard(False, "staff_reports")
	days = max(1, min(cint(days) or 7, 31))
	first = getdate(start or nowdate())
	last = add_days(first, days - 1)
	scope = _scope(branch)
	filters = {"meal_date": ["between", [first, last]], "status": ["in", ["Given", "Sent", "Waiting"]], **({"branch": scope} if scope else {})}
	fields = ["employee", "employee_name", "meal_date", "item", "qty", "status", "stock_entry"]
	meta = frappe.get_meta("Staff Meal")
	for f in ("source", "cost", "stock_missing"):
		if meta.has_field(f):
			fields.append(f)
	meals = frappe.get_all("Staff Meal", filters=filters, fields=fields, order_by="employee_name asc")
	names = dict(frappe.get_all("Item", filters={"name": ["in", list({m.item for m in meals}) or [""]]}, fields=["name", "item_name"], as_list=True))
	rows: dict[str, dict] = {}
	for m in meals:
		r = rows.setdefault(m.employee, {"employee": m.employee, "employee_name": m.employee_name, "days": {}, "total": 0.0})
		cost = flt(m.get("cost"))
		if not cost and m.status == "Given" and m.stock_entry:
			cost = flt(frappe.db.get_value("Stock Entry", m.stock_entry, "total_outgoing_value"))
		r["days"][str(m.meal_date)] = {
			"item": names.get(m.item, m.item),
			"source": m.get("source") or "",
			"status": m.status,
			"cost": round(cost, 2),
			"missing": cint(m.get("stock_missing")),
		}
		r["total"] = round(r["total"] + cost, 2)
	dates = [str(add_days(first, i)) for i in range(days)]
	per_day = {d: round(sum(r["days"].get(d, {}).get("cost", 0) for r in rows.values()), 2) for d in dates}
	return {"dates": dates, "rows": sorted(rows.values(), key=lambda r: r["employee_name"] or ""), "per_day": per_day, "total": round(sum(per_day.values()), 2)}
