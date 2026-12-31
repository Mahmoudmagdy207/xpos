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
			{
				"fieldname": "xpos_enable_tables",
				"fieldtype": "Check",
				"label": "Enable Tables (Dine In)",
				"insert_after": "xpos_kitchen_screen",
				"description": "Show the Tables screen: one open tab per table, with transfer and merge.",
			},
			{
				"fieldname": "xpos_show_order_type",
				"fieldtype": "Check",
				"label": "Ask for Order Type",
				"default": "1",
				"insert_after": "xpos_enable_tables",
				"description": "Show Takeaway / Delivery / Dine In buttons in the cart.",
			},
			{
				"fieldname": "xpos_show_close_result",
				"label": "Show Over / Short to Cashier After Closing",
				"fieldtype": "Check",
				"default": "1",
				"insert_after": "xpos_show_order_type",
				"description": "With blind closing the cashier enters the counted cash without seeing the expected amount; once the shift is closed they see whether the drawer was right, short or over.",
			},
			{
				"fieldname": "xpos_security_section",
				"fieldtype": "Section Break",
				"label": "Devices & Opening Hours",
				"insert_after": "xpos_show_close_result",
			},
			{
				"fieldname": "xpos_require_approved_device",
				"fieldtype": "Check",
				"label": "Only Approved Devices",
				"insert_after": "xpos_security_section",
				"description": "Cashiers can use the POS only on a device the owner (System Manager) approved in the POS Device list. Managers are not restricted.",
			},
			{
				"fieldname": "xpos_open_from",
				"fieldtype": "Time",
				"label": "Cashiers Can Sign In From",
				"insert_after": "xpos_require_approved_device",
			},
			{
				"fieldname": "xpos_open_to",
				"fieldtype": "Time",
				"label": "Until",
				"insert_after": "xpos_open_from",
				"description": "Leave both empty for no limit. May run past midnight, e.g. 10:00 to 03:00.",
			},
			{
				"fieldname": "xpos_printer_section",
				"fieldtype": "Section Break",
				"label": "Receipt Printer (Network)",
				"insert_after": "xpos_open_to",
			},
			{
				"fieldname": "xpos_receipt_printer_ip",
				"fieldtype": "Data",
				"label": "Receipt Printer IP",
				"insert_after": "xpos_printer_section",
				"description": "Cashier receipt printer on the restaurant network, e.g. 192.168.1.51. The Android app prints on it directly; other devices use the print dialog.",
			},
			{
				"fieldname": "xpos_receipt_printer_port",
				"fieldtype": "Int",
				"label": "Port",
				"default": "9100",
				"insert_after": "xpos_receipt_printer_ip",
			},
			{
				"fieldname": "xpos_receipt_paper_width",
				"fieldtype": "Select",
				"label": "Paper Width",
				"options": "80mm\n58mm",
				"default": "80mm",
				"insert_after": "xpos_receipt_printer_port",
			},
			{
				"fieldname": "xpos_currency_symbol",
				"fieldtype": "Data",
				"label": "Currency Symbol on the Till",
				"insert_after": "xpos_receipt_paper_width",
				"description": "How money is written on this till and its receipts, e.g. ج.م. Empty = the currency's own symbol.",
			},
			{
				"fieldname": "xpos_symbol_on_right",
				"fieldtype": "Check",
				"label": "Symbol After the Amount",
				"insert_after": "xpos_currency_symbol",
			},
			{
				"fieldname": "xpos_receipt_design",
				"fieldtype": "Long Text",
				"label": "Receipt Design",
				"description": "Set from the Receipt Design screen in the POS.",
				"hidden": 1,
				"insert_after": "xpos_receipt_paper_width",
			},
			{
				"fieldname": "xpos_branch",
				"fieldtype": "Link",
				"options": "Branch",
				"label": "Branch",
				"description": "The branch this till works for: its online orders, drivers, staff meals and reports.",
				"insert_after": "company",
			},
			# Copied from the branch (Other settings > Kitchen sections): the packing copy the till prints.
			{
				"fieldname": "xpos_packing_copy",
				"fieldtype": "Select",
				"options": "\nInvoice\nSlip",
				"label": "Packing copy",
				"hidden": 1,
				"insert_after": "xpos_symbol_on_right",
			},
			{"fieldname": "xpos_packing_printer_ip", "fieldtype": "Data", "label": "Packing printer IP", "hidden": 1, "insert_after": "xpos_packing_copy"},
			{"fieldname": "xpos_packing_printer_port", "fieldtype": "Int", "label": "Packing printer port", "hidden": 1, "insert_after": "xpos_packing_printer_ip"},
			{"fieldname": "xpos_packing_paper_width", "fieldtype": "Data", "label": "Packing paper width", "hidden": 1, "insert_after": "xpos_packing_printer_port"},
			# Copied from the branch: no packing printer -> the cashier prints the packing paper; and
			# the customer's bill printed when the order goes to the kitchen (off: once, when paid / out).
			{"fieldname": "xpos_packing_at_cashier", "fieldtype": "Check", "label": "Packing paper on the cashier's printer", "hidden": 1, "insert_after": "xpos_packing_paper_width"},
			{"fieldname": "xpos_bill_on_kitchen", "fieldtype": "Check", "label": "Customer's bill when sent to the kitchen", "hidden": 1, "insert_after": "xpos_packing_at_cashier"},
			{"fieldname": "xpos_pickup_remind", "fieldtype": "Int", "label": "Pickup reminder (minutes before)", "hidden": 1, "insert_after": "xpos_bill_on_kitchen"},
			{"fieldname": "xpos_pickup_show", "fieldtype": "Int", "label": "Pickup shows to the cashier (minutes before)", "hidden": 1, "insert_after": "xpos_pickup_remind"},
			# Copied from the branch (Branches > Cashier invoices): print the full report at closing.
			{"fieldname": "xpos_full_close_report", "fieldtype": "Check", "label": "Print the full shift report at closing", "hidden": 1, "insert_after": "xpos_packing_paper_width"},
		]
	}


