# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Staff meals at the till: who clocked in and what the manager set as their meal. The cashier
hands it over and the meal (or its recipe) leaves stock as a Material Issue."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, now_datetime, nowdate

MEAL_ACCOUNT = "وجبات الموظفين"


def _require_pos_user():
	if frappe.session.user in (None, "Guest"):
		frappe.throw(_("Not allowed."), frappe.PermissionError)


@frappe.whitelist()
def get_waiting(pos_profile: str | None = None) -> list[dict]:
	"""Meals waiting at this till's branch (all branches when no till is given)."""
	_require_pos_user()
	# Meals not handed over by the time the manager set are removed (Staff Settings).
	frappe.db.sql(
		"""update `tabStaff Meal` set status='Expired'
		where status='Waiting' and expires_at < %(now)s""",
		{"now": now_datetime()},
	)
	rows = frappe.get_all(
		"Staff Meal",
		filters={"status": "Waiting"},
		fields=["name", "employee", "employee_name", "item", "qty", "meal_date", "creation", "branch"],
		order_by="creation asc",
		ignore_permissions=True,
	)
	from xpos.xpos_restaurant.branches import profile_branch

	from xpos.xpos_restaurant.devices import desktop_branch

	branch = profile_branch(pos_profile) or desktop_branch()
	rows = [r for r in rows if not branch or not r.branch or r.branch == branch]
	for r in rows:
		r.item_name = frappe.db.get_value("Item", r.item, "item_name") or r.item
	return rows


def _meal_account(company: str) -> str:
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{MEAL_ACCOUNT} - {abbr}"
	if frappe.db.exists("Account", name):
		return name
	parent = frappe.db.get_value(
		"Account", {"company": company, "root_type": "Expense", "is_group": 1, "account_name": ["like", "%Indirect%"]}, "name"
	) or frappe.db.get_value("Account", {"company": company, "root_type": "Expense", "is_group": 1}, "name")
	frappe.get_doc(
		{"doctype": "Account", "account_name": MEAL_ACCOUNT, "company": company, "parent_account": parent, "is_group": 0, "root_type": "Expense"}
	).insert(ignore_permissions=True)
	return name


def _components(item: str, qty: float) -> list[tuple[str, float]]:
	"""A meal with a recipe (Product Bundle) uses its ingredients."""
	if frappe.db.exists("Product Bundle", {"new_item_code": item, "disabled": 0}):
		bundle = frappe.get_doc("Product Bundle", {"new_item_code": item})
		return [(r.item_code, flt(r.qty) * qty) for r in bundle.items]
	if frappe.db.get_value("Item", item, "is_stock_item"):
		return [(item, qty)]
	return []


@frappe.whitelist(methods=["POST"])
def give(name: str, pos_profile: str, skip: int = 0) -> dict:
	"""The cashier handed the meal over (or it was skipped)."""
	_require_pos_user()
	meal = frappe.get_doc("Staff Meal", name)
	if meal.status != "Waiting":
		return {"status": meal.status}
	if meal.expires_at and meal.expires_at < now_datetime():
		meal.db_set("status", "Expired")
		frappe.throw(_("This meal was removed (not handed over in time)."))
	if int(skip or 0):
		meal.db_set({"status": "Skipped", "given_by": frappe.session.user, "given_at": now_datetime()})
		return {"status": "Skipped"}
	profile = frappe.get_cached_doc("POS Profile", pos_profile)
	lines = _components(meal.item, flt(meal.qty) or 1)
	entry = None
	if lines:
		account = _meal_account(profile.company)
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Issue",
				"purpose": "Material Issue",
				"company": profile.company,
				"remarks": _("Staff meal: {0}").format(meal.employee_name),
				"items": [
					{
						"item_code": code,
						"qty": qty,
						"s_warehouse": profile.warehouse,
						"expense_account": account,
						"cost_center": profile.cost_center,
					}
					for code, qty in lines
				],
			}
		)
		se.flags.ignore_permissions = True
		se.insert()
		se.submit()
		entry = se.name
	meal.db_set({"status": "Given", "given_by": frappe.session.user, "given_at": now_datetime(), "stock_entry": entry})
	return {"status": "Given", "stock_entry": entry}
