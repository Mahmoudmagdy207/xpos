# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Restaurant settings on the POS Profile and the Kitchen User role. Safe to run repeatedly."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

KITCHEN_ROLE = "Kitchen User"


def get_custom_fields() -> dict:
	return {
		"POS Profile": [
			{
				"fieldname": "xpos_restaurant_tab",
				"fieldtype": "Tab Break",
				"label": "Restaurant",
				"insert_after": "default_print_format",
			},
			{
				"fieldname": "xpos_enable_kitchen",
				"fieldtype": "Check",
				"label": "Enable Kitchen (KOT)",
				"insert_after": "xpos_restaurant_tab",
				"description": "Show the Send to Kitchen button and the Kitchen screen.",
			},
			{
				"fieldname": "xpos_kot_on_payment",
				"fieldtype": "Check",
				"label": "Send to Kitchen on Payment",
				"default": "1",
				"insert_after": "xpos_enable_kitchen",
				"depends_on": "eval:doc.xpos_enable_kitchen",
				"description": "Items not yet sent go to the kitchen automatically when the sale is paid.",
			},
			{
				"fieldname": "xpos_kot_on_hold",
				"fieldtype": "Check",
				"label": "Send to Kitchen on Save as Draft",
				"default": "1",
				"insert_after": "xpos_kot_on_payment",
				"depends_on": "eval:doc.xpos_enable_kitchen",
			},
			{
				"fieldname": "xpos_kitchen_column",
				"fieldtype": "Column Break",
				"insert_after": "xpos_kot_on_hold",
			},
			{
				"fieldname": "xpos_default_order_type",
				"fieldtype": "Select",
				"label": "Default Order Type",
				"options": "Takeaway\nDelivery\nDine In",
				"default": "Takeaway",
				"insert_after": "xpos_kitchen_column",
				"depends_on": "eval:doc.xpos_enable_kitchen",
			},
			{
				"fieldname": "xpos_kitchen_screen",
				"fieldtype": "Check",
				"label": "Enable Kitchen Screen (KDS)",
				"default": "1",
				"insert_after": "xpos_default_order_type",
				"depends_on": "eval:doc.xpos_enable_kitchen",
				"description": "Show the Kitchen screen link in X POS. Turn off if you only use kitchen printers.",
			},
		]
	}


def setup_restaurant():
	if not frappe.db.exists("Role", KITCHEN_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": KITCHEN_ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)
	create_custom_fields(get_custom_fields(), ignore_validate=True, update=True)