def _modifier_fields(insert_after: str) -> list[dict]:
	return [
		{
			"fieldname": "xpos_modifiers_section",
			"fieldtype": "Section Break",
			"label": "POS Modifiers",
			"insert_after": insert_after,
			"collapsible": 1,
		},
		{
			"fieldname": "xpos_modifier_groups",
			"fieldtype": "Table MultiSelect",
			"label": "Modifier Groups",
			"options": "Item Modifier Group Link",
			"insert_after": "xpos_modifiers_section",
			"description": "Choices the cashier is asked for when adding this item (size, extras, remove...).",
		},
	]


def _invoice_fields() -> list[dict]:
	return [
		{
			# The number the till printed on the receipt (POS02-15): the same on the computer and
			# here, so a receipt in the customer's hand is found at once.
			"fieldname": "xpos_receipt_no",
			"fieldtype": "Data",
			"label": "Receipt No",
			"insert_after": "customer",
			"read_only": 1,
			"in_list_view": 1,
			"in_standard_filter": 1,
			"search_index": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "xpos_restaurant_section",
			"fieldtype": "Section Break",
			"label": "Restaurant",
			"insert_after": "pos_notes",
			"collapsible": 1,
		},
		{
			# The cashier computer it came from (its shift's device, e.g. BR04-POS02).
			"fieldname": "xpos_device",
			"fieldtype": "Data",
			"label": "Cashier device",
			"insert_after": "xpos_restaurant_section",
			"read_only": 1,
			"in_standard_filter": 1,
			"search_index": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "xpos_order_type",
			"fieldtype": "Select",
			"label": "Order Type",
			"options": "\nTakeaway\nDelivery\nDine In",
			"insert_after": "xpos_restaurant_section",
			"in_standard_filter": 1,
			"allow_on_submit": 1,
		},
		{
			"fieldname": "xpos_table",
			"fieldtype": "Link",
			"label": "Table",
			"options": "Restaurant Table",
			"insert_after": "xpos_order_type",
			"search_index": 1,
		},
		{
			"fieldname": "xpos_source",
			"fieldtype": "Select",
			"label": "Order Source",
			"options": "POS\nWhatsApp\nOther",
			"default": "POS",
			"insert_after": "xpos_table",
		},
		{
			"fieldname": "xpos_restaurant_column",
			"fieldtype": "Column Break",
			"insert_after": "xpos_source",
		},
		{
			"fieldname": "xpos_contact_phone",
			"fieldtype": "Data",
			"label": "Contact Phone",
			"options": "Phone",
			"insert_after": "xpos_restaurant_column",
		},
		{
			"fieldname": "xpos_delivery_address",
			"fieldtype": "Small Text",
			"label": "Delivery Address",
			"insert_after": "xpos_contact_phone",
		},
		{
			"fieldname": "xpos_driver",
			"fieldtype": "Link",
			"label": "Delivery Driver",
			"options": "Delivery Driver",
			"insert_after": "xpos_delivery_address",
		},
		{
			"fieldname": "xpos_delivery_status",
			"fieldtype": "Select",
			"label": "Delivery Status",
			"options": "\nOut\nSettled\nReturned",
			"insert_after": "xpos_driver",
			"in_standard_filter": 1,
		},
		# Placed (dine-in / delivery "Pay", or an online order taken): already with the kitchen and
		# on the priced bill, so its lines can be added to, not removed.
		{"fieldname": "xpos_placed", "fieldtype": "Check", "label": "Placed", "insert_after": "xpos_delivery_status", "read_only": 1, "no_copy": 1},
		# Who placed / took it: their shift does not close while it is still open.
		{"fieldname": "xpos_placed_by", "fieldtype": "Link", "options": "User", "label": "Placed by", "insert_after": "xpos_placed", "read_only": 1, "no_copy": 1},
		# Pickup from the branch: a takeaway that goes to the kitchen now and is paid when the
		# customer comes (online, or taken by phone at the cashier), at the time they chose.
		{"fieldname": "xpos_pickup", "fieldtype": "Check", "label": "Pickup from the branch", "insert_after": "xpos_placed_by", "no_copy": 1},
		{"fieldname": "xpos_pickup_at", "fieldtype": "Datetime", "label": "Pickup time", "insert_after": "xpos_pickup", "no_copy": 1, "depends_on": "xpos_pickup"},
		# The receipt sent to the customer on WhatsApp (its total: a change sends it again), and
		# the alert sent when an online order waited too long.
		{"fieldname": "xpos_wa_sent_total", "fieldtype": "Currency", "label": "WhatsApp receipt total", "insert_after": "xpos_pickup_at", "read_only": 1, "no_copy": 1, "hidden": 1, "allow_on_submit": 1},
		{"fieldname": "xpos_wa_sent", "fieldtype": "Check", "label": "WhatsApp receipt sent", "insert_after": "xpos_wa_sent_total", "read_only": 1, "no_copy": 1, "hidden": 1, "allow_on_submit": 1},
		{"fieldname": "xpos_wa_late_alerted", "fieldtype": "Check", "label": "Late alert sent", "insert_after": "xpos_wa_sent", "read_only": 1, "no_copy": 1, "hidden": 1},
		# A discount given on the cashier: who allowed it (someone with the Jobs power "discount",
		# who typed their password, or gave it themselves), why, when, and whether without internet.
		{"fieldname": "xpos_discount_by", "fieldtype": "Link", "options": "User", "label": "Discount approved by", "insert_after": "xpos_placed_by", "read_only": 1, "no_copy": 1},
		{"fieldname": "xpos_discount_reason", "fieldtype": "Small Text", "label": "Discount reason", "insert_after": "xpos_discount_by", "read_only": 1, "no_copy": 1},
		{"fieldname": "xpos_discount_at", "fieldtype": "Datetime", "label": "Discount approved at", "insert_after": "xpos_discount_reason", "read_only": 1, "no_copy": 1},
		{"fieldname": "xpos_discount_offline", "fieldtype": "Check", "label": "Discount approved without internet", "insert_after": "xpos_discount_at", "read_only": 1, "no_copy": 1},
		# Dine-in service charge taken off this order (who allowed it and why).
		{"fieldname": "xpos_service_removed", "fieldtype": "Check", "label": "Service charge removed", "insert_after": "xpos_discount_offline", "read_only": 1, "no_copy": 1},
		{"fieldname": "xpos_service_removed_by", "fieldtype": "Link", "options": "User", "label": "Service removed by", "insert_after": "xpos_service_removed", "read_only": 1, "no_copy": 1},
		{"fieldname": "xpos_service_reason", "fieldtype": "Small Text", "label": "Why the service was removed", "insert_after": "xpos_service_removed_by", "read_only": 1, "no_copy": 1},
		# The customer did not take it: the driver brought it back (nothing left the stock, the
		# order was never paid). The owner then marks it sold to someone else or wastes parts.
		{"fieldname": "xpos_return_reason", "fieldtype": "Small Text", "label": "Return reason", "insert_after": "xpos_delivery_status", "read_only": 1, "depends_on": "eval:doc.xpos_delivery_status=='Returned'"},
		{"fieldname": "xpos_returned_at", "fieldtype": "Datetime", "label": "Returned at", "insert_after": "xpos_return_reason", "read_only": 1, "depends_on": "eval:doc.xpos_delivery_status=='Returned'"},
		{"fieldname": "xpos_returned_by", "fieldtype": "Link", "options": "User", "label": "Returned by", "insert_after": "xpos_returned_at", "read_only": 1, "depends_on": "eval:doc.xpos_delivery_status=='Returned'"},
		{"fieldname": "xpos_return_result", "fieldtype": "Select", "options": "\nResold\nWasted", "label": "Return result", "insert_after": "xpos_returned_by", "read_only": 1, "depends_on": "eval:doc.xpos_delivery_status=='Returned'"},
		{"fieldname": "xpos_waste_entry", "fieldtype": "Link", "options": "Stock Entry", "label": "Waste entry", "insert_after": "xpos_return_result", "read_only": 1, "depends_on": "eval:doc.xpos_waste_entry"},
		{
			"fieldname": "xpos_driver_fee",
			"fieldtype": "Currency",
			"label": "Fee kept by driver",
			"description": "External driver: the customer pays this to the driver; it is not shop income.",
			"insert_after": "xpos_delivery_status",
		},
		{
			"fieldname": "xpos_dispatched_at",
			"fieldtype": "Datetime",
			"label": "Out for delivery at",
			"read_only": 1,
			"insert_after": "xpos_driver_fee",
		},
		{
			"fieldname": "xpos_settled_at",
			"fieldtype": "Datetime",
			"label": "Settled at",
			"read_only": 1,
			"insert_after": "xpos_dispatched_at",
		},
		{
			"fieldname": "xpos_delivery_location",
			"fieldtype": "Data",
			"label": "Delivery Location (lat,lng)",
			"insert_after": "xpos_settled_at",
		},
		{
			"fieldname": "xpos_dispatched_by",
			"fieldtype": "Link",
			"options": "User",
			"label": "Sent out by",
			"read_only": 1,
			"insert_after": "xpos_delivery_location",
		},
		# A return made from the orders screen: a return, or an order made free (the customer
		# had a complaint), with why.
		{"fieldname": "xpos_return_kind", "fieldtype": "Select", "options": "\nReturn\nFree", "label": "Return kind", "read_only": 1, "insert_after": "xpos_dispatched_by"},
		{"fieldname": "xpos_return_reason", "fieldtype": "Small Text", "label": "Return reason", "read_only": 1, "insert_after": "xpos_return_kind"},
	]


