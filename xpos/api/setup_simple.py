"""The simple "other settings" screens: the cashier settings of each till (POS Profile), the
kitchen stations, the restaurant tables and WhatsApp ordering.

Only the fields listed here are read or written; everything else on the ERPNext records stays as
it is, and the full form is still there for anything not shown. Saving goes through the normal
document save, so the records' own checks still run.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from xpos.xpos_restaurant.branches import check_branch, user_branches, visible_branches
from xpos.xpos_restaurant.owner import is_owner

MANAGER_ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner"}

# Cashier settings shown on the screen, by section. Anything else on the POS Profile is untouched.
PROFILE_FIELDS = {
	"restaurant": [
		"xpos_enable_kitchen",
		"xpos_kot_on_payment",
		"xpos_kot_on_hold",
		"xpos_default_order_type",
		"xpos_kitchen_screen",
		"xpos_enable_tables",
		"xpos_show_order_type",
		"use_delivery_charges",
		"auto_set_delivery_charges",
	],
	"selling": [
		"allow_return",
		"max_discount_percentage_allowed",
		"allow_credit_sale",
		"block_sale_beyond_available_qty",
		"use_offline_mode",
		"display_additional_notes",
	],
	"closing": ["hide_expected_amount", "xpos_show_close_result"],
	"devices": ["xpos_require_approved_device", "xpos_open_from", "xpos_open_to"],
	"printer": ["xpos_receipt_printer_ip", "xpos_receipt_printer_port", "xpos_receipt_paper_width"],
	"money": ["xpos_currency_symbol", "xpos_symbol_on_right"],
}

STATION_FIELDS = ["print_mode", "copies", "printer_ip", "printer_port", "paper_width", "is_default", "disabled"]
TABLE_FIELDS = ["floor", "seats", "branch", "sort_order", "disabled"]
WHATSAPP_FIELDS = [
	"enabled",
	"pos_profile",
	"order_user",
	"default_order_type",
	"allow_web_orders",
	"notify_on_ready",
	"phone_number_id",
	"graph_api_version",
	"verify_token",
	"welcome_message",
	"accepted_message",
	"ready_message",
	"link_expiry_hours",
]
WHATSAPP_SECRETS = ["access_token", "app_secret"]


def _manager():
	from xpos.xpos_restaurant.access import require

	require("tills", False, lambda: bool(MANAGER_ROLES & set(frappe.get_roles())))


def _tables(write: bool = False):
	from xpos.xpos_restaurant.access import require

	require("tables", write, lambda: bool(MANAGER_ROLES & set(frappe.get_roles())))


def _owner():
	if not is_owner():
		frappe.throw(_("Only the owner changes these settings."), frappe.PermissionError)


def _parse(data) -> frappe._dict:
	return frappe._dict(frappe.parse_json(data) if isinstance(data, str) else (data or {}))


def _value(meta, field: str, value):
	df = meta.get_field(field)
	if not df:
		return None
	if df.fieldtype == "Check":
		return 1 if cint(value) else 0
	if df.fieldtype == "Int":
		return cint(value)
	if df.fieldtype in ("Float", "Currency", "Percent"):
		return flt(value)
	if df.fieldtype == "Select":
		options = [o for o in (df.options or "").split("\n")]
		return value if value in options else None
	if df.fieldtype == "Time":
		return value or None
	return (str(value).strip() if value is not None else "") or None


def _apply(doc, fields: list[str], data: dict) -> None:
	meta = frappe.get_meta(doc.doctype)
	for field in fields:
		if field in data and meta.has_field(field):
			value = _value(meta, field, data.get(field))
			df = meta.get_field(field)
			if df.fieldtype == "Select" and value is None and data.get(field):
				continue
			doc.set(field, value)


def _pick(doc, fields: list[str]) -> dict:
	meta = frappe.get_meta(doc.doctype)
	out = {}
	for field in fields:
		if meta.has_field(field):
			value = doc.get(field)
			if meta.get_field(field).fieldtype == "Time" and value:
				value = str(value)[:5].rjust(5, "0")
			out[field] = value
	return out


# ---- Cashier settings (POS Profile) -------------------------------------------------------------


def _visible_profiles() -> list[dict]:
	allowed = user_branches()
	rows = frappe.get_all(
		"POS Profile",
		filters={"disabled": 0},
		fields=["name", "xpos_branch", "warehouse", "selling_price_list", "company"],
		order_by="xpos_branch asc, name asc",
	)
	return [r for r in rows if allowed is None or r.xpos_branch in allowed]


@frappe.whitelist()
def get_tills() -> dict:
	_manager()
	return {"rows": [{"name": r.name, "branch": r.xpos_branch} for r in _visible_profiles()], "can_edit": is_owner()}


@frappe.whitelist()
def get_till(name: str) -> dict:
	_manager()
	if name not in {r.name for r in _visible_profiles()}:
		frappe.throw(_("You can't open this till."), frappe.PermissionError)
	doc = frappe.get_doc("POS Profile", name)
	fields = {section: _pick(doc, names) for section, names in PROFILE_FIELDS.items()}
	payments = [{"mode": p.mode_of_payment, "default": cint(p.default)} for p in doc.get("payments") or []]
	# Only ways to pay that have an account for this company can be added to a till.
	with_account = set(
		frappe.get_all(
			"Mode of Payment Account",
			filters={"company": doc.company, "default_account": ("is", "set"), "parenttype": "Mode of Payment"},
			pluck="parent",
		)
	)
	modes = [m for m in frappe.get_all("Mode of Payment", filters={"enabled": 1}, pluck="name", order_by="name asc") if m in with_account]
	return {
		"name": doc.name,
		"branch": doc.get("xpos_branch"),
		"warehouse": doc.warehouse,
		"price_list": doc.selling_price_list,
		"company": doc.company,
		"users": len(doc.get("applicable_for_users") or []),
		"currency": doc.currency,
		"currency_symbol": frappe.get_cached_value("Currency", doc.currency, "symbol") if doc.currency else "",
		"fields": fields,
		"payments": payments,
		"modes": modes,
		"can_edit": is_owner(),
	}


@frappe.whitelist(methods=["POST"])
def save_till(name: str, data) -> dict:
	_owner()
	data = _parse(data)
	doc = frappe.get_doc("POS Profile", name)
	for section, names in PROFILE_FIELDS.items():
		_apply(doc, names, data.get("fields", {}).get(section) or {})

	if "payments" in data:
		wanted = [p for p in data.payments or [] if p.get("mode")]
		if not wanted:
			frappe.throw(_("Keep at least one way to pay."))
		default = next((p["mode"] for p in wanted if cint(p.get("default"))), wanted[0]["mode"])
		old = {p.mode_of_payment: p for p in doc.get("payments") or []}
		doc.set("payments", [])
		for p in wanted:
			row = {"mode_of_payment": p["mode"], "default": 1 if p["mode"] == default else 0}
			if p["mode"] in old:
				row["allow_in_returns"] = old[p["mode"]].get("allow_in_returns")
			doc.append("payments", row)

	doc.save()
	return get_till(name)


# ---- Ways to pay ---------------------------------------------------------------------------------


@frappe.whitelist()
def get_payment_methods() -> dict:
	_owner()
	used = {}
	for r in frappe.get_all("POS Payment Method", filters={"parenttype": "POS Profile"}, fields=["mode_of_payment", "parent"]):
		used.setdefault(r.mode_of_payment, set()).add(r.parent)
	rows = frappe.get_all("Mode of Payment", fields=["name", "type", "enabled"], order_by="enabled desc, name asc")
	tills = [r.name for r in _visible_profiles()]
	return {
		"rows": [{"name": r.name, "type": r.type, "enabled": cint(r.enabled), "tills": sorted(used.get(r.name, []))} for r in rows],
		"tills": tills,
	}


def _group(company: str, kind: str) -> str | None:
	"""The Cash In Hand or Bank Accounts group of the company."""
	return frappe.db.get_value("Account", {"company": company, "account_type": kind, "is_group": 1}, "name")


@frappe.whitelist(methods=["POST"])
def add_payment_method(name: str, kind: str = "Bank", tills=None) -> dict:
	"""A new way to pay (a wallet, a card machine...), with its own account so the shift close
	shows what came in by it, added to the chosen tills."""
	_owner()
	name = (name or "").strip()
	kind = "Cash" if kind == "Cash" else "Bank"
	if not name:
		frappe.throw(_("Write the name of the payment method."))
	tills = frappe.parse_json(tills) if isinstance(tills, str) else (tills or [])
	if frappe.db.exists("Mode of Payment", name):
		mop = frappe.get_doc("Mode of Payment", name)
		mop.enabled = 1
	else:
		mop = frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": name, "type": kind, "enabled": 1})
	companies = set(frappe.get_all("POS Profile", filters={"name": ["in", tills or [""]]}, pluck="company")) or set(
		frappe.get_all("Company", pluck="name")
	)
	for company in companies:
		if any(row.company == company for row in mop.get("accounts") or []):
			continue
		parent = _group(company, kind)
		if not parent:
			frappe.throw(_("No {0} accounts group in {1}.").format(_(kind), company))
		abbr = frappe.get_cached_value("Company", company, "abbr")
		account = f"{name} - {abbr}"
		if not frappe.db.exists("Account", account):
			frappe.get_doc(
				{"doctype": "Account", "account_name": name, "company": company, "parent_account": parent, "account_type": kind, "is_group": 0}
			).insert(ignore_permissions=True)
		mop.append("accounts", {"company": company, "default_account": account})
	mop.flags.ignore_permissions = True
	mop.save() if not mop.is_new() else mop.insert()
	for till in tills:
		doc = frappe.get_doc("POS Profile", till)
		if not any(p.mode_of_payment == name for p in doc.payments):
			doc.append("payments", {"mode_of_payment": name, "default": 0})
			doc.save()
	return get_payment_methods()


@frappe.whitelist(methods=["POST"])
def remove_payment_method(name: str) -> dict:
	"""Stop a way to pay: taken off every till and turned off (old invoices keep it)."""
	_owner()
	if frappe.db.get_value("Mode of Payment", name, "type") == "Cash" and name == "Cash":
		frappe.throw(_("Cash is the drawer: it can't be removed."))
	for till in frappe.get_all("POS Payment Method", filters={"parenttype": "POS Profile", "mode_of_payment": name}, pluck="parent", distinct=True):
		doc = frappe.get_doc("POS Profile", till)
		left = [p for p in doc.payments if p.mode_of_payment != name]
		if not left:
			frappe.throw(_("{0} is the only way to pay on {1}.").format(name, till))
		if not any(cint(p.default) for p in left):
			left[0].default = 1
		doc.set("payments", left)
		doc.save()
	frappe.db.set_value("Mode of Payment", name, "enabled", 0)
	return get_payment_methods()


# ---- Kitchen stations ---------------------------------------------------------------------------


def _station_dict(doc) -> dict:
	out = {"name": doc.name, **_pick(doc, STATION_FIELDS)}
	out["groups"] = [g.item_group for g in doc.get("item_groups") or []]
	out["used"] = frappe.db.count("Kitchen Order", {"kitchen_station": doc.name}) if frappe.db.exists("DocType", "Kitchen Order") else 0
	return out


@frappe.whitelist()
def get_stations() -> dict:
	_manager()
	rows = [_station_dict(frappe.get_doc("Kitchen Station", n)) for n in frappe.get_all("Kitchen Station", pluck="name", order_by="is_default desc, creation asc")]
	groups = frappe.get_all("Item Group", filters={"name": ["!=", "All Item Groups"]}, pluck="name", order_by="name asc")
	return {"rows": rows, "groups": groups, "can_edit": is_owner()}


@frappe.whitelist(methods=["POST"])
def save_station(data) -> dict:
	_owner()
	data = _parse(data)
	title = (data.get("name") or "").strip()
	old = data.get("old_name")
	if not title:
		frappe.throw(_("Write the station's name."))
	if old and old != title:
		if frappe.db.exists("Kitchen Station", title):
			frappe.throw(_("There is already a station called {0}.").format(title))
		frappe.rename_doc("Kitchen Station", old, title, force=True)
		frappe.db.set_value("Kitchen Station", title, "station_name", title)
	if old:
		doc = frappe.get_doc("Kitchen Station", title)
	else:
		if frappe.db.exists("Kitchen Station", title):
			frappe.throw(_("There is already a station called {0}.").format(title))
		doc = frappe.new_doc("Kitchen Station")
		doc.station_name = title
	_apply(doc, STATION_FIELDS, data)
	if "groups" in data:
		valid = set(frappe.get_all("Item Group", pluck="name"))
		doc.set("item_groups", [{"item_group": g} for g in dict.fromkeys(data.groups or []) if g in valid])
	doc.save() if not doc.is_new() else doc.insert()
	# A menu group belongs to one section: taken off the others.
	mine = {r.item_group for r in doc.item_groups}
	if mine:
		for row in frappe.get_all(
			"Kitchen Station Item Group",
			filters={"parenttype": "Kitchen Station", "parent": ["!=", doc.name], "item_group": ["in", list(mine)]},
			pluck="name",
		):
			frappe.db.delete("Kitchen Station Item Group", {"name": row})
	return _station_dict(doc)


@frappe.whitelist(methods=["POST"])
def delete_station(name: str) -> dict:
	_owner()
	if frappe.db.exists("DocType", "Kitchen Order") and frappe.db.exists("Kitchen Order", {"kitchen_station": name}):
		frappe.throw(_("This station already has kitchen tickets: turn it off instead."))
	frappe.delete_doc("Kitchen Station", name)
	return {"ok": True}


# ---- Tables -------------------------------------------------------------------------------------


def _table_used(name: str) -> bool:
	for doctype in ("Sales Invoice", "POS Invoice"):
		if frappe.db.exists("DocType", doctype) and frappe.get_meta(doctype).has_field("xpos_table"):
			if frappe.db.exists(doctype, {"xpos_table": name}):
				return True
	return False


@frappe.whitelist()
def get_tables() -> dict:
	_tables()
	allowed = user_branches()
	rows = frappe.get_all(
		"Restaurant Table",
		fields=["name", "floor", "seats", "branch", "sort_order", "disabled"],
		order_by="branch asc, floor asc, sort_order asc, name asc",
	)
	rows = [r for r in rows if allowed is None or r.branch in allowed]
	return {"rows": rows, "branches": visible_branches(), "all_branches": allowed is None}


def _check_table_branch(branch: str | None):
	if not branch and user_branches() is not None:
		frappe.throw(_("Choose the table's branch."))
	if branch and not frappe.db.exists("Branch", branch):
		frappe.throw(_("Choose the table's branch."))
	check_branch(branch)


@frappe.whitelist(methods=["POST"])
def save_table(data) -> dict:
	_tables(True)
	data = _parse(data)
	title = (data.get("name") or "").strip()
	old = data.get("old_name")
	if not title:
		frappe.throw(_("Write the table's name or number."))
	if old:
		check_branch(frappe.db.get_value("Restaurant Table", old, "branch"))
	_check_table_branch(data.get("branch"))
	if old and old != title:
		if frappe.db.exists("Restaurant Table", title):
			frappe.throw(_("There is already a table called {0}.").format(title))
		frappe.rename_doc("Restaurant Table", old, title, force=True)
		frappe.db.set_value("Restaurant Table", title, "table_name", title)
	if old:
		doc = frappe.get_doc("Restaurant Table", title)
	else:
		if frappe.db.exists("Restaurant Table", title):
			frappe.throw(_("There is already a table called {0}.").format(title))
		doc = frappe.new_doc("Restaurant Table")
		doc.table_name = title
	_apply(doc, TABLE_FIELDS, data)
	doc.flags.ignore_permissions = True
	doc.save() if not doc.is_new() else doc.insert()
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def add_tables(branch: str | None, count: int, floor: str | None = None, seats: int = 4) -> dict:
	"""Add several numbered tables at once (the next free numbers in the branch)."""
	_tables(True)
	_check_table_branch(branch)
	count = max(1, min(cint(count), 100))
	prefix = f"{branch} - " if branch and frappe.db.count("Branch") > 1 else ""
	added, n = [], 0
	while len(added) < count and n < 1000:
		n += 1
		title = f"{prefix}{n}"
		if frappe.db.exists("Restaurant Table", title):
			continue
		doc = frappe.new_doc("Restaurant Table")
		doc.update({"table_name": title, "branch": branch, "floor": floor, "seats": cint(seats) or 4, "sort_order": n})
		doc.flags.ignore_permissions = True
		doc.insert()
		added.append(doc.name)
	return {"added": added}


@frappe.whitelist(methods=["POST"])
def delete_table(name: str) -> dict:
	_tables(True)
	check_branch(frappe.db.get_value("Restaurant Table", name, "branch"))
	if _table_used(name):
		frappe.throw(_("This table already has orders: turn it off instead."))
	frappe.delete_doc("Restaurant Table", name, ignore_permissions=True)
	return {"ok": True}


# ---- WhatsApp -----------------------------------------------------------------------------------


@frappe.whitelist()
def get_whatsapp() -> dict:
	_owner()
	doc = frappe.get_single("XPOS WhatsApp Settings")
	out = _pick(doc, WHATSAPP_FIELDS)
	for field in WHATSAPP_SECRETS:
		out[f"{field}_set"] = bool(doc.get(field))
	out["webhook_url"] = doc.webhook_url
	from xpos.api.whatsapp import templates

	out["templates"] = templates()
	out["tills"] = [r.name for r in _visible_profiles()]
	out["users"] = frappe.get_all("User", filters={"enabled": 1, "user_type": "System User", "name": ["!=", "Guest"]}, pluck="name", order_by="name asc")
	return out


@frappe.whitelist(methods=["POST"])
def save_whatsapp(data) -> dict:
	_owner()
	data = _parse(data)
	doc = frappe.get_single("XPOS WhatsApp Settings")
	_apply(doc, WHATSAPP_FIELDS, data)
	for field in WHATSAPP_SECRETS:
		value = (data.get(field) or "").strip()
		if value:  # empty keeps the saved secret
			doc.set(field, value)
	doc.save()
	if isinstance(data.get("templates"), dict):
		from xpos.api.whatsapp import save_templates

		save_templates(data["templates"])
	return get_whatsapp()
