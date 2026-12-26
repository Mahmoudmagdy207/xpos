"""Jobs the owner makes (Staff Job): for each part of the restaurant page, none / view / edit, a
few extra powers, and the branches (set on the user like a branch manager's).

A user with a job (User.xpos_job) is checked against it on every simple screen; everyone else
keeps the fixed roles (owner, manager, cashier, kitchen) exactly as before.
"""

import json

import frappe
from frappe import _

JOB_ROLE = "Restaurant Staff"

V = ("none", "view")
E = ("none", "edit")
VE = ("none", "view", "edit")

# Parts of the restaurant page a job can be given: (key, label, levels, section).
PARTS = [
	("dashboard", "Dashboard", V, "Selling"),
	("pos", "Sell on the cashier", E, "Selling"),
	("all_invoices", "Sees all invoices on the cashier", V, "Selling"),
	("kitchen", "Kitchen screen", V, "Selling"),
	("packing", "Packing screen (gathering orders)", V, "Selling"),
	("drawer", "Count the drawer", E, "Selling"),
	("tables", "Tables", VE, "Selling"),
	("delivery", "Drivers report", V, "Selling"),
	("active_orders_edit", "Approve lowering / deleting an active order (on the cashier)", E, "Selling"),
	("discount", "Give or approve a discount (on the cashier)", E, "Selling"),
	("service_remove", "Remove the dine-in service charge (or approve it)", E, "Selling"),
	("order_return", "Return an order (cashier and the web)", E, "Selling"),
	("order_free", "Make an order free (the customer had a complaint)", E, "Selling"),
	("menu_items", "Menu items (names, groups, pictures, on/off)", VE, "Menu"),
	("menu_prices", "Prices (and branch prices)", E, "Menu"),
	("menu_recipes", "Recipes", VE, "Menu"),
	("menu_modifiers", "Modifiers", VE, "Menu"),
	("offers", "Offers", VE, "Menu"),
	("stop", "Stop items", VE, "Menu"),
	("stock_balance", "Stock balance and movements", V, "Stock"),
	("stock_receive", "Receive stock", E, "Stock"),
	("stock_transfer", "Transfer between branches", E, "Stock"),
	("stock_waste", "Waste", E, "Stock"),
	("stock_count", "Stock count (change quantities by hand)", E, "Stock"),
	("min_stock", "Minimum stock", VE, "Stock"),
	("purchase_invoices", "Supplier invoices", VE, "Purchases"),
	("suppliers", "Suppliers", VE, "Purchases"),
	("supplier_pay", "Pay suppliers", E, "Purchases"),
	("supplier_statement", "Supplier statement", V, "Purchases"),
	("expenses", "Expenses", VE, "Expenses and cash"),
	("cash_book", "Cash book", V, "Expenses and cash"),
	("closings", "Shift closings and drawer counts", V, "Expenses and cash"),
	("staff_info", "Employees", VE, "Staff"),
	("attendance", "Attendance, punches and overtime", VE, "Staff"),
	("requests", "Advances and leave (ask)", VE, "Staff"),
	("requests_approve", "Approve advances and leave", E, "Staff"),
	("staff_cash", "Approve an advance / a bonus paid from the cashier drawer", E, "Staff"),
	("attendance_edit", "Add or delete punches by hand", E, "Staff"),
	("overtime_approve", "Approve overtime and early arrival", E, "Staff"),
	("salaries", "See salaries and hourly rates", V, "Staff"),
	("fingerprint", "Fingerprint devices page", VE, "Staff"),
	("payroll", "Month and salaries", VE, "Staff"),
	("shifts", "Shifts and staff meals", VE, "Staff"),
	("staff_reports", "Staff reports", V, "Staff"),
	("sales_reports", "Sales reports", V, "Reports"),
	("shift_reports", "Shift reports", V, "Reports"),
	("kitchen_report", "Kitchen times report", V, "Reports"),
	("costs", "Costs and profit (item cost, stock value, profit)", V, "Reports"),
]
# The owner picks none / view / edit for every part (view on an approval: sees it, can't do it).
PARTS = [(k, label, VE, section) for k, label, _levels, section in PARTS]
PART_KEYS = {p[0] for p in PARTS}
LEVELS = {p[0]: p[2] for p in PARTS}

# The older, bigger parts (jobs saved before, and checks that ask for a whole section).
SECTION_PARTS = {
	"menu": ["menu_items", "menu_prices", "menu_recipes", "menu_modifiers", "offers"],
	"stock": ["stock_balance", "stock_receive", "stock_transfer", "stock_waste", "min_stock"],
	"purchases": ["purchase_invoices", "suppliers", "supplier_statement"],
	"cash": ["expenses", "cash_book", "closings"],
	"reports": ["sales_reports", "shift_reports", "kitchen_report", "costs"],
	"staff": ["staff_info", "attendance", "requests", "requests_approve", "payroll", "shifts", "staff_reports"],
}

# Extra powers a branch manager doesn't have.
POWERS = [
	("cancel", "Cancel saved documents"),
	("any_device", "Sell from any device or browser (no device approval)"),
]
POWER_KEYS = {p[0] for p in POWERS}

# Money limits: above them the action waits for the owner's approval (0 = no limit).
LIMITS = [
	("expense_once", "Highest expense at a time"),
	("expense_day", "Highest expenses in a day"),
	("purchase_once", "Highest supplier invoice"),
	("waste_day", "Highest waste in a day (cost)"),
]
LIMIT_KEYS = {k for k, _l in LIMITS}