def _invoice_item_fields() -> list[dict]:
	return [
		{
			"fieldname": "xpos_line_uid",
			"fieldtype": "Data",
			"label": "POS Line ID",
			"insert_after": "additional_notes",
			"read_only": 1,
			"hidden": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "xpos_modifier_of",
			"fieldtype": "Data",
			"label": "Modifier Of (POS Line ID)",
			"insert_after": "xpos_line_uid",
			"read_only": 1,
			"hidden": 1,
			"no_copy": 1,
		},
	]


def get_restaurant_fields() -> dict:
	fields = {
		"User": [
			{
				# A job the owner made (Settings > Jobs): what this person can open and change.
				"fieldname": "xpos_job",
				"fieldtype": "Link",
				"options": "Staff Job",
				"label": "Restaurant job",
				"insert_after": "role_profile_name",
			},
			# Orders this user may still make free (a number or an amount, per their job).
			{"fieldname": "xpos_free_left", "fieldtype": "Float", "label": "Free orders left", "insert_after": "xpos_job", "read_only": 1},
			# Drawer-count code (6 digits, kept hashed): counts on any till of the branch, even offline.
			{"fieldname": "xpos_count_code", "fieldtype": "Data", "label": "Drawer count code", "hidden": 1, "insert_after": "xpos_free_left", "no_copy": 1},
			# 4-digit PIN for the cashier (hashed) and "close after the open shift" (employee suspended).
			{"fieldname": "xpos_pin", "fieldtype": "Data", "label": "Cashier PIN", "hidden": 1, "insert_after": "xpos_count_code", "no_copy": 1},
			{"fieldname": "xpos_disable_after_shift", "fieldtype": "Check", "label": "Close after the open shift", "hidden": 1, "insert_after": "xpos_pin"},
		],
		"Branch": [
			# Set from Other settings > Kitchen sections.
			{"fieldname": "xpos_kitchen_section", "fieldtype": "Section Break", "label": "Kitchen and packing", "insert_after": "branch"},
			{"fieldname": "xpos_packing_screen", "fieldtype": "Check", "label": "Packing screen", "insert_after": "xpos_kitchen_section"},
			# Other settings > Printers: the cashiers share their tables over the shop network offline.
			{"fieldname": "xpos_lan_tables", "fieldtype": "Check", "label": "Share tables between cashiers (shop network)", "default": "0", "insert_after": "xpos_packing_screen"},
			# Other settings > Service and tax: dine-in service charge and tax (each one optional).
			{"fieldname": "xpos_service_enabled", "fieldtype": "Check", "label": "Dine-in service charge", "default": "0", "insert_after": "xpos_lan_tables"},
			{"fieldname": "xpos_service_rate", "fieldtype": "Percent", "label": "Service charge %", "insert_after": "xpos_service_enabled"},
			{"fieldname": "xpos_tax_enabled", "fieldtype": "Check", "label": "Tax on the food", "default": "0", "insert_after": "xpos_service_rate"},
			{"fieldname": "xpos_tax_rate", "fieldtype": "Percent", "label": "Tax %", "insert_after": "xpos_tax_enabled"},
			{
				"fieldname": "xpos_packing_copy",
				"fieldtype": "Select",
				"options": "\nInvoice\nSlip",
				"label": "Packing copy",
				"description": "Invoice: the full receipt again. Slip: the order number and items without prices.",
				"insert_after": "xpos_packing_screen",
			},
			{"fieldname": "xpos_packing_printer_ip", "fieldtype": "Data", "label": "Packing printer IP", "insert_after": "xpos_packing_copy"},
			{"fieldname": "xpos_packing_printer_port", "fieldtype": "Int", "label": "Packing printer port", "default": "9100", "insert_after": "xpos_packing_printer_ip"},
			{"fieldname": "xpos_packing_paper_width", "fieldtype": "Select", "options": "80mm\n58mm", "default": "80mm", "label": "Packing paper width", "insert_after": "xpos_packing_printer_port"},
			{"fieldname": "xpos_packing_at_cashier", "fieldtype": "Check", "label": "No packing printer: the cashier prints the packing paper", "default": "0", "insert_after": "xpos_packing_paper_width"},
			{"fieldname": "xpos_bill_on_kitchen", "fieldtype": "Check", "label": "Print the customer's bill when the order goes to the kitchen", "default": "0", "insert_after": "xpos_packing_at_cashier"},
			{"fieldname": "xpos_pickup_remind", "fieldtype": "Int", "label": "Remind the cashier of a pickup (minutes before)", "default": "10", "insert_after": "xpos_bill_on_kitchen"},
			{"fieldname": "xpos_pickup_prep", "fieldtype": "Int", "label": "Earliest pickup after ordering (minutes)", "default": "20", "insert_after": "xpos_pickup_remind"},
			{"fieldname": "xpos_pickup_show", "fieldtype": "Int", "label": "A pickup shows to the cashier (minutes before its time)", "default": "30", "insert_after": "xpos_pickup_prep"},
			{"fieldname": "xpos_packing_users", "fieldtype": "Small Text", "label": "Packing screen users", "insert_after": "xpos_pickup_prep"},
			# When the branch takes online orders (week, special dates, last order, pause): JSON.
			{"fieldname": "xpos_online_hours", "fieldtype": "Long Text", "label": "Online ordering hours", "hidden": 1, "insert_after": "xpos_packing_users"},
			# WhatsApp of the branch (numbers linked by QR): replies, receipts, alerts. JSON.
			{"fieldname": "xpos_wa", "fieldtype": "Long Text", "label": "WhatsApp settings", "hidden": 1, "insert_after": "xpos_online_hours"},
			{"fieldname": "xpos_late_minutes", "fieldtype": "Int", "label": "Late after (minutes)", "default": "15", "insert_after": "xpos_packing_users"},
			# The key the branch's cashiers and screens use with each other on the shop network.
			{"fieldname": "xpos_lan_key", "fieldtype": "Data", "label": "Shop network key", "hidden": 1, "insert_after": "xpos_late_minutes"},
			# What a cashier sees of the invoices on this branch's tills (Branches > the branch).
			{"fieldname": "xpos_cashier_section", "fieldtype": "Section Break", "label": "Cashier invoices", "insert_after": "xpos_lan_key"},
			{"fieldname": "xpos_inv_last_on", "fieldtype": "Check", "label": "The cashier sees only the last invoices", "insert_after": "xpos_cashier_section"},
			{"fieldname": "xpos_inv_last_n", "fieldtype": "Int", "label": "How many", "default": "5", "insert_after": "xpos_inv_last_on"},
			{"fieldname": "xpos_inv_hide_on", "fieldtype": "Check", "label": "Invoices disappear after a while", "insert_after": "xpos_inv_last_n"},
			{"fieldname": "xpos_inv_hide_minutes", "fieldtype": "Int", "label": "After (minutes)", "default": "30", "insert_after": "xpos_inv_hide_on"},
			{"fieldname": "xpos_inv_copies_on", "fieldtype": "Check", "label": "Limit customer copies", "insert_after": "xpos_inv_hide_minutes"},
			{"fieldname": "xpos_inv_copies", "fieldtype": "Int", "label": "Customer copies per shift", "default": "2", "insert_after": "xpos_inv_copies_on"},
			{"fieldname": "xpos_inv_no_reports", "fieldtype": "Check", "label": "No reports on the cashier", "insert_after": "xpos_inv_copies"},
			{"fieldname": "xpos_full_close_report", "fieldtype": "Check", "label": "Print the full shift report at closing and drawer count", "insert_after": "xpos_inv_no_reports"},
			{"fieldname": "xpos_active_own", "fieldtype": "Check", "label": "Each cashier sees only their own active orders", "insert_after": "xpos_full_close_report"},
		],
		"POS Device": [
			# A kitchen or packing screen (Other settings > Printers): it never sells, opens only its
			# screen, and the branch's cashiers send it the tickets over the shop network.
			{"fieldname": "xpos_screen_kind", "fieldtype": "Select", "options": "\nKitchen\nPacking", "label": "Screen", "insert_after": "ip_address"},
			{"fieldname": "xpos_screen_station", "fieldtype": "Link", "options": "Kitchen Station", "label": "Kitchen section", "insert_after": "xpos_screen_kind"},
			{"fieldname": "xpos_screen_ip", "fieldtype": "Data", "label": "Screen IP (shop network)", "insert_after": "xpos_screen_station"},
			{"fieldname": "xpos_screen_port", "fieldtype": "Int", "label": "Screen port", "default": "9310", "insert_after": "xpos_screen_ip"},
			# This device's own receipt printer (Other settings > Printers); empty = its till's.
			{"fieldname": "xpos_printer_ip", "fieldtype": "Data", "label": "Printer IP", "insert_after": "ip_address"},
			{"fieldname": "xpos_printer_port", "fieldtype": "Int", "label": "Printer port", "default": "9100", "insert_after": "xpos_printer_ip"},
			{"fieldname": "xpos_paper_width", "fieldtype": "Select", "options": "80mm\n58mm", "default": "80mm", "label": "Paper width", "insert_after": "xpos_printer_port"},
		],
		"Customer": [
			{
				# The delivery address as one line, kept up to date from the customer's addresses so
				# every cashier computer has it without internet.
				"fieldname": "xpos_delivery_address",
				"fieldtype": "Small Text",
				"label": "Delivery address",
				"insert_after": "mobile_no",
			},
			{
				# The customer's door on the map ('lat,lng'), set by the cashier: the next order has it.
				"fieldname": "xpos_delivery_location",
				"fieldtype": "Data",
				"label": "Delivery location (map)",
				"insert_after": "xpos_delivery_address",
			},
			{
				# The id a cashier computer gave a customer it added offline (so a resend never doubles it).
				"fieldname": "xpos_local_id",
				"fieldtype": "Data",
				"label": "Local id",
				"insert_after": "xpos_delivery_address",
				"read_only": 1,
				"hidden": 1,
				"search_index": 1,
				"no_copy": 1,
			},
		],
		"POS Opening Shift": [
			{
				# Which cashier computer opened it (POS02): shown in the owner's open-shifts list.
				"fieldname": "xpos_device",
				"fieldtype": "Data",
				"label": "Cashier device",
				"insert_after": "pos_profile",
				"read_only": 1,
				"in_list_view": 1,
			},
		],
		# A customer's delivery addresses (several), each with its details and its door on the map.
		"Address": [
			{"fieldname": "xpos_area", "fieldtype": "Data", "label": "Area / compound", "insert_after": "address_line2"},
			{"fieldname": "xpos_street", "fieldtype": "Data", "label": "Street", "insert_after": "xpos_area"},
			{"fieldname": "xpos_building", "fieldtype": "Data", "label": "Building", "insert_after": "xpos_street"},
			{"fieldname": "xpos_floor", "fieldtype": "Data", "label": "Floor", "insert_after": "xpos_building"},
			{"fieldname": "xpos_apartment", "fieldtype": "Data", "label": "Apartment", "insert_after": "xpos_floor"},
			{"fieldname": "xpos_landmark", "fieldtype": "Data", "label": "Landmark", "insert_after": "xpos_apartment"},
			{"fieldname": "xpos_location", "fieldtype": "Data", "label": "Location on the map", "insert_after": "xpos_landmark"},
		],
		"Delivery Charges": [
			{
				"fieldname": "xpos_zone",
				"fieldtype": "Long Text",
				"label": "Zone (map polygon)",
				"hidden": 1,
				"insert_after": "label",
			},
			{
				"fieldname": "xpos_min_order",
				"fieldtype": "Currency",
				"label": "Minimum order",
				"insert_after": "xpos_zone",
			},
			{
				"fieldname": "xpos_color",
				"fieldtype": "Data",
				"label": "Zone colour",
				"hidden": 1,
				"insert_after": "xpos_min_order",
			},
			{
				"fieldname": "xpos_branch",
				"fieldtype": "Link",
				"options": "Branch",
				"label": "Delivered by branch",
				"insert_after": "xpos_color",
			},
			# The zone's own map picture (drawn here from OpenStreetMap data) for the cashier without internet.
			{"fieldname": "xpos_map_image", "fieldtype": "Attach", "label": "Zone map picture", "hidden": 1, "insert_after": "xpos_branch"},
			{"fieldname": "xpos_map_bounds", "fieldtype": "Data", "label": "Zone map corners", "hidden": 1, "insert_after": "xpos_map_image"},
			{"fieldname": "xpos_map_labels", "fieldtype": "Long Text", "label": "Zone map names", "hidden": 1, "insert_after": "xpos_map_bounds"},
			{"fieldname": "xpos_map_at", "fieldtype": "Datetime", "label": "Zone map made at", "hidden": 1, "insert_after": "xpos_map_labels"},
			{"fieldname": "xpos_map_error", "fieldtype": "Small Text", "label": "Zone map error", "hidden": 1, "insert_after": "xpos_map_at"},
			# Deleted from the zones page but used by old invoices: kept for them, shown nowhere.
			{"fieldname": "xpos_archived", "fieldtype": "Check", "label": "Deleted (kept for old invoices)", "hidden": 1, "insert_after": "xpos_map_error"},
		],
		"Item": _modifier_fields("description")
		+ [
			{
				"fieldname": "xpos_stopped_branches",
				"fieldtype": "Small Text",
				"label": "Stopped in branches",
				"description": "Set from the Stop items screen: the tills of these branches can't sell it.",
				"read_only": 1,
				"insert_after": "disabled",
			},
			{
				"fieldname": "xpos_hide_in_pos",
				"fieldtype": "Check",
				"label": "Hide in POS Item List",
				"insert_after": "xpos_modifier_groups",
				"description": "For items sold only as a modifier choice (e.g. a size upgrade): kept off the POS item grid.",
			},
			{
				# A staff meal that is not sold: made here from its recipe, or bought from outside.
				"fieldname": "xpos_staff_meal",
				"fieldtype": "Select",
				"label": "Staff meal",
				"options": "\nInside\nOutside",
				"insert_after": "xpos_hide_in_pos",
			},
		],
		"Item Group": _modifier_fields("parent_item_group")
		+ [
			{
				# The cashier's category buttons: their order and which ones show.
				"fieldname": "xpos_pos_order",
				"fieldtype": "Int",
				"label": "Order on the cashier",
				"insert_after": "parent_item_group",
			},
			{
				"fieldname": "xpos_pos_hidden",
				"fieldtype": "Check",
				"label": "Hide on the cashier",
				"insert_after": "xpos_pos_order",
			},
		],
	}
	for doctype in ("Sales Invoice", "POS Invoice"):
		if frappe.db.exists("DocType", doctype):
			fields[doctype] = _invoice_fields()
	for doctype in ("Sales Invoice Item", "POS Invoice Item"):
		if frappe.db.exists("DocType", doctype):
			fields[doctype] = _invoice_item_fields()
	return fields


