"""Temporary helper for trying the cashier without internet: turning the test mode on asks the
owner's (or a system manager's) password. To be removed before launch."""

import frappe
from frappe import _
from frappe.utils.password import check_password


@frappe.whitelist(methods=["POST"])
def check_admin(usr: str, pwd: str) -> dict:
	from xpos.xpos_restaurant.owner import is_owner

	user = (
		frappe.db.get_value("User", {"name": usr}, "name")
		or frappe.db.get_value("User", {"email": usr}, "name")
		or frappe.db.get_value("User", {"username": usr}, "name")
	)
	try:
		if not user:
			raise frappe.AuthenticationError
		check_password(user, pwd)
	except frappe.AuthenticationError:
		frappe.throw(_("Wrong user or password."), frappe.AuthenticationError)
	if not is_owner(user):
		frappe.throw(_("Only the owner can turn this on."), frappe.PermissionError)
	return {"ok": True, "user": user}


@frappe.whitelist(methods=["POST"])
def may_start() -> dict:
	"""The one signed in on the till is the owner: the test modes start without his password again."""
	from xpos.xpos_restaurant.cashier_rules import actor
	from xpos.xpos_restaurant.owner import is_owner

	return {"ok": bool(is_owner(actor()))}
