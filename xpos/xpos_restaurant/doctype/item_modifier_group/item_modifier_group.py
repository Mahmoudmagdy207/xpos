# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

MODIFIER_ITEM_GROUP = "Modifiers"


class ItemModifierGroup(Document):
	def validate(self):
		self.min_select = max(0, cint(self.min_select))
		self.max_select = max(0, cint(self.max_select))
		if self.max_select and self.min_select > self.max_select:
			frappe.throw(_("Minimum Choices cannot be more than Maximum Choices"))

		names = [row.option_name.strip() for row in self.options if row.option_name]
		if len(names) != len(set(names)):
			frappe.throw(_("Option names must be unique within the group"))
		defaults = [row for row in self.options if row.is_default]
		if self.max_select and len(defaults) > self.max_select:
			frappe.throw(_("More options are selected by default than the maximum allows"))

		for row in self.options:
			row.option_name = row.option_name.strip()
			row.price = flt(row.price)
			if row.price < 0:
				frappe.throw(_("Row {0}: Extra Price cannot be negative").format(row.idx))
			if row.price and not row.item:
				row.item = create_modifier_item(row.option_name)
			if row.item:
				sync_item_price(row.item, row.price)


def ensure_modifier_item_group() -> str:
	if not frappe.db.exists("Item Group", MODIFIER_ITEM_GROUP):
		root = frappe.db.get_value(
			"Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}
		) or (frappe.db.get_value("Item Group", {"is_group": 1}, order_by="lft asc"))
		frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": MODIFIER_ITEM_GROUP,
				"parent_item_group": root,
				"is_group": 0,
			}
		).insert(ignore_permissions=True)
	return MODIFIER_ITEM_GROUP


def create_modifier_item(option_name: str) -> str:
	"""A billing item for a priced option. ERPNext only invoices sales items, so it is one; the POS
	hides its item group from the catalog, so it only appears on invoices next to the item it modifies."""
	item = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": f"MOD-{frappe.generate_hash(length=8).upper()}",
			"item_name": option_name[:140],
			"item_group": ensure_modifier_item_group(),
			"stock_uom": frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos",
			"is_stock_item": 0,
			"is_sales_item": 1,
			"is_purchase_item": 0,
			"include_item_in_manufacturing": 0,
			"description": _("Modifier: {0}").format(option_name),
		}
	)
	item.insert(ignore_permissions=True)
	return item.name


def sync_item_price(item_code: str, price: float) -> None:
	"""Keep the option's price in every enabled selling price list, so the server prices the
	modifier line exactly as the cashier saw it."""
	price_lists = frappe.get_all("Price List", filters={"selling": 1, "enabled": 1}, pluck="name")
	for price_list in price_lists:
		existing = frappe.db.get_value(
			"Item Price",
			{"item_code": item_code, "price_list": price_list, "customer": ["in", ["", None]]},
			["name", "price_list_rate"],
			as_dict=True,
		)
		if existing:
			if flt(existing.price_list_rate) != flt(price):
				frappe.db.set_value("Item Price", existing.name, "price_list_rate", flt(price))
		else:
			frappe.get_doc(
				{
					"doctype": "Item Price",
					"item_code": item_code,
					"price_list": price_list,
					"price_list_rate": flt(price),
				}
			).insert(ignore_permissions=True)
