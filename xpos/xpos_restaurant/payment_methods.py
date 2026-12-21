# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Egyptian payment methods for the till: Visa, InstaPay and Vodafone Cash.

Each gets its own account under Bank Accounts (so the shift close shows what came in by each
method, apart from the drawer cash) and is added to every POS profile that lacks it.
"""

import frappe

METHODS = [
	# (mode of payment, account name)
	("فيزا", "فيزا"),
	("إنستاباي", "إنستاباي"),
	("فودافون كاش", "فودافون كاش"),
]


def setup() -> None:
	for company, abbr in frappe.get_all("Company", fields=["name", "abbr"], as_list=True):
		parent = frappe.db.get_value(
			"Account", {"company": company, "account_type": "Bank", "is_group": 1}, "name"
		)
		if not parent:
			continue
		created = set()
		for mode, account_name in METHODS:
			if frappe.db.exists("Mode of Payment", mode) and not frappe.db.get_value("Mode of Payment", mode, "enabled"):
				continue  # turned off from the Settings screen: leave it off
			account = f"{account_name} - {abbr}"
			if not frappe.db.exists("Account", account):
				frappe.get_doc(
					{
						"doctype": "Account",
						"account_name": account_name,
						"company": company,
						"parent_account": parent,
						"account_type": "Bank",
						"is_group": 0,
					}
				).insert(ignore_permissions=True)
			if not frappe.db.exists("Mode of Payment", mode):
				frappe.get_doc(
					{"doctype": "Mode of Payment", "mode_of_payment": mode, "type": "Bank", "enabled": 1}
				).insert(ignore_permissions=True)
			mop = frappe.get_doc("Mode of Payment", mode)
			if not any(row.company == company for row in mop.accounts):
				mop.append("accounts", {"company": company, "default_account": account})
				mop.save(ignore_permissions=True)
				created.add(mode)
		# Added to the tills only the first time (a method removed from a till stays removed).
		if not created:
			continue
		for profile in frappe.get_all("POS Profile", filters={"company": company, "disabled": 0}, pluck="name"):
			doc = frappe.get_doc("POS Profile", profile)
			have = {row.mode_of_payment for row in doc.payments}
			missing = [m for m, _a in METHODS if m in created and m not in have]
			if missing:
				for m in missing:
					doc.append("payments", {"mode_of_payment": m, "default": 0})
				doc.flags.ignore_permissions = True
				doc.save()
