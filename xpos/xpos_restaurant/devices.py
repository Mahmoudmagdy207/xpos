# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Approved devices and opening hours for cashiers.

A POS Profile can require that its cashiers work only from devices a manager approved, and only
within the restaurant's opening hours. A device is a browser or tablet identified by a random id it
keeps (cookie + local storage). Until a manager approves it, a cashier signed in on it can't reach
anything: the POS shows a screen to ask for approval, or for a manager to approve on the spot.

Managers (System Manager, Restaurant Manager) and the desktop app (API key per device) are not
restricted. Nothing changes for a profile that does not turn the setting on.
"""

import secrets

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, get_datetime, get_time, now_datetime

DEVICE_COOKIE = "xpos_device"
HARDWARE_HEADER = "X-XPOS-Hardware-ID"
# The Android app sets this cookie itself (a WebView cannot add a header to every request).
HARDWARE_COOKIE = "xpos_hw"
EXEMPT_ROLES = {"System Manager", "Restaurant Manager"}
# Only the owner approves or revokes devices.
APPROVER_ROLES = {"System Manager"}
COOKIE_MAX_AGE = 10 * 365 * 24 * 3600

# What an unapproved device may still call: signing in and out, asking for approval, the language
# switch and the bare minimum the POS shell needs to show the approval screen.
# The calls that sell on the POS (a job's other calls aren't held to the device / hours rules).
POS_METHODS = (
	"xpos.x_pos.",
	"xpos.api.invoices",
	"xpos.api.shifts",
	"xpos.api.items",
	"xpos.api.payments",
	"xpos.api.tender",
	"xpos.api.customers",
	"xpos.api.customer_credit",
	"xpos.api.gift_cards",
	"xpos.api.cash_movements",
	"xpos.api.sales_orders",
	"xpos.api.offers.",
	"xpos.api.profiles",
	"xpos.api.bundles",
	"xpos.api.price_check",
	"xpos.api.pricing_rules",
	"xpos.api.exchange",
	"xpos.api.taxes",
	"xpos.api.staff_meals",
	"xpos.api.sync",
	"xpos.api.restaurant.",
)

# Restaurant-page screens that call a POS module (counting the drawer from the desk).
DESK_METHODS = {"xpos.api.restaurant.count_drawer", "xpos.api.restaurant.get_drawer_count_shifts"}

ALLOWED_METHODS = {
	"login",
	"logout",
	"frappe.auth.get_logged_user",
	"frappe.www.login.login_via_token",
	"xpos.xpos_restaurant.devices.device_status",
	"xpos.xpos_restaurant.devices.request_device_approval",
	"xpos.xpos_restaurant.devices.approve_device_with_manager",
	"xpos.api.restaurant.set_language",
	"ping",
}


class XPosDeviceNotApproved(frappe.PermissionError):
	pass


class XPosOutsideOpeningHours(frappe.PermissionError):
	pass


def _rules_for(user: str) -> dict | None:
	"""The strictest rules among the POS Profiles this user works on, or None if unrestricted."""
	key = f"xpos_device_rules:{user}"
	cached = frappe.cache.get_value(key)
	if cached is not None:
		return cached or None

	rules: dict = {}
	if user not in ("Guest", "Administrator") and not (EXEMPT_ROLES & set(frappe.get_roles(user))):
		meta = frappe.get_meta("POS Profile")
		if meta.has_field("xpos_require_approved_device"):
			profiles = frappe.get_all(
				"POS Profile User",
				filters={"user": user, "parenttype": "POS Profile"},
				pluck="parent",
				ignore_permissions=True,
			)
			for row in frappe.get_all(
				"POS Profile",
				filters={"name": ["in", profiles or [""]], "disabled": 0},
				fields=["xpos_require_approved_device", "xpos_open_from", "xpos_open_to"],
				ignore_permissions=True,
			):
				if cint(row.xpos_require_approved_device):
					rules["device"] = True
				if row.xpos_open_from and row.xpos_open_to:
					rules["hours"] = (str(row.xpos_open_from), str(row.xpos_open_to))
		from xpos.xpos_restaurant.access import has_power

		if has_power("any_device", user):
			rules.pop("device", None)  # the owner let this job sell from any browser
	frappe.cache.set_value(key, rules, expires_in_sec=60)
	return rules or None


def clear_rules_cache(doc=None, method=None):
	frappe.cache.delete_keys("xpos_device_rules:")


def within_hours(open_from: str, open_to: str, now=None) -> bool:
	"""Opening hours that may run past midnight (e.g. 10:00 to 03:00)."""
	now = (now or now_datetime()).time()
	start, end = get_time(open_from), get_time(open_to)
	if start <= end:
		return start <= now <= end
	return now >= start or now <= end


def _hardware_id() -> str:
	"""The installed app's hardware id: a header (desktop app) or a cookie set by the Android app."""
	value = _header(HARDWARE_HEADER)
	if not value and getattr(frappe, "request", None):
		value = frappe.request.cookies.get(HARDWARE_COOKIE) or ""
	return value.strip()[:140]


