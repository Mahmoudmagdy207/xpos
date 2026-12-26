# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Where each kind of user lands: the owner keeps the desk as it is, a restaurant manager opens the
Restaurant workspace, the kitchen opens the kitchen screen and a cashier opens the POS."""

import frappe

MANAGER_ROLE = "Restaurant Manager"
KITCHEN_ROLE = "Kitchen User"


def is_pos_user(user: str) -> bool:
	return bool(
		frappe.get_all(
			"POS Profile User", filters={"user": user, "parenttype": "POS Profile"}, limit=1, ignore_permissions=True
		)
	)


def home_for(user: str | None = None) -> str | None:
	"""A route (`desk` route without the prefix, or an absolute `/path`), or None to keep Frappe's."""
	user = user or frappe.session.user
	if not user or user in ("Guest", "Administrator"):
		return None
	roles = set(frappe.get_roles(user))
	if "System Manager" in roles:
		return None
	if MANAGER_ROLE in roles:
		return "restaurant"
	from xpos.xpos_restaurant.access import job_of

	job = job_of(user)
	if job:
		desk = [a for a, lvl in job["areas"].items() if lvl != "none" and a not in ("pos", "kitchen", "packing")]
		if desk:
			return "restaurant"
		if job["areas"].get("pos") == "edit":
			return "/xpos/pos"
		if job["areas"].get("kitchen") == "view":
			return "/xpos/kitchen"
		if job["areas"].get("packing") == "view":
			return "/xpos/packing"
		return "restaurant"
	if KITCHEN_ROLE in roles:
		from xpos.api.kitchen import my_packing_branch, my_screen_section

		# Put on the packing screen (and not on a kitchen section): that screen opens.
		if my_packing_branch(user) and not my_screen_section(user):
			return "/xpos/packing"
		return "/xpos/kitchen"
	if is_pos_user(user):
		return "/xpos/pos"
	return None


def on_login(login_manager):
	home = home_for(login_manager.user)
	if home:
		frappe.local.flags.home_page = home.lstrip("/") if home.startswith("/") else f"desk/{home}"


# Which part of a job each sidebar link / shortcut needs (None: the owner's only). The most
# specific address wins (stock/count before stock).
LINK_AREAS = [
	("/desk/xpos-screen/dashboard", ["dashboard"]),
	("/xpos/pos", ["pos"]),
	("/xpos/tables", ["pos"]),
	("/xpos/kitchen", ["kitchen"]),
	("/xpos/packing", ["packing", "kitchen"]),
	("/desk/xpos-screen/drawer-count", ["drawer"]),
	("/desk/xpos-screen/staff", ["staff"]),
	("/desk/xpos-screen/attendance-place", ["attendance"]),
	("/desk/xpos-screen/staff-setup", ["shifts"]),
	("/desk/xpos-screen/staff-setup/rules", None),
	("/desk/xpos-screen/drivers-report", ["delivery"]),
	("/desk/xpos-screen/delivery-zones", None),
	("/desk/xpos-screen/receipt-design", None),
	("/desk/xpos-screen/branches", None),
	("/desk/xpos-screen/menu", ["menu"]),
	("/desk/xpos-screen/menu/extras", ["menu_modifiers"]),
	("/desk/xpos-screen/stop-items", ["stop"]),
	("/desk/xpos-screen/offers", ["offers"]),
	("/desk/xpos-screen/stock", ["stock", "stock_count"]),
	("/desk/xpos-screen/stock/receive", ["stock_receive"]),
	("/desk/xpos-screen/stock/transfer", ["stock_transfer"]),
	("/desk/xpos-screen/stock/waste", ["stock_waste"]),
	("/desk/xpos-screen/stock/count", ["stock_count"]),
	("/desk/xpos-screen/stock/balance", ["stock_balance"]),
	("/desk/xpos-screen/stock/moves", ["stock_balance"]),
	("/desk/xpos-screen/min-stock", ["min_stock"]),
	("/desk/xpos-screen/purchases", ["purchases", "supplier_pay"]),
	("/desk/xpos-screen/purchases/suppliers", ["suppliers", "supplier_statement"]),
	("/desk/xpos-screen/purchases/invoice", ["purchase_invoices"]),
	("/desk/xpos-screen/purchases/pay", ["supplier_pay"]),
	("/desk/xpos-screen/cash", ["cash"]),
	("/desk/xpos-screen/cash/add", ["expenses"]),
	("/desk/xpos-screen/cash/expenses", ["expenses"]),
	("/desk/xpos-screen/cash/book", ["cash_book"]),
	("/desk/xpos-screen/cash/closings", ["closings"]),
	("/desk/xpos-screen/cash/counts", ["closings"]),
	("/desk/xpos-screen/sales-reports", ["reports"]),
	("/desk/xpos-screen/shift-reports", ["shift_reports"]),
	("/desk/xpos-screen/order-returns", ["order_return", "order_free", "sales_reports"]),
	("/desk/xpos-screen/sales-reports/pl", ["costs"]),
	("/desk/xpos-screen/sales-reports/invoices", ["sales_reports"]),
	("/desk/xpos-screen/sales-reports/items", ["sales_reports"]),
	("/desk/xpos-screen/sales-reports/trend", ["sales_reports"]),
	("/desk/xpos-screen/sales-reports/kitchen", ["sales_reports", "kitchen_report"]),
	("/desk/xpos-screen/admin-settings", None),
	("/desk/xpos-screen/other-settings", None),
	("/desk/xpos-screen/other-settings/tables", ["tables"]),
	("/desk/xpos-screen/other-settings/printers", None),
]


def link_rules(user: str | None = None) -> list | None:
	"""[[address, shown]] for a user with a job (None: everything shows)."""
	from xpos.xpos_restaurant.access import job_of, level

	if not job_of(user):
		return None
	rules = []
	for url, parts in LINK_AREAS:
		shown = bool(parts) and any((level(p, user) or "none") != "none" for p in parts)
		rules.append([url, shown])
	return sorted(rules, key=lambda r: -len(r[0]))


def _rule_for(rules: list, url: str):
	for u, shown in rules:
		if url == u or url.startswith(u + "/"):
			return shown
	return True


def hidden_links(user: str | None = None) -> list[str]:
	rules = link_rules(user)
	return [u for u, shown in rules if not shown] if rules else []


def extend_bootinfo(bootinfo):
	bootinfo.xpos_home = home_for()
	rules = link_rules()
	if rules:
		import json

		labels = []
		try:
			ws = json.load(open(frappe.get_app_path("xpos", "xpos_restaurant", "workspace", "restaurant", "restaurant.json")))
			for sc in ws.get("shortcuts") or []:
				url = sc.get("url") or ""
				if url and not _rule_for(rules, url):
					labels.append(frappe._(sc.get("label")))
		except Exception:
			pass
		bootinfo.xpos_hide = {"rules": rules, "labels": labels}
