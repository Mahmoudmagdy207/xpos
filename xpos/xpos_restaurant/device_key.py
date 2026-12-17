# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""A safe API key for the desktop tills.

The tills used to sync with an Administrator key: whoever copied it from a till owned the whole
site. Now a till uses the key of a small "device" user with the XPOS Device role:

* it can only READ the master data a till needs (items, prices, customers, profile, ...);
* anything it writes runs as the cashier signed in on the till (acting user), with the cashier's
  own permissions;
* every request must come from a computer the owner approved (POS Device list);
* any other call with the key (desk pages, writes, other methods) is refused.
"""

import frappe
from frappe import _

DEVICE_ROLE = "XPOS Device"
DEVICE_USER = "kak-desktop@kak.local"

# What a till pulls (electron/sync/syncConfig.ts). Read only.
READ_DOCTYPES = [
	"Account", "Bin", "Brand", "Company", "Cost Center", "Country", "Currency Exchange", "Currency",
	"Customer", "Customer Group", "Territory", "Industry Type", "Item Group", "Item Price", "Item",
	"Item Tax Template", "Mode of Payment", "POS Profile", "Price List", "Pricing Rule",
	"Sales Taxes and Charges Template", "Supplier", "UOM", "Warehouse", "POS Opening Shift",
	"POS Closing Shift", "Sales Invoice", "POS Invoice", "Purchase Order", "Kitchen Station",
	"Restaurant Table", "Item Modifier Group", "POS Device",
]

# Methods the key may call itself (pull, login check, boot). Writes go through the acting user.
ALLOWED_METHOD_PREFIXES = (
	"xpos.api.",
	"xpos.x_pos.api.",
	"frappe.client.get_list",
	"frappe.client.get_count",
	"frappe.client.get_value",
	"frappe.client.get",
	"frappe.auth.get_logged_user",
	"frappe.ping",
	"frappe.desk.reportview.get",
	"frappe.desk.reportview.get_count",
)


# Read-only calls the till makes before a cashier signs in (boot, login list, receipt layout).
KEY_ONLY_METHODS = {
	"xpos.api.settings.get_desktop_boot",
	"xpos.api.auth.get_pos_users",
	"xpos.api.print_formats.get_receipt_context",
	"xpos.api.restaurant.get_printer_settings",
	"xpos.api.restaurant.get_receipt_design",
	"xpos.api.sync.get_item_prices",
	"xpos.api.sync.get_child_table_data",
	"frappe.auth.get_logged_user",
	"frappe.ping",
}


def setup():
	"""Role, read permissions and the device user (no key: the owner generates it on the user page)."""
	if not frappe.db.exists("Role", DEVICE_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": DEVICE_ROLE, "desk_access": 0}).insert(
			ignore_permissions=True
		)
	from frappe.permissions import add_permission

	for doctype in READ_DOCTYPES:
		if not frappe.db.exists("DocType", doctype):
			continue
		if not frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": DEVICE_ROLE, "permlevel": 0}):
			add_permission(doctype, DEVICE_ROLE, 0)  # read + report only
	if not frappe.db.exists("User", DEVICE_USER):
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": DEVICE_USER,
				"first_name": "KAK Desktop",
				"user_type": "System User",
				"send_welcome_email": 0,
				"enabled": 1,
			}
		)
		user.append("roles", {"role": DEVICE_ROLE})
		user.insert(ignore_permissions=True)


def is_device_key_user(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user in (None, "", "Guest", "Administrator"):
		return False
	roles = frappe.get_roles(user)
	return DEVICE_ROLE in roles and "System Manager" not in roles


def guard():
	"""auth hook: keep the device key to what a till does."""
	if not is_device_key_user():
		return
	request = frappe.request
	path = (getattr(request, "path", "") or "").rstrip("/")
	method = (getattr(request, "method", "GET") or "GET").upper()
	if not frappe.get_request_header("X-XPOS-Desktop-ID"):
		raise frappe.PermissionError(_("This key only works from an approved X POS desktop."))
	if path.startswith("/api/resource/") and method == "GET":
		return
	if path.startswith("/api/method/"):
		cmd = path[len("/api/method/") :]
		if cmd == "login":
			return
		# Reads with the key itself; anything else must run as the signed-in cashier.
		if cmd.startswith(ALLOWED_METHOD_PREFIXES) and (
			method == "GET" or cmd in KEY_ONLY_METHODS or frappe.get_request_header("X-XPOS-Acting-User")
		):
			return
	raise frappe.PermissionError(_("Not allowed for the desktop key."))