RANK = {"none": 0, "view": 1, "edit": 2}


def _fit(part: str, level: str) -> str:
	levels = LEVELS[part]
	if level in levels:
		return level
	if level == "edit" and "view" in levels:
		return "view"
	if level == "view" and levels == E:
		return "none"
	return "none"


def parse(raw) -> dict:
	try:
		data = json.loads(raw) if isinstance(raw, str) else (raw or {})
	except ValueError:
		data = {}
	given = dict(data.get("areas") or {})
	old_powers = set(data.get("powers") or [])
	# A job saved with the older big parts: each one gives its new smaller parts.
	for section, parts in SECTION_PARTS.items():
		if section in given:
			lvl = given.pop(section)
			for p in parts:
				given.setdefault(p, lvl)
	if "pay_suppliers" in old_powers and given.get("purchase_invoices") == "edit":
		given.setdefault("supplier_pay", "edit")
	if "stock_count" in old_powers and given.get("stock_receive") == "edit":
		given.setdefault("stock_count", "edit")
	# Parts split out later keep what the job could do before.
	if "salaries" not in given and given.get("payroll") in ("view", "edit"):
		given["salaries"] = "view"
	if "overtime_approve" not in given and given.get("attendance") == "edit":
		given["overtime_approve"] = "edit"
	if "fingerprint" not in given and given.get("staff_info") in ("view", "edit"):
		given["fingerprint"] = given["staff_info"]
	areas = {key: _fit(key, given.get(key) or "none") for key in LEVELS}
	powers = [p for p in old_powers if p in POWER_KEYS]
	limits = {}
	for key in LIMIT_KEYS:
		try:
			value = float((data.get("limits") or {}).get(key) or 0)
		except (TypeError, ValueError):
			value = 0
		limits[key] = max(0.0, value)
	scope = "branch" if data.get("menu_scope") == "branch" else "all"
	branches = [b for b in (data.get("branches") or []) if isinstance(b, str) and b]
	ret = data.get("returns") or {}
	try:
		hours = max(0.0, float(ret.get("hours") or 0))
	except (TypeError, ValueError):
		hours = 0.0
	free_mode = ret.get("free_mode") if ret.get("free_mode") in ("open", "count", "amount") else "count"
	returns = {"hours": hours, "free_mode": free_mode}
	return {"areas": areas, "powers": powers, "limits": limits, "menu_scope": scope, "branches": branches, "returns": returns}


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
	"""The job's level for a part, or for a whole section (its highest part). None: no job."""
	job = job_of(user)
	if job is None:
		return None
	if area in SECTION_PARTS:
		return max((job["areas"].get(p, "none") for p in SECTION_PARTS[area]), key=RANK.get)
	return job["areas"].get(area, "none")


def require(area, write: bool = False, legacy_ok=None, message: str | None = None) -> None:
	"""Stop the call unless the user may use this part (edit for write=True).

	area: a part, a section, or a list of them (any one is enough).
	legacy_ok: callable deciding for users without a job (the old role check)."""
	keys = area if isinstance(area, (list, tuple)) else [area]
	levels = [level(k) for k in keys]
	if levels[0] is None:
		if legacy_ok is not None and not legacy_ok():
			frappe.throw(message or _("Only a manager can open this screen."), frappe.PermissionError)
		return
	best = max(levels, key=RANK.get)
	if best == "none" or (write and best != "edit"):
		frappe.throw(_("Your job doesn't include this.") if best == "none" else _("Your job can view this but not change it."), frappe.PermissionError)


def can_edit(area: str, default: bool) -> bool:
	lvl = level(area)
	return default if lvl is None else lvl == "edit"


def can_see(area: str, default: bool = True) -> bool:
	lvl = level(area)
	return default if lvl is None else lvl != "none"


def limit(key: str, user: str | None = None) -> float:
	job = job_of(user)
	return float(job["limits"].get(key) or 0) if job else 0.0


def has_power(power: str, user: str | None = None) -> bool:
	job = job_of(user)
	return bool(job and power in job["powers"])


def menu_branches(user: str | None = None) -> list[str] | None:
	"""For a job whose menu changes stay in its own branches: those branches. None: every branch
	(the owner, the fixed kinds, or a job that changes the menu everywhere)."""
	job = job_of(user)
	if not job or job.get("menu_scope") != "branch":
		return None
	from xpos.xpos_restaurant.branches import user_branches

	return user_branches(user)


def forget() -> None:
	"""Drop the per-request job cache (after a job or a user's job changed)."""
	frappe.local.xpos_job_cache = {}


def is_job_user(user: str | None = None) -> bool:
	return job_of(user) is not None


@frappe.whitelist()
def my_access() -> dict:
	"""What the signed-in user's job allows (the desk hides the rest of the sidebar)."""
	job = job_of()
	if not job:
		return {"job": None}
	return {
		"job": job["name"],
		"areas": job["areas"],
		"sections": {sec: level(sec) for sec in SECTION_PARTS},
	}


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
	# Something inside the restaurant's own module, or ERPNext keeps the Restaurant page closed.
	"Restaurant Table",
	"Kitchen Station",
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


def can_see_pay(user: str | None = None) -> bool:
	"""Salaries and hourly rates: the owner, the admin, users without a job (as before), or a job
	given "See salaries"."""
	from xpos.xpos_restaurant.owner import is_owner

	user = user or frappe.session.user
	if user == "Administrator" or is_owner(user) or "System Manager" in frappe.get_roles(user):
		return True
	lvl = level("salaries", user)
	return lvl is None or lvl in ("view", "edit")
