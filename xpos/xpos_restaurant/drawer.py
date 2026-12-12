# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Money taken out of the drawer during a shift (maintenance, electricity, supplies...).

The cashier records each payout, usually while closing. Every payout is a POS Cash Movement
(with its journal entry), so the expected cash at closing already has it taken off and the
shortage / overage comes out right.
"""

import frappe
from frappe.utils import cint

# Payout categories, created as expense accounts under the company's indirect expenses.
DRAWER_EXPENSE_ACCOUNTS = ("صيانة", "كهرباء ومياه", "مشتريات وخامات", "مصروفات نثرية")


def _expense_parent(company: str) -> str | None:
	abbr = frappe.get_cached_value("Company", company, "abbr")
	for name in (f"Indirect Expenses - {abbr}", f"مصروفات غير مباشرة - {abbr}"):
		if frappe.db.exists("Account", name):
			return name
	return frappe.db.get_value(
		"Account", {"company": company, "root_type": "Expense", "is_group": 1}, "name", order_by="lft desc"
	)


def _expense_account(company: str, label: str, parent: str) -> str:
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{label} - {abbr}"
	if not frappe.db.exists("Account", name):
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": label,
				"parent_account": parent,
				"company": company,
				"account_type": "Expense Account",
			}
		).insert(ignore_permissions=True)
	return name


def _enable_cashier_expense() -> None:
	if not frappe.db.exists("POS Role", "Cashier"):
		return
	role = frappe.get_doc("POS Role", "Cashier")
	changed = False
	for row in role.permissions:
		if row.permission == "expense" and not cint(row.enabled):
			row.enabled = 1
			changed = True
	if changed:
		role.save(ignore_permissions=True)


def configure_profile(pos_profile: str) -> dict:
	"""Turn on drawer payouts for a POS Profile with the standard categories."""
	doc = frappe.get_doc("POS Profile", pos_profile)
	parent = _expense_parent(doc.company)
	if not parent:
		return {"profile": pos_profile, "configured": False}
	accounts = [_expense_account(doc.company, label, parent) for label in DRAWER_EXPENSE_ACCOUNTS]
	if doc.meta.has_field("enable_cash_movement"):
		doc.enable_cash_movement = 1
	if doc.meta.has_field("allow_pos_expense"):
		doc.allow_pos_expense = 1
	if doc.meta.has_field("allowed_expense_accounts"):
		have = {row.account for row in doc.get("allowed_expense_accounts") or []}
		for account in accounts:
			if account not in have:
				doc.append("allowed_expense_accounts", {"account": account})
	doc.save(ignore_permissions=True)
	_enable_cashier_expense()
	return {"profile": pos_profile, "configured": True, "accounts": accounts}


@frappe.whitelist()
def setup_drawer_expenses(pos_profile: str | None = None) -> list[dict]:
	"""System Manager: enable drawer payouts on one or every enabled POS Profile."""
	frappe.only_for("System Manager")
	names = [pos_profile] if pos_profile else frappe.get_all("POS Profile", {"disabled": 0}, pluck="name")
	result = [configure_profile(name) for name in names]
	frappe.db.commit()
	return result