def _request_method() -> str | None:
	path = frappe.request.path if getattr(frappe, "request", None) else ""
	if path.startswith("/api/method/"):
		return path[len("/api/method/") :].strip("/")
	return None


def _device(device_id: str | None) -> dict | None:
	if not device_id:
		return None
	key = f"xpos_device:{device_id}"
	cached = frappe.cache.get_value(key)
	if cached is None:
		cached = (
			frappe.db.get_value(
				"POS Device", {"device_id": device_id}, ["name", "status", "last_seen", "hardware_id"], as_dict=True
			)
			or {}
		)
		frappe.cache.set_value(key, cached, expires_in_sec=300)
	return cached or None


def enforce(*args, **kwargs):
	"""before_request: keep restricted cashiers to approved devices and opening hours."""
	try:
		user = frappe.session.user
	except Exception:
		return
	if not user or user == "Guest" or not getattr(frappe, "request", None):
		return
	path = frappe.request.path or ""
	if path.startswith(("/assets", "/files", "/socket.io", "/api/method/ping")):
		return
	if _header("Authorization"):
		return  # desktop app / integrations: authenticated per device by API key
	rules = _rules_for(user)
	if not rules:
		return
	method = _request_method()
	if method in ALLOWED_METHODS:
		return
	is_api = path.startswith("/api/")
	# The POS page itself must load to show the approval screen; the desk does not.
	if not is_api and not path.startswith(("/desk", "/app")):
		return
	# Someone in a job the owner made works on the restaurant page from anywhere; only selling
	# (the POS calls) keeps the device and hours rules.
	from xpos.xpos_restaurant.access import job_of

	if job_of(user) and (not is_api or method in DESK_METHODS or not (method or "").startswith(POS_METHODS)):
		return

	if rules.get("hours") and not within_hours(*rules["hours"]):
		raise XPosOutsideOpeningHours(
			_("The POS is closed now. Cashiers can sign in from {0} to {1}.").format(
				*(get_time(t).strftime("%H:%M") for t in rules["hours"])
			)
		)

	if rules.get("device"):
		device_id = frappe.request.cookies.get(DEVICE_COOKIE)
		device = _device(device_id)
		if not device or device.get("status") != "Approved":
			raise XPosDeviceNotApproved(_("This device is not approved for the POS. Ask the owner to approve it."))
		# A device approved from the installed app is also tied to its hardware id: the same
		# cookie on another machine is refused.
		if device.get("hardware_id") and device.get("hardware_id") != _hardware_id():
			raise XPosDeviceNotApproved(_("This device does not match the approved one. Ask the owner to approve it."))
		_touch(device, device_id, user)


def _touch(device: dict, device_id: str, user: str):
	"""Record who used the device, at most every ten minutes."""
	last = device.get("last_seen")
	if last and (now_datetime() - get_datetime(last)).total_seconds() < 600:
		return
	frappe.db.set_value(
		"POS Device",
		device["name"],
		{"last_seen": now_datetime(), "last_user": user, "ip_address": getattr(frappe.local, "request_ip", None)},
		update_modified=False,
	)
	device["last_seen"] = str(now_datetime())
	frappe.cache.set_value(f"xpos_device:{device_id}", device, expires_in_sec=300)


def _header(name: str) -> str:
	return (frappe.get_request_header(name) or "") if getattr(frappe.local, "request", None) else ""


def _clean_id(device_id: str) -> str:
	device_id = (device_id or "").strip()
	if not (16 <= len(device_id) <= 80) or not all(c.isalnum() or c == "-" for c in device_id):
		frappe.throw(_("Invalid device id"))
	return device_id


def _cookie_id() -> str | None:
	request = getattr(frappe.local, "request", None)
	value = request.cookies.get(DEVICE_COOKIE) if request else None
	try:
		return _clean_id(value) if value else None
	except frappe.ValidationError:
		return None


def _issue_id() -> str:
	"""This browser's device id: kept if it has one, otherwise a new random one. Stored in an
	httpOnly cookie the page's scripts can't read, so it can't simply be copied from the page."""
	device_id = _cookie_id() or secrets.token_urlsafe(24).replace("_", "-")
	cookie_manager = getattr(frappe.local, "cookie_manager", None)
	if cookie_manager:
		cookie_manager.set_cookie(DEVICE_COOKIE, device_id, max_age=COOKIE_MAX_AGE, httponly=True)
	return device_id


