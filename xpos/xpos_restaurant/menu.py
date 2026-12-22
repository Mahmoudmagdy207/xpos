"""Load a restaurant menu (item groups, items, prices, modifier groups, kitchen routing) from a JSON
file in ``xpos/xpos_restaurant/menus``. Safe to run again: it updates what exists and adds what is new.

    bench --site SITE execute xpos.xpos_restaurant.menu.load_menu --kwargs "{'menu': 'kak'}"
"""

import json
import os

import frappe
from frappe.utils import flt

MENUS_DIR = os.path.join(os.path.dirname(__file__), "menus")


def _read(menu: str) -> dict:
	path = menu if menu.endswith(".json") else os.path.join(MENUS_DIR, f"{menu}.json")
	with open(path, encoding="utf-8") as f:
		return json.load(f)


def _item_group(name: str, parent: str, is_group: int = 0) -> str:
	if not frappe.db.exists("Item Group", name):
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent, "is_group": is_group}
		).insert(ignore_permissions=True)
	return name


def _rows(group: dict):
	"""Yield (code, name, price, description, modifier override) for each item of a group."""
	for i, row in enumerate(group["items"], start=1):
		name, price = row[0], row[1]
		description = row[2] if len(row) > 2 else ""
		override = row[3] if len(row) > 3 else None
		code = row[4] if len(row) > 4 and row[4] else f"{group['prefix']}-{i:02d}"
		yield code, name, price, description, override


def _upsert_item(code, name, group, description, uom, hidden: bool = False) -> None:
	values = {
		"item_name": name,
		"item_group": group,
		"description": description or name,
		"stock_uom": uom,
		"is_stock_item": 0,
		"is_sales_item": 1,
		"disabled": 0,
	}
	if frappe.get_meta("Item").has_field("xpos_hide_in_pos"):
		values["xpos_hide_in_pos"] = 1 if hidden else 0
	if frappe.db.exists("Item", code):
		doc = frappe.get_doc("Item", code)
		doc.update(values)
		doc.save(ignore_permissions=True)
	else:
		frappe.get_doc({"doctype": "Item", "item_code": code, **values}).insert(ignore_permissions=True)


def _upsert_price(code, price, price_list) -> None:
	name = frappe.db.get_value("Item Price", {"item_code": code, "price_list": price_list}, "name")
	if name:
		frappe.db.set_value("Item Price", name, "price_list_rate", flt(price))
	else:
		frappe.get_doc(
			{"doctype": "Item Price", "item_code": code, "price_list": price_list, "price_list_rate": flt(price)}
		).insert(ignore_permissions=True)


def _upsert_modifier_group(spec: dict, sort: int) -> None:
	options = []
	for opt in spec["options"]:
		options.append(
			{
				"option_name": opt[0],
				"price": flt(opt[1]) if len(opt) > 1 and opt[1] else 0,
				"item": opt[2] if len(opt) > 2 else None,
				"is_default": 1 if len(opt) > 3 and opt[3] else 0,
			}
		)
	if frappe.db.exists("Item Modifier Group", spec["name"]):
		doc = frappe.get_doc("Item Modifier Group", spec["name"])
		doc.set("options", [])
	else:
		doc = frappe.new_doc("Item Modifier Group")
		doc.group_name = spec["name"]
	doc.min_select = spec.get("min", 0)
	doc.max_select = spec.get("max", 0)
	doc.sort_order = sort
	doc.disabled = 0
	for o in options:
		doc.append("options", o)
	doc.save(ignore_permissions=True)


def _set_modifiers(doctype: str, name: str, groups: list[str]) -> None:
	doc = frappe.get_doc(doctype, name)
	doc.set("xpos_modifier_groups", [{"modifier_group": g} for g in groups])
	doc.save(ignore_permissions=True)


def _kitchen(groups: list[str], company: str | None) -> None:
	station = frappe.db.get_value("Kitchen Station", {"is_default": 1}, "name") or frappe.db.get_value(
		"Kitchen Station", {}, "name"
	)
	if station:
		doc = frappe.get_doc("Kitchen Station", station)
	else:
		doc = frappe.get_doc({"doctype": "Kitchen Station", "station_name": "المطبخ", "is_default": 1})
		if company:
			doc.company = company
	have = {r.item_group for r in doc.item_groups}
	for g in groups:
		if g not in have:
			doc.append("item_groups", {"item_group": g})
	doc.save(ignore_permissions=True)


def load_menu(menu: str = "kak", price_list: str | None = None, company: str | None = None) -> dict:
	data = _read(menu)
	price_list = price_list or frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
	company = company or frappe.defaults.get_global_default("company")
	uom = "Nos" if frappe.db.exists("UOM", "Nos") else frappe.db.get_value("UOM", {}, "name")

	root = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name") or "All Item Groups"
	parent = _item_group(data.get("parent_group") or "Menu", root, is_group=1)

	# Option items first, so modifier groups can point at them.
	count = 0
	for group in data["groups"]:
		_item_group(group["name"], parent)
		for code, name, price, description, _ in _rows(group):
			_upsert_item(code, name, group["name"], description, uom, bool(group.get("hidden")))
			_upsert_price(code, price, price_list)
			count += 1

	for sort, spec in enumerate(data.get("modifier_groups", []), start=1):
		_upsert_modifier_group(spec, sort)

	kitchen_groups = []
	for group in data["groups"]:
		_set_modifiers("Item Group", group["name"], group.get("modifiers", []))
		for code, _name, _price, _desc, override in _rows(group):
			if override is not None:
				_set_modifiers("Item", code, override)
		if group.get("kitchen", True) and not group.get("hidden"):
			kitchen_groups.append(group["name"])
	_kitchen(kitchen_groups, company)

	frappe.db.commit()
	frappe.clear_cache()
	return {"items": count, "groups": len(data["groups"]), "price_list": price_list}


def hide_raw_material(doc, method=None):
	"""A stock item that isn't sold (a raw material) never shows on the till's item grid."""
	if doc.meta.has_field("xpos_hide_in_pos") and not doc.get("is_sales_item") and not doc.get("xpos_hide_in_pos"):
		doc.xpos_hide_in_pos = 1


def hide_raw_materials() -> None:
	"""Materials added before the rule above (modified, so the desktop tills pull the change)."""
	if not frappe.get_meta("Item").has_field("xpos_hide_in_pos"):
		return
	for code in frappe.get_all("Item", filters={"is_sales_item": 0, "xpos_hide_in_pos": 0}, pluck="name"):
		frappe.db.set_value("Item", code, "xpos_hide_in_pos", 1, update_modified=True)


def mark_hidden_items(menu: str = "kak") -> None:
	"""Keep option-only items (menu groups marked hidden) off the POS item grid."""
	if not frappe.get_meta("Item").has_field("xpos_hide_in_pos"):
		return
	try:
		data = _read(menu)
	except Exception:
		return
	for group in data.get("groups", []):
		if not group.get("hidden"):
			continue
		for code, *_ in _rows(group):
			if frappe.db.exists("Item", code) and not frappe.db.get_value("Item", code, "xpos_hide_in_pos"):
				frappe.db.set_value("Item", code, "xpos_hide_in_pos", 1, update_modified=True)
