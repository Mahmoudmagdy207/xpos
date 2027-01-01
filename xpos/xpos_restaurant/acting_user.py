# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Let the desktop till act as the cashier who is signed in on it.

The till talks to the server with its API key (a System Manager). When it sends
``X-XPOS-Acting-User``, the request runs as that cashier or kitchen user instead,
so shift closing, permissions and limits behave exactly as on the web POS. Only a
System Manager key may do this, and only for enabled POS or kitchen users, so it
never grants more than the key already has.
"""

import frappe

from xpos.xpos_restaurant.home import KITCHEN_ROLE, is_pos_user

HEADER = "X-XPOS-Acting-User"


def apply():
	acting = (frappe.get_request_header(HEADER) or "").strip()
	if not acting:
		return
	if not (frappe.get_request_header("Authorization") or "").lower().startswith("token "):
		return
	caller = frappe.session.user
	caller_roles = frappe.get_roles(caller) if caller not in ("", "Guest") else []
	# The till's key: a System Manager (old setups) or the read-only XPOS Device user.
	if caller in ("", "Guest", acting) or not ({"System Manager", "XPOS Device"} & set(caller_roles)):
		return
	if not frappe.db.get_value("User", acting, "enabled"):
		return
	# The owner has no till rows (Users settings takes them off) and works on any till.
	if not (is_pos_user(acting) or {KITCHEN_ROLE, "Restaurant Owner"} & set(frappe.get_roles(acting))):
		return
	# set_user() starts a fresh request context; keep the call's arguments.
	form_dict = frappe.local.form_dict
	frappe.set_user(acting)
	frappe.local.form_dict = form_dict
	# Messages in the language the till is showing (sent by the till), else the shop's language,
	# whatever the cashier's own desk language is.
	lang = (frappe.get_request_header("X-XPOS-Lang") or "").strip().lower()[:10]
	if not lang or not frappe.db.exists("Language", lang):
		lang = frappe.db.get_single_value("System Settings", "language")
	if lang:
		frappe.local.lang = lang
	# The till's own key user: sales it created before acting as the cashier still match retries.
	frappe.flags.xpos_till_caller = caller