@frappe.whitelist()
def device_status(device_id: str | None = None) -> dict:
	"""Whether this device may open the POS for the signed-in user, and why not."""
	rules = _rules_for(frappe.session.user) or {}
	device_id = _cookie_id() or (device_id and _clean_id(device_id))
	device = _device(device_id) if device_id else None
	return {
		"required": bool(rules.get("device")),
		"status": (device or {}).get("status") or "New",
		"hours": rules.get("hours"),
		"open_now": within_hours(*rules["hours"]) if rules.get("hours") else True,
	}


def _upsert(device_id: str, device_name: str | None, status: str | None = None, approved_by=None) -> dict:
	hardware_id = _hardware_id()
	name = frappe.db.get_value("POS Device", {"device_id": device_id})
	if name:
		doc = frappe.get_doc("POS Device", name)
		if device_name:
			doc.device_name = device_name[:140]
	else:
		doc = frappe.get_doc(
			{
				"doctype": "POS Device",
				"device_id": device_id,
				"device_name": (device_name or _("Unnamed device"))[:140],
				"status": "Pending",
				"requested_by": frappe.session.user,
				"requested_at": now_datetime(),
				"user_agent": _header("User-Agent")[:500],
				"hardware_id": hardware_id or None,
				"ip_address": getattr(frappe.local, "request_ip", None),
			}
		)
	if status and doc.status != "Blocked":
		doc.status = status
		if status == "Approved":
			doc.approved_by = approved_by
			doc.approved_at = now_datetime()
	doc.flags.ignore_permissions = True
	doc.save() if not doc.is_new() else doc.insert()
	frappe.cache.delete_value(f"xpos_device:{device_id}")
	return {"status": doc.status, "name": doc.name}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=300)
def request_device_approval(device_name: str | None = None, device_id: str | None = None) -> dict:
	"""Register this device as waiting for the owner's approval."""
	return _upsert(_issue_id(), device_name)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=300)
def approve_device_with_manager(
	manager: str, password: str, device_name: str | None = None, device_id: str | None = None
) -> dict:
	"""The owner approves this device on the spot with their own login; the cashier stays signed in."""
	from frappe.utils.password import check_password

	from xpos.api.restaurant import _manager_user

	device_id = _issue_id()
	manager_user = _manager_user(manager)
	try:
		if not manager_user or not frappe.db.get_value("User", manager_user, "enabled"):
			raise frappe.AuthenticationError
		check_password(manager_user, password)
	except frappe.AuthenticationError:
		# Not an AuthenticationError: that answers 401 and signs the cashier out.
		frappe.throw(_("Wrong manager login or password."), frappe.ValidationError)
	if manager_user != "Administrator" and not (APPROVER_ROLES & set(frappe.get_roles(manager_user))):
		frappe.throw(_("Only the owner (System Manager) can approve a device."), frappe.ValidationError)
	if frappe.db.get_value("POS Device", {"device_id": device_id}, "status") == "Blocked":
		frappe.throw(_("This device is blocked. Unblock it from the Devices list first."))
	return _upsert(device_id, device_name, "Approved", manager_user)


# --------------------------------------------------------------------- desktop tills (API key)

DESKTOP_ID_HEADER = "X-XPOS-Desktop-ID"
DESKTOP_NAME_HEADER = "X-XPOS-Desktop-Name"


def desktop_branch() -> str | None:
	"""The branch the owner set for the desktop till making this request (None if not a desktop or unset)."""
	raw = _header(DESKTOP_ID_HEADER)
	if not raw:
		return None
	device_id = _clean_id("desk-" + "".join(c for c in raw if c.isalnum())[:64])
	return frappe.db.get_value("POS Device", {"device_id": device_id}, "xpos_branch") or None


def desktop_code() -> str:
	"""The code of the desktop till making this request (BR01-POS02), printed before its offline
	receipt numbers so two tills never print the same number."""
	raw = _header(DESKTOP_ID_HEADER)
	if not raw:
		return ""
	device_id = _clean_id("desk-" + "".join(c for c in raw if c.isalnum())[:64])
	name = frappe.db.get_value("POS Device", {"device_id": device_id}, "name") or ""
	return device_code(name)


def branch_code(branch: str | None) -> str:
	"""BR01, BR02... in the order the branches were made (kept once given; the owner may change it)."""
	if not branch or not frappe.get_meta("Branch").has_field("xpos_code"):
		return ""
	code = frappe.db.get_value("Branch", branch, "xpos_code")
	if code:
		return code
	taken = set(frappe.get_all("Branch", filters={"xpos_code": ["is", "set"]}, pluck="xpos_code"))
	order = frappe.get_all("Branch", order_by="creation asc", pluck="name")
	n = (order.index(branch) + 1) if branch in order else len(order) + 1
	while f"BR{n:02d}" in taken:
		n += 1
	code = f"BR{n:02d}"
	frappe.db.set_value("Branch", branch, "xpos_code", code, update_modified=False)
	return code