def setup_restaurant():
	if not frappe.db.exists("Role", KITCHEN_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": KITCHEN_ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)
	create_custom_fields(get_custom_fields(), ignore_validate=True, update=True)
	create_custom_fields(get_restaurant_fields(), ignore_validate=True, update=True)
	from xpos.xpos_restaurant.branch_prices import custom_fields as branch_price_fields

	create_custom_fields(branch_price_fields(), ignore_validate=True, update=True)
	setup_manager_role()
	setup_dashboard()

	from xpos.xpos_restaurant.access import setup as setup_access

	setup_access()

	from xpos.xpos_restaurant.device_key import setup as setup_device_key

	setup_device_key()

	from xpos.xpos_restaurant.customer_contact import backfill as backfill_addresses

	backfill_addresses()

	from xpos.xpos_restaurant.payment_methods import setup as setup_payment_methods

	setup_payment_methods()

	from xpos.xpos_restaurant.staff import setup as setup_staff
	from xpos.xpos_restaurant.branches import setup_branches

	setup_staff()
	setup_branches()
	from xpos.xpos_restaurant.branches import free_company_defaults

	free_company_defaults()
	_keep_packing_at_cashier()
	_order_notes_on()
	_freeze_old_payrolls()

	from xpos.xpos_restaurant.owner import setup as setup_owner

	setup_owner()

	from xpos.xpos_restaurant.menu import mark_hidden_items

	mark_hidden_items()

	from xpos.xpos_restaurant.menu import hide_raw_materials

	hide_raw_materials()


MANAGER_ROLE = "Restaurant Manager"
MANAGER_PROFILE_ROLES = (
	MANAGER_ROLE,
	"Item Manager",
	"Sales Master Manager",
	"Purchase Master Manager",
	"Stock Manager",
	"Stock User",
	"Purchase Manager",
	"Purchase User",
	"Accounts Manager",
	"Accounts User",
	"Sales Manager",
	"Sales User",
)


def setup_manager_role():
	"""A "Restaurant Manager" role (opens the Restaurant workspace on login) and a Role Profile that
	bundles it with the ERPNext roles a manager needs, so giving someone the profile is one click."""
	if not frappe.db.exists("Role", MANAGER_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": MANAGER_ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)
	if not frappe.db.exists("Role Profile", MANAGER_ROLE):
		frappe.get_doc(
			{
				"doctype": "Role Profile",
				"role_profile": MANAGER_ROLE,
				"roles": [{"role": r} for r in MANAGER_PROFILE_ROLES if frappe.db.exists("Role", r)],
			}
		).insert(ignore_permissions=True)


def _dashboard_currency():
	"""Money cards in the company's currency (EGP), not the site default (₹ showed up)."""
	company = frappe.defaults.get_global_default("company") or (frappe.get_all("Company", pluck="name") or [None])[0]
	currency = company and frappe.get_cached_value("Company", company, "default_currency")
	if not currency:
		return
	for name in ("Sales Today", "Purchases This Month"):
		if frappe.db.exists("Number Card", name) and frappe.get_meta("Number Card").has_field("currency"):
			frappe.db.set_value("Number Card", name, "currency", currency)
	if frappe.db.exists("Dashboard Chart", "Sales Last 7 Days") and frappe.get_meta("Dashboard Chart").has_field("currency"):
		frappe.db.set_value("Dashboard Chart", "Sales Last 7 Days", "currency", currency)
	if frappe.db.get_single_value("System Settings", "currency") != currency and frappe.get_meta("System Settings").has_field("currency"):
		frappe.db.set_single_value("System Settings", "currency", currency)
	else:
		profile = frappe.get_doc("Role Profile", MANAGER_ROLE)
		have = {row.role for row in profile.roles}
		missing = [r for r in MANAGER_PROFILE_ROLES if r not in have and frappe.db.exists("Role", r)]
		if missing:
			# Not profile.save(): Role Profile queues a locked background job for its users, which
			# would block the next migrate until a worker runs. Add the rows and the users directly.
			for role in missing:
				profile.append("roles", {"role": role})
			profile.update_children()
			for user in frappe.get_all("User", filters={"role_profile_name": MANAGER_ROLE}, pluck="name"):
				frappe.get_doc("User", user).add_roles(*missing)
	grant_manager_permissions()


# Restaurant settings a manager runs day to day (core ERPNext doctypes come from the profile roles).
MANAGER_DOCTYPES = (
	"Item Modifier Group",
	"Kitchen Station",
	"Restaurant Table",
	"Kitchen Order",
	"XPOS WhatsApp Settings",
	"POS Role",
	"Drawer Count",
	# Staff (Frappe HR): shifts, branches, attendance settings and meals.
	"Shift Type",
	"Branch",
	"Staff Settings",
	"Staff Meal",
)


def grant_manager_permissions():
	from frappe.permissions import add_permission, update_permission_property

	# Devices: managers may look, only the owner approves or revokes.
	if frappe.db.exists("DocType", "POS Device"):
		if frappe.db.exists("Custom DocPerm", {"parent": "POS Device", "role": MANAGER_ROLE, "write": 1}):
			frappe.db.delete("Custom DocPerm", {"parent": "POS Device", "role": MANAGER_ROLE})
			frappe.clear_cache(doctype="POS Device")
		if not frappe.db.exists("Custom DocPerm", {"parent": "POS Device", "role": MANAGER_ROLE}):
			add_permission("POS Device", MANAGER_ROLE, 0)

	# The manager screens page in the desk (/desk/xpos-screen/...).
	if frappe.db.exists("Page", "xpos-screen"):
		have = set(frappe.get_all("Has Role", filters={"parent": "xpos-screen", "parenttype": "Page"}, pluck="role"))
		for role in (MANAGER_ROLE, "System Manager", "HR Manager"):
			if role not in have and frappe.db.exists("Role", role):
				frappe.get_doc(
					{"doctype": "Has Role", "parent": "xpos-screen", "parenttype": "Page", "parentfield": "roles", "role": role}
				).db_insert()

	for doctype in MANAGER_DOCTYPES:
		if not frappe.db.exists("DocType", doctype):
			continue
		if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": MANAGER_ROLE, "permlevel": 0}):
			continue
		add_permission(doctype, MANAGER_ROLE, 0)
		is_single = frappe.get_meta(doctype).issingle
		for ptype in ("write",) if is_single else ("write", "create", "report", "export", "print"):
			update_permission_property(doctype, MANAGER_ROLE, 0, ptype, 1)


def get_dashboard_cards() -> list[dict]:
	"""Number cards on the Restaurant workspace (created once, so owners can restyle them)."""
	submitted_today = [
		["Sales Invoice", "docstatus", "=", 1],
		["Sales Invoice", "posting_date", "Timespan", "today"],
	]
	return [
		{
			"name": "Sales Today",
			"label": "Sales Today",
			"document_type": "Sales Invoice",
			"function": "Sum",
			"aggregate_function_based_on": "grand_total",
			"filters_json": frappe.as_json(submitted_today),
			"color": "#16a34a",
		},
		{
			"name": "Orders Today",
			"label": "Orders Today",
			"document_type": "Sales Invoice",
			"function": "Count",
			"filters_json": frappe.as_json(submitted_today),
			"color": "#2563eb",
		},
		{
			"name": "Purchases This Month",
			"label": "Purchases This Month",
			"document_type": "Purchase Invoice",
			"function": "Sum",
			"aggregate_function_based_on": "grand_total",
			"filters_json": frappe.as_json(
				[
					["Purchase Invoice", "docstatus", "=", 1],
					["Purchase Invoice", "posting_date", "Timespan", "this month"],
				]
			),
			"color": "#7c3aed",
		},
		{
			"name": "Open Kitchen Tickets",
			"label": "Open Kitchen Tickets",
			"document_type": "Kitchen Order",
			"function": "Count",
			"filters_json": frappe.as_json([["Kitchen Order", "status", "in", ["New", "Preparing"]]]),
			"color": "#ea580c",
		},
	]


def setup_dashboard():
	for card in get_dashboard_cards():
		if frappe.db.exists("Number Card", card["name"]):
			continue
		doc = frappe.get_doc(
			{
				"doctype": "Number Card",
				"type": "Document Type",
				"is_public": 1,
				"show_percentage_stats": 1,
				"stats_time_interval": "Daily",
				**card,
			}
		)
		doc.flags.name_set = True
		doc.insert(ignore_permissions=True, set_name=card["name"])
	if not frappe.db.exists("Dashboard Chart", "Sales Last 7 Days"):
		frappe.get_doc(
			{
				"doctype": "Dashboard Chart",
				"chart_name": "Sales Last 7 Days",
				"chart_type": "Sum",
				"document_type": "Sales Invoice",
				"based_on": "posting_date",
				"value_based_on": "grand_total",
				"timespan": "Last Week",
				"time_interval": "Daily",
				"timeseries": 1,
				"type": "Bar",
				"color": "#4f46e5",
				"is_public": 1,
				"filters_json": frappe.as_json([["Sales Invoice", "docstatus", "=", 1]]),
			}
		).insert(ignore_permissions=True)
	_dashboard_currency()


def _keep_packing_at_cashier():
	"""Once: a branch that printed its packing copy on the cashier's printer (no packing printer)
	keeps doing so now that it is a switch of its own."""
	if frappe.db.get_default("xpos_packing_at_cashier_kept") or not frappe.get_meta("Branch").has_field("xpos_packing_at_cashier"):
		return
	for b in frappe.get_all("Branch", filters={"xpos_packing_copy": ["in", ["Invoice", "Slip"]]}, fields=["name", "xpos_packing_printer_ip"]):
		if (b.xpos_packing_printer_ip or "").strip():
			continue
		frappe.db.set_value("Branch", b.name, "xpos_packing_at_cashier", 1, update_modified=False)
		from xpos.xpos_restaurant.branches import branch_profiles

		for till in branch_profiles(b.name):
			frappe.db.set_value("POS Profile", till, "xpos_packing_at_cashier", 1)
	frappe.db.set_default("xpos_packing_at_cashier_kept", "1")


def _order_notes_on():
	"""Once: the cashier gets the "note for the order" box (the owner can turn it off per till)."""
	if frappe.db.get_default("xpos_order_notes_on"):
		return
	for till in frappe.get_all("POS Profile", filters={"disabled": 0}, pluck="name"):
		frappe.db.set_value("POS Profile", till, "display_additional_notes", 1)
	frappe.db.set_default("xpos_order_notes_on", "1")


def _freeze_old_payrolls():
	"""Months approved before approved months were kept: kept now (salaries from the rows saved
	at approval, attendance counted once more)."""
	if not frappe.get_meta("Staff Payroll").has_field("xpos_snapshot"):
		return
	import json

	from xpos.api.staff import frozen_payroll_rows
	from xpos.xpos_restaurant import attendance_rules as R

	for p in frappe.get_all("Staff Payroll", filters={"status": "Approved", "xpos_snapshot": ["is", "not set"]}, fields=["name", "month"]):
		try:
			rows = frozen_payroll_rows(p.name) or []
			snap = {"rows": rows, "attendance": {r["employee"]: R.employee_snapshot(r["employee"], p.month) for r in rows}, "at": str(frappe.utils.now_datetime()), "late": 1}
			frappe.db.set_value("Staff Payroll", p.name, "xpos_snapshot", json.dumps(snap, ensure_ascii=False, default=str), update_modified=False)
		except Exception:
			frappe.log_error(title=f"XPOS: keeping approved month {p.month}")
