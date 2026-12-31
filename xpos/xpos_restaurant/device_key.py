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
from frappe.utils import cint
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
	"xpos.xpos_restaurant.customer_contact.create_from_till",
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
	"xpos.api.attendance.import_punches",
	# The till uploading what was done on it (shifts, sales made offline). Each call still checks
	# the record itself; before this a shift opened by the admin on a linked till never uploaded.
	"xpos.api.shifts.create_opening_shift",
	"xpos.api.shifts.create_closing_shift",
	"xpos.api.invoices.create_invoice",
	# A customer added on the till without internet (sent before the sales that use it).
	"xpos.xpos_restaurant.customer_contact.create_from_till",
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


# ------------------------------------------------------------------ linking a till

# Linking a computer is an owner decision: System Manager (Administrator) only.
MANAGER_ROLES = {"System Manager"}


@frappe.whitelist(methods=["GET"])
def provision_desktop_key():
	"""A manager signs in on the till; the till gets its own read-only key (one user per computer).

	Nobody copies keys by hand, and each computer can be cut off alone (block it in the Devices
	list, or disable its till user). GET on purpose: the till holds a fresh session cookie but no
	CSRF token, and this changes nothing but the caller's own till user.
	"""
	from xpos.xpos_restaurant.devices import DESKTOP_ID_HEADER, _clean_id, _device

	if not (MANAGER_ROLES & set(frappe.get_roles())):
		frappe.throw(_("Only the admin can link this computer."), frappe.PermissionError)
	raw = (frappe.get_request_header(DESKTOP_ID_HEADER) or "").strip()
	if not raw:
		frappe.throw(_("Open this from the X POS desktop app."), frappe.PermissionError)
	device_id = _clean_id("desk-" + "".join(c for c in raw if c.isalnum())[:64])
	replace = frappe.form_dict.get("replace")
	from xpos.xpos_restaurant.owner import is_owner

	if replace and is_owner():
		_take_over(replace, device_id)
	device = _device(device_id)
	removed = (
		device
		and frappe.get_meta("POS Device").has_field("xpos_archived")
		and cint(frappe.db.get_value("POS Device", {"device_id": device_id}, "xpos_archived"))
	)
	if removed and is_owner() and not replace:
		# A computer removed on the web and set up again comes back as a new device (new code,
		# no branch yet). To bring back its old code and numbers, pick it from the list instead.
		old = frappe.db.get_value("POS Device", {"device_id": device_id}, "name")
		frappe.db.set_value("POS Device", old, "device_id", f"{device_id}~{old}"[:140], update_modified=False)
		frappe.cache.delete_value(f"xpos_device:{device_id}")
		device = None
	if not device and is_owner():
		# A new computer linked by the owner is approved by that.
		frappe.get_doc(
			{
				"doctype": "POS Device",
				"device_id": device_id,
				"device_name": (frappe.get_request_header("X-XPOS-Desktop-Name") or _("Desktop till"))[:140],
				"status": "Approved",
				"approved_by": frappe.session.user,
				"requested_by": frappe.session.user,
				"hardware_id": raw[:140],
				"user_agent": "X POS desktop",
			}
		).insert(ignore_permissions=True)
		frappe.cache.delete_value(f"xpos_device:{device_id}")
		device = _device(device_id)
	if device and device.get("status") == "Pending" and is_owner():
		# The owner is the one linking it: that is the approval.
		frappe.db.set_value("POS Device", {"device_id": device_id}, {"status": "Approved", "approved_by": frappe.session.user})
		frappe.cache.delete_value(f"xpos_device:{device_id}")
		device = _device(device_id)
	if not device or device.get("status") != "Approved":
		frappe.throw(_("This computer is waiting for the owner to approve it (Devices list)."), frappe.PermissionError)

	setup()
	device_name = frappe.db.get_value("POS Device", {"device_id": device_id}, "name") or device_id
	email = f"till-{frappe.scrub(device_name).replace('_', '-')}@kak.local"
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
	else:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": f"Till {device_name}",
				"user_type": "System User",
				"send_welcome_email": 0,
				"enabled": 1,
				"roles": [{"role": DEVICE_ROLE}],
			}
		)
		user.insert(ignore_permissions=True)
	secret = frappe.generate_hash(length=15)
	if not user.api_key:
		user.api_key = frappe.generate_hash(length=15)
	user.api_secret = secret
	user.enabled = 1
	user.save(ignore_permissions=True)
	frappe.db.commit()
	from xpos.api.devices_admin import _code

	code = _code(device_name)
	last = 0
	if code and frappe.get_meta("Sales Invoice").has_field("xpos_receipt_no"):
		for (no,) in frappe.db.sql(
			"SELECT xpos_receipt_no FROM `tabSales Invoice` WHERE xpos_receipt_no LIKE %s", f"{code}-%"
		):
			last = max(last, cint(str(no).rsplit("-", 1)[-1]))
	return {"api_key": user.api_key, "api_secret": secret, "user": email, "code": code, "last_receipt": last}