def _next_pos_no(branch: str, skip: str | None = None) -> int:
	filters = {"xpos_branch": branch, "name": ["!=", skip or ""]}
	if frappe.get_meta("POS Device").has_field("xpos_archived"):
		filters["xpos_archived"] = 0  # a removed computer frees its number
	used = frappe.get_all("POS Device", filters=filters, pluck="xpos_pos_no")
	n = 1
	while n in {int(u or 0) for u in used}:
		n += 1
	return n


def device_code(name: str | None) -> str:
	"""BR01-POS01 for a computer tied to a branch (numbered inside the branch); POS01 (from the
	record's number) until it has a branch."""
	if not name:
		return ""
	meta = frappe.get_meta("POS Device")
	if meta.has_field("xpos_branch") and meta.has_field("xpos_pos_no"):
		d = frappe.db.get_value("POS Device", name, ["xpos_branch", "xpos_pos_no"], as_dict=True) or {}
		if d.get("xpos_branch"):
			no = int(d.get("xpos_pos_no") or 0)
			if not no:
				no = _next_pos_no(d["xpos_branch"], skip=name)
				frappe.db.set_value("POS Device", name, "xpos_pos_no", no, update_modified=False)
			prefix = branch_code(d["xpos_branch"])
			return f"{prefix}-POS{no:02d}" if prefix else f"POS{no:02d}"
	digits = "".join(c for c in name if c.isdigit()).lstrip("0")
	return f"POS{int(digits):02d}" if digits else ""


def enforce_desktop():
	"""auth hook: a desktop till (API key + machine fingerprint) works only while its POS Device
	is Approved. A new machine registers itself as Pending; the owner approves or blocks it from
	the Devices list on the web."""
	raw = _header(DESKTOP_ID_HEADER)
	if not raw or not _header("Authorization"):
		return
	path = getattr(frappe.request, "path", "") or ""
	if path.startswith("/api/method/ping"):
		return
	device_id = _clean_id("desk-" + "".join(c for c in raw if c.isalnum())[:64])
	device = _device(device_id)
	if not device:
		frappe.get_doc(
			{
				"doctype": "POS Device",
				"device_id": device_id,
				"device_name": (_header(DESKTOP_NAME_HEADER) or _("Desktop till"))[:140],
				"status": "Pending",
				"requested_by": frappe.session.user,
				"requested_at": now_datetime(),
				"hardware_id": raw[:140],
				"user_agent": "X POS desktop",
				"ip_address": getattr(frappe.local, "request_ip", None),
			}
		).insert(ignore_permissions=True)
		frappe.db.commit()
		raise XPosDeviceNotApproved(_("This computer is waiting for the owner to approve it (Devices list)."))
	if device.get("status") != "Approved":
		raise XPosDeviceNotApproved(
			_("This computer is blocked. Ask the owner to approve it from the Devices list.")
			if device.get("status") == "Blocked"
			else _("This computer is waiting for the owner to approve it (Devices list).")
		)
	_touch(device, device_id, _header("X-XPOS-Acting-User") or frappe.session.user)
	# A kitchen / packing screen never sells, whoever signs in on it.
	if _screen_kind(device_id) and (_request_method() or "").startswith(SCREEN_BLOCKED):
		raise frappe.PermissionError(_("This computer is a kitchen screen: it can't sell."))


# What a computer made a kitchen / packing screen may not do.
SCREEN_BLOCKED = (
	"xpos.api.invoices",
	"xpos.api.shifts",
	"xpos.api.payments",
	"xpos.api.tender",
	"xpos.api.sales_orders",
	"xpos.api.cash_movements",
	"xpos.api.gift_cards",
	"xpos.api.customer_credit",
	"xpos.api.staff_meals",
	"xpos.api.exchange",
)


def _screen_kind(device_id: str) -> str:
	if not frappe.get_meta("POS Device").has_field("xpos_screen_kind"):
		return ""
	key = f"xpos_screen_kind:{device_id}"
	kind = frappe.cache.get_value(key)
	if kind is None:
		kind = frappe.db.get_value("POS Device", {"device_id": device_id}, "xpos_screen_kind") or ""
		frappe.cache.set_value(key, kind, expires_in_sec=120)
	return kind


def device_list_condition(user=None, doctype=None) -> str:
	"""Deleted computers (kept only so they can be brought back) stay out of the desk lists."""
	return "ifnull(`tabPOS Device`.`xpos_archived`, 0) = 0"
