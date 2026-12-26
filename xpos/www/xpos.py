import frappe
from frappe.sessions import get, get_csrf_token

from xpos.constants import RTL_LANGUAGES


EMBED_SCREENS = ("staff", "delivery-zones", "receipt-design", "drivers-report", "drawer-count", "attendance-place", "branches", "dashboard", "min-stock", "stop-items", "stock", "menu", "purchases", "cash", "sales-reports", "admin-settings", "staff-setup", "other-settings", "offers", "shift-reports", "order-returns")


def _manager_kept_out() -> bool:
	"""A manager (not the owner) uses the desk on the web; the POS is for cashiers. The manager
	screens open inside the desk (?embed=1); the kitchen screen stays open."""
	user = frappe.session.user
	if user in ("Guest", "Administrator"):
		return False
	roles = set(frappe.get_roles(user))
	desk_person = "Restaurant Manager" in roles or ("Restaurant Staff" in roles and "Sales User" not in roles)
	if not desk_person or "System Manager" in roles:
		return False
	ua = frappe.get_request_header("User-Agent") or ""
	if "XPOS-Android" in ua:
		return False
	path = (frappe.request.path or "").rstrip("/")
	screen = path.split("/xpos/", 1)[1].split("/")[0] if "/xpos/" in path else ""
	if screen in ("kitchen", "packing"):
		return False
	return not (screen in EMBED_SCREENS and frappe.form_dict.get("embed") == "1")


def get_context(context):
	if _manager_kept_out():
		frappe.local.flags.redirect_location = "/desk/restaurant"
		raise frappe.Redirect
	context.boot = get()
	# get_csrf_token() saves the token on the session. A token generated here and not saved passes
	# only until something else (the desk in another tab) creates the session's real token; after
	# that every POST from this page fails with CSRFTokenError.
	context.csrf_token = get_csrf_token() if frappe.session.user != "Guest" else ""
	context.app_name = "X POS"
	context.lang = frappe.local.lang
	context.layout_direction = "rtl" if frappe.local.lang in RTL_LANGUAGES else "ltr"
