"""Turn a freshly created site into a ready restaurant: company, cashier screen, tables, users, menu.
Used by scripts/install-server.sh; safe to run again.

    bench --site SITE execute xpos.xpos_restaurant.bootstrap.run --kwargs "{...}"
"""

import frappe
from frappe.utils import getdate, nowdate

CUSTOMER = "عميل نقدي"
PROFILE = "الكاشير الرئيسي"


def _complete_setup(company: str, abbr: str, country: str, currency: str, timezone: str, language: str):
	if frappe.is_setup_complete():
		return
	from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

	year = getdate(nowdate()).year
	setup_complete(
		{
			"language": language,
			"country": country,
			"timezone": timezone,
			"currency": currency,
			"company_name": company,
			"company_abbr": abbr,
			"chart_of_accounts": "Standard",
			"fy_start_date": f"{year}-01-01",
			"fy_end_date": f"{year}-12-31",
			"setup_demo": 0,
		}
	)
	frappe.db.commit()
	if not frappe.is_setup_complete():
		raise Exception("ERPNext setup wizard did not complete; see the Error Log")


def _currency(currency: str, symbol: str | None):
	if symbol:
		frappe.db.set_value("Currency", currency, {"symbol": symbol, "symbol_on_right": 1, "enabled": 1})


def _customer(company: str) -> str:
	if not frappe.db.exists("Customer", CUSTOMER):
		group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
		territory = frappe.db.get_value("Territory", {"is_group": 0}, "name")
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": CUSTOMER,
				"customer_type": "Individual",
				"customer_group": group,
				"territory": territory,
			}
		).insert(ignore_permissions=True)
	return CUSTOMER


def _pos_profile(company: str, users: list[tuple[str, str]]) -> str:
	co = frappe.get_cached_doc("Company", company)
	warehouse = frappe.db.get_value("Warehouse", {"company": company, "is_group": 0, "warehouse_name": "Stores"}) or frappe.db.get_value(
		"Warehouse", {"company": company, "is_group": 0}
	)
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
	write_off = co.write_off_account or frappe.db.get_value(
		"Account", {"company": company, "account_type": "Round Off", "is_group": 0}
	)
	cost_center = co.cost_center or frappe.db.get_value("Cost Center", {"company": company, "is_group": 0})

	if frappe.db.exists("POS Profile", PROFILE):
		doc = frappe.get_doc("POS Profile", PROFILE)
	else:
		doc = frappe.new_doc("POS Profile")
		doc.append("payments", {"mode_of_payment": "Cash", "default": 1})
	doc.update(
		{
			"company": company,
			"currency": co.default_currency,
			"warehouse": warehouse,
			"customer": _customer(company),
			"selling_price_list": price_list,
			"write_off_account": write_off,
			"write_off_cost_center": cost_center,
			"cost_center": cost_center,
			"update_stock": 1,
			"hide_expected_amount": 1,
			"xpos_show_close_result": 1,
			"xpos_require_approved_device": 1,
		}
	)
	have = {r.user for r in doc.applicable_for_users}
	for user, pos_role in users:
		if user not in have:
			doc.append("applicable_for_users", {"user": user, "pos_role": pos_role, "default": 1})
	if doc.is_new():
		doc.insert(ignore_permissions=True, set_name=PROFILE)
	else:
		doc.save(ignore_permissions=True)
	return doc.name


def _user(email: str, first_name: str, password: str, roles: list[str], role_profile: str | None = None):
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
	else:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": first_name,
				"send_welcome_email": 0,
				"user_type": "System User",
				"language": "ar",
			}
		)
		user.flags.no_welcome_mail = True
		user.insert(ignore_permissions=True)
		from frappe.utils.password import update_password

		update_password(email, password)
	if role_profile and frappe.db.exists("Role Profile", role_profile):
		user.role_profile_name = role_profile
		user.save(ignore_permissions=True)
	user.add_roles(*[r for r in roles if frappe.db.exists("Role", r)])
	return email


def _cashier_permissions(perms=("close_shift", "shift_report", "allow_reprint_invoice")):
	if not frappe.db.exists("POS Role", "Cashier"):
		return
	role = frappe.get_doc("POS Role", "Cashier")
	for row in role.permissions:
		if row.permission in perms:
			row.enabled = 1
	role.save(ignore_permissions=True)


def _tables(company: str, count: int):
	for i in range(1, count + 1):
		name = f"ترابيزة {i}"
		if not frappe.db.exists("Restaurant Table", name):
			frappe.get_doc(
				{"doctype": "Restaurant Table", "table_name": name, "seats": 4, "company": company, "sort_order": i}
			).insert(ignore_permissions=True)


def run(
	company: str = "KAK",
	abbr: str = "KAK",
	country: str = "Egypt",
	currency: str = "EGP",
	currency_symbol: str = "ج.م",
	timezone: str = "Africa/Cairo",
	language: str = "ar",
	menu: str | None = "kak",
	tables: int = 6,
	user_domain: str = "kak.local",
	user_password: str | None = None,
	config_file: str | None = None,
) -> dict:
	from xpos.xpos_restaurant.setup import setup_restaurant

	if config_file:
		import json

		with open(config_file, encoding="utf-8") as f:
			kwargs = json.load(f)
		return run(**kwargs)

	frappe.set_user("Administrator")
	_complete_setup(company, abbr, country, currency, timezone, language)
	setup_restaurant()
	_currency(currency, currency_symbol)
	frappe.db.set_single_value("System Settings", "language", language)

	users = []
	if user_password:
		users = [
			(_user(f"cashier1@{user_domain}", "كاشير", user_password, ["Sales User", "Accounts User"]), "Cashier"),
			(_user(f"manager@{user_domain}", "المدير", user_password, ["Restaurant Manager"], "Restaurant Manager"), "Manager"),
		]
		_user(f"kitchen@{user_domain}", "المطبخ", user_password, ["Kitchen User"])
		frappe.db.set_value("User", f"cashier1@{user_domain}", "simultaneous_sessions", 1)

	_cashier_permissions()
	profile = _pos_profile(company, users)
	_tables(company, tables)
	result = {"pos_profile": profile}
	from xpos.xpos_restaurant.drawer import configure_profile

	result["drawer"] = configure_profile(profile)
	if menu:
		from xpos.xpos_restaurant.menu import load_menu

		result["menu"] = load_menu(menu, company=company)
	frappe.db.commit()
	return result
