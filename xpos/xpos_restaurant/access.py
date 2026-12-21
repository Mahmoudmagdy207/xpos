"""Jobs the owner makes (Staff Job): for each part of the restaurant page, none / view / edit, a
few extra powers, and the branches (set on the user like a branch manager's).

A user with a job (User.xpos_job) is checked against it on every simple screen; everyone else
keeps the fixed roles (owner, manager, cashier, kitchen) exactly as before.
"""

import json

import frappe
from frappe import _

JOB_ROLE = "Restaurant Staff"

# (key, label, levels the part offers)
AREAS = [
	("dashboard", "Dashboard", ("none", "view")),
	("pos", "Sell on the cashier", ("none", "edit")),
	("kitchen", "Kitchen screen", ("none", "view")),
	("drawer", "Count the drawer", ("none", "edit")),
	("tables", "Tables", ("none", "view", "edit")),
	("menu", "Menu, prices and modifiers", ("none", "view", "edit")),
	("stop", "Stop items", ("none", "view", "edit")),
	("stock", "Stock", ("none", "view", "edit")),
	("purchases", "Purchases and suppliers", ("none", "view", "edit")),
	("cash", "Expenses and cash", ("none", "view", "edit")),
	("reports", "Sales and profit reports", ("none", "view")),
	("staff", "Staff, attendance and shifts", ("none", "view", "edit")),
	("delivery", "Drivers report", ("none", "view")),
]
AREA_KEYS = {a[0] for a in AREAS}

# Things a branch manager can't do; a job can be given them one by one.
POWERS = [
	("pay_suppliers", "Pay suppliers"),
	("stock_count", "Stock count (change quantities by hand)"),
	("cancel", "Cancel saved documents"),
]
POWER_KEYS = {p[0] for p in POWERS}


def parse(raw) -> dict:
	try:
		data = json.loads(raw) if isinstance(raw, str) else (raw or {})
	except ValueError:
		data = {}
	areas = data.get("areas") or {}
	clean = {}
	for key, _label, levels in AREAS:
		level = areas.get(key) or "none"
		clean[key] = level if level in levels else ("view" if level == "edit" and "view" in levels else "none")
	powers = [p for p in data.get("powers") or [] if p in POWER_KEYS]
	return {"areas": clean, "powers": powers}


def job_of(user: str | None = None) -> dict | None:
	"""The user's job and what it allows, or None for the fixed kinds (owner, manager...)."""
	user = user or frappe.session.user
	if user in ("Administrator", "Guest"):
		return None
	cache = getattr(frappe.local, "xpos_job_cache", None)
	if cache is None:
		cache = frappe.local.xpos_job_cache = {}
	if user in cache:
		return cache[user]
	job = None
	if frappe.get_meta("User").has_field("xpos_job"):
		name = frappe.db.get_value("User", user, "xpos_job")
		if name and frappe.db.exists("Staff Job", name):
			job = {"name": name, **parse(frappe.db.get_value("Staff Job", name, "access"))}
	cache[user] = job
	return job


def level(area: str, user: str | None = None) -> str | None:
	job = job_of(user)
	return None if job is None else job["areas"].get(area, "none")


def require(area: str, write: bool = False, legacy_ok=None, message: str | None = None) -> None:
	"""Stop the call unless the user may use this part (edit for write=True).

	legacy_ok: callable deciding for users without a job (the old role check)."""
	lvl = level(area)
	if lvl is None:
		if legacy_ok is not None and not legacy_ok():
			frappe.throw(message or _("Only a manager can open this screen."), frappe.PermissionError)
		return
	if lvl == "none" or (write and lvl != "edit"):
		frappe.throw(_("Your job doesn't include this.") if lvl == "none" else _("Your job can view this but not change it."), frappe.PermissionError)


def can_edit(area: str, default: bool) -> bool:
	lvl = level(area)
	return default if lvl is None else lvl == "edit"


def has_power(power: str, user: str | None = None) -> bool:
	job = job_of(user)
	return bool(job and power in job["powers"])


def forget() -> None:
	"""Drop the per-request job cache (after a job or a user's job changed)."""
	frappe.local.xpos_job_cache = {}


def is_job_user(user: str | None = None) -> bool:
	return job_of(user) is not None


@frappe.whitelist()
def my_access() -> dict:
	"""What the signed-in user's job allows (the desk hides the rest of the sidebar)."""
	job = job_of()
	return {"job": job["name"], "areas": job["areas"]} if job else {"job": None}


# Lists ERPNext itself reads while the simple screens save (read only; saving goes through the
# screens, which check the job).
READ_DOCTYPES = [
	"Item",
	"Item Group",
	"UOM",
	"Warehouse",
	"Bin",
	"Company",
	"Account",
	"Cost Center",
	"Branch",
	"Supplier",
	"Customer",
	"Price List",
	"Item Price",
	"Mode of Payment",
	"Currency",
	"Fiscal Year",
	"Employee",
	"Shift Type",
	"POS Profile",
]


def setup() -> None:
	if not frappe.db.exists("Role", JOB_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": JOB_ROLE, "desk_access": 1}).insert(ignore_permissions=True)
	from frappe.permissions import add_permission

	for doctype in READ_DOCTYPES:
		if not frappe.db.exists("DocType", doctype):
			continue
		if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": JOB_ROLE, "permlevel": 0}):
			continue
		add_permission(doctype, JOB_ROLE, 0, "read")