def _take_over(target: str, device_id: str) -> None:
	"""This computer becomes the device ``target`` (e.g. POS02 on a new or reinstalled computer):
	same code, branch and till user. A record the computer made for itself is dropped."""
	if not frappe.db.exists("POS Device", target):
		frappe.throw(_("Device {0} not found").format(target))
	own = frappe.db.get_value("POS Device", {"device_id": device_id}, "name")
	if own and own != target:
		frappe.delete_doc("POS Device", own, ignore_permissions=True, force=True)
	updates = {"device_id": device_id, "status": "Approved", "approved_by": frappe.session.user}
	if frappe.get_meta("POS Device").has_field("xpos_archived"):
		updates["xpos_archived"] = 0
	frappe.db.set_value("POS Device", target, updates)
	frappe.cache.delete_value(f"xpos_device:{device_id}")
	# Its old number in the branch may have gone to another computer meanwhile.
	t = frappe.db.get_value("POS Device", target, ["xpos_branch", "xpos_pos_no"], as_dict=True) or {}
	if t.get("xpos_branch") and t.get("xpos_pos_no"):
		clash = frappe.db.exists(
			"POS Device",
			{"xpos_branch": t["xpos_branch"], "xpos_pos_no": t["xpos_pos_no"], "name": ["!=", target], "xpos_archived": 0},
		)
		if clash:
			from xpos.xpos_restaurant.devices import _next_pos_no

			frappe.db.set_value("POS Device", target, "xpos_pos_no", _next_pos_no(t["xpos_branch"], skip=target))


@frappe.whitelist()
def desktop_link_choices() -> list[dict]:
	"""Computers this one can be linked as (shown after the admin signs in on the till)."""
	from xpos.api.devices_admin import _code
	from xpos.xpos_restaurant.devices import DESKTOP_ID_HEADER, _clean_id
	from xpos.xpos_restaurant.owner import is_owner

	if not is_owner():
		return []
	raw = (frappe.get_request_header(DESKTOP_ID_HEADER) or "").strip()
	mine = _clean_id("desk-" + "".join(c for c in raw if c.isalnum())[:64]) if raw else ""
	rows = frappe.get_all(
		"POS Device",
		filters={"device_id": ["like", "desk-%"]},
		fields=["name", "device_name", "device_id", "xpos_branch", "last_seen", "status"]
		+ (["xpos_archived"] if frappe.get_meta("POS Device").has_field("xpos_archived") else []),
		order_by="name asc",
		ignore_permissions=True,
	)
	return [
		{
			"name": r.name,
			"code": _code(r.name),
			"device_name": r.device_name,
			"branch": r.xpos_branch or "",
			"last_seen": str(r.last_seen or ""),
			"removed": cint(r.get("xpos_archived")),
			"this": r.device_id == mine,
		}
		for r in rows
	]
