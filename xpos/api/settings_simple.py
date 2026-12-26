"""The simple Settings screen: the people who use the system (owner, branch manager, cashier,
kitchen) with their branch, and the cashier permission profiles.

A user is an ERPNext User with the same roles the setup gave the first users; a branch manager is
limited to their branch (User Permissions), a cashier is added to their branch's tills. Only the
owner manages users.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from xpos.xpos_restaurant.owner import is_owner

KINDS = {
	"owner": {"roles": ["Restaurant Owner", "Restaurant Manager"], "profile": "Restaurant Owner"},
	"manager": {"roles": ["Restaurant Manager"], "profile": "Restaurant Manager"},
	"cashier": {"roles": ["Sales User", "Accounts User"], "profile": None},
	"kitchen": {"roles": ["Kitchen User"], "profile": None},
}
HIDDEN = ("Administrator", "Guest")


def _guard():
	if not is_owner():
		frappe.throw(_("Only the owner manages users."), frappe.PermissionError)


def _kind(user: str) -> str:
	if frappe.get_meta("User").has_field("xpos_job") and frappe.db.get_value("User", user, "xpos_job"):
		return "job"
	roles = set(frappe.get_roles(user))
	if roles & {"Restaurant Owner", "System Manager"}:
		return "owner"
	if "Restaurant Manager" in roles:
		return "manager"
	if "Kitchen User" in roles and not roles & {"Sales User"}:
		return "kitchen"
	return "cashier"


def _till_branches(user: str) -> list[str]:
	profiles = frappe.get_all("POS Profile User", filters={"user": user, "parenttype": "POS Profile"}, pluck="parent")
	return sorted({b for b in (frappe.db.get_value("POS Profile", p, "xpos_branch") for p in profiles) if b})


@frappe.whitelist()
def get_users() -> dict:
	_guard()
	users = frappe.get_all(
		"User",
		filters={"user_type": "System User", "name": ["not in", HIDDEN]},
		fields=["name", "full_name", "enabled", "last_active", "mobile_no"],
		order_by="full_name asc",
	)
	out = []
	for u in users:
		if u.name.startswith(("till-", "attendance-")):
			continue  # the computers' and phones' own keys (see Devices)
		kind = _kind(u.name)
		perm = frappe.get_all("User Permission", filters={"user": u.name, "allow": "Branch"}, pluck="for_value")
		profiles = frappe.get_all("POS Profile User", filters={"user": u.name, "parenttype": "POS Profile"}, fields=["parent", "pos_role"])
		out.append(
			{
				"user": u.name,
				"full_name": u.full_name or u.name,
				"enabled": cint(u.enabled),
				"kind": kind,
				"branches": perm if kind in ("manager", "kitchen", "job") else _till_branches(u.name) if kind == "cashier" else [],
				"job": frappe.db.get_value("User", u.name, "xpos_job") if kind == "job" else "",
				"pos_role": profiles[0].pos_role if profiles else "",
				"last_active": str(u.last_active or "")[:16],
				"phone": u.mobile_no or "",
			}
		)
	return {
		"users": out,
		"branches": frappe.get_all("Branch", pluck="name", order_by="name asc"),
		"pos_roles": frappe.get_all("POS Role", pluck="name") if frappe.db.exists("DocType", "POS Role") else [],
		"jobs": frappe.get_all("Staff Job", pluck="name", order_by="name asc") if frappe.db.exists("DocType", "Staff Job") else [],
		"job_branches": _job_branches(),
	}


def _job_branches() -> dict:
	if not frappe.db.exists("DocType", "Staff Job"):
		return {}
	from xpos.xpos_restaurant.access import parse

	return {j.name: parse(j.access).get("branches") or [] for j in frappe.get_all("Staff Job", fields=["name", "access"])}


def _job_roles(job: str) -> list[str]:
	"""A job's ERPNext roles: the staff role, plus selling / kitchen when the job includes them."""
	from xpos.xpos_restaurant.access import JOB_ROLE, parse

	areas = parse(frappe.db.get_value("Staff Job", job, "access"))["areas"]
	roles = [JOB_ROLE]
	if areas.get("pos") == "edit":
		roles += ["Sales User", "Accounts User"]
	if areas.get("kitchen") == "view" or areas.get("packing") == "view":
		roles.append("Kitchen User")
	return roles


def _set_roles(user_doc, kind: str, job: str | None = None):
	from xpos.xpos_restaurant.access import JOB_ROLE

	spec = KINDS[kind] if kind != "job" else {"roles": _job_roles(job), "profile": None}
	keep = {"Desk User", "All", "Guest"}
	managed = {r for k in KINDS.values() for r in k["roles"]} | {"Sales Manager", "Accounts Manager", "Stock User", "Stock Manager", JOB_ROLE}
	for prof in ("Restaurant Manager", "Restaurant Owner", "Sales"):
		managed |= set(frappe.get_all("Has Role", filters={"parent": prof, "parenttype": "Role Profile"}, pluck="role"))
	profile = spec["profile"] if spec["profile"] and frappe.db.exists("Role Profile", spec["profile"]) else None
	user_doc.role_profile_name = profile
	if user_doc.meta.has_field("role_profiles"):
		# Newer Frappe keeps several profiles and adds their roles back on save.
		user_doc.set("role_profiles", [{"role_profile": profile}] if profile else [])
	user_doc.set("roles", [r for r in user_doc.roles if r.role not in managed or r.role in keep])
	for r in spec["roles"]:
		if frappe.db.exists("Role", r):
			user_doc.append("roles", {"role": r})


def _set_tills(user: str, branches: list[str], pos_role: str | None):
	"""A cashier works on the tills of their branches (and only those)."""
	wanted = set(frappe.get_all("POS Profile", filters={"xpos_branch": ["in", branches or [""]], "disabled": 0}, pluck="name"))
	for name in frappe.get_all("POS Profile", filters={"disabled": 0}, pluck="name"):
		doc = frappe.get_doc("POS Profile", name)
		rows = [r for r in doc.applicable_for_users if r.user == user]
		changed = False
		if name in wanted and not rows:
			doc.append("applicable_for_users", {"user": user, "pos_role": pos_role or None, "default": 1})
			changed = True
		elif name in wanted and pos_role and rows[0].get("pos_role") != pos_role:
			rows[0].pos_role = pos_role
			changed = True
		elif name not in wanted and rows:
			doc.set("applicable_for_users", [r for r in doc.applicable_for_users if r.user != user])
			changed = True
		if changed:
			# A user deleted from the desk leaves its row behind, and then the till can't be saved.
			doc.set("applicable_for_users", [r for r in doc.applicable_for_users if frappe.db.exists("User", r.user)])
			doc.flags.ignore_permissions = True
			doc.save()


@frappe.whitelist(methods=["POST"])
def save_user(data) -> dict:
	"""Add or change a user: name, email, kind, branch(es), cashier permissions, active. The
	password is only set when one is written (the owner types it; it is not shown again)."""
	_guard()
	data = frappe.parse_json(data) if isinstance(data, str) else frappe._dict(data or {})
	kind = data.get("kind")
	job = (data.get("job") or "").strip() if kind == "job" else None
	if kind not in KINDS and kind != "job":
		frappe.throw(_("Choose what this person does."))
	if kind == "job" and not (job and frappe.db.exists("Staff Job", job)):
		frappe.throw(_("Choose the job."))
	full_name = (data.get("full_name") or "").strip()
	if not full_name:
		frappe.throw(_("Write the name."))
	branches = [b for b in (data.get("branches") or []) if frappe.db.exists("Branch", b)]
	if kind == "job" and job:
		from xpos.xpos_restaurant.access import parse as parse_job

		fixed = parse_job(frappe.db.get_value("Staff Job", job, "access")).get("branches")
		if fixed:
			branches = [b for b in fixed if frappe.db.exists("Branch", b)]  # a job made for some branches
	if kind in ("manager", "cashier", "kitchen") and not branches and kind != "manager":
		frappe.throw(_("Choose the branch."))
	email = (data.get("user") or data.get("email") or "").strip()
	if email in HIDDEN:
		frappe.throw(_("This user can't be changed here."))
	email = email.lower()
	if not email:
		frappe.throw(_("Write the email (it is the sign-in name)."))
	if email == frappe.session.user and (kind != "owner" or not cint(data.get("enabled", 1))):
		frappe.throw(_("You can't remove your own owner access."))
	if frappe.db.exists("User", email):
		doc = frappe.get_doc("User", email)
	else:
		if not data.get("password"):
			frappe.throw(_("Write a password for the new user."))
		doc = frappe.get_doc({"doctype": "User", "email": email, "send_welcome_email": 0, "user_type": "System User", "language": "ar"})
		doc.flags.no_welcome_mail = True
	parts = full_name.split(" ", 1)
	doc.first_name = parts[0]
	doc.last_name = parts[1] if len(parts) > 1 else ""
	doc.enabled = 1 if cint(data.get("enabled", 1)) else 0
	if doc.meta.has_field("mobile_no"):
		doc.mobile_no = (data.get("phone") or "").strip() or None
	_set_roles(doc, kind, job)
	if doc.meta.has_field("xpos_job"):
		doc.xpos_job = job
	doc.flags.ignore_permissions = True
	doc.save()
	if data.get("password"):
		from frappe.utils.password import update_password

		update_password(email, data.get("password"))

	from xpos.api.branches import apply_branch_permissions, set_manager_branches

	if kind == "manager":
		set_manager_branches(email, branches)  # none = every branch
	elif kind == "job":
		apply_branch_permissions(email, branches)  # none = every branch
	else:
		for dt in ("Branch", "POS Profile", "Warehouse", "Cost Center"):
			for name in frappe.get_all("User Permission", filters={"user": email, "allow": dt}, pluck="name"):
				frappe.delete_doc("User Permission", name, ignore_permissions=True)
		if kind == "kitchen":
			# The kitchen screen shows this branch's orders only.
			for b in branches:
				frappe.get_doc(
					{"doctype": "User Permission", "user": email, "allow": "Branch", "for_value": b, "apply_to_all_doctypes": 0, "applicable_for": "Branch"}
				).insert(ignore_permissions=True)
	if kind == "job":
		_set_job_tills(email, job, branches)
	else:
		_set_tills(email, branches if kind == "cashier" else [], data.get("pos_role"))
	_forget_jobs()
	frappe.clear_cache(user=email)
	return {"user": email}


def _set_job_tills(user: str, job: str, branches: list[str]):
	from xpos.xpos_restaurant.access import parse

	areas = parse(frappe.db.get_value("Staff Job", job, "access"))["areas"]
	if areas.get("pos") == "edit":
		every = branches or frappe.get_all("Branch", pluck="name")
		_set_tills(user, every, frappe.db.get_value("Staff Job", job, "pos_role"))
	else:
		_set_tills(user, [], None)


# ---- Jobs the owner makes -----------------------------------------------------------------------


@frappe.whitelist()
def get_jobs() -> dict:
	_guard()
	from xpos.xpos_restaurant.access import LIMITS, PARTS, POWERS, parse

	rows = []
	for j in frappe.get_all("Staff Job", fields=["name", "access", "pos_role"], order_by="name asc"):
		row = {"name": j.name, "pos_role": j.pos_role or "", "users": frappe.db.count("User", {"xpos_job": j.name}), **parse(j.access)}
		# What each person in the job may still make free (given from here, a number or an amount).
		free_field = frappe.get_meta("User").has_field("xpos_free_left")
		row["people"] = [
			{"user": u.name, "full_name": u.full_name or u.name, "free_left": flt(u.get("xpos_free_left"))}
			for u in frappe.get_all("User", filters={"xpos_job": j.name, "enabled": 1}, fields=["name", "full_name"] + (["xpos_free_left"] if free_field else []), order_by="full_name asc")
		]
		rows.append(row)
	return {
		"rows": rows,
		"areas": [{"key": k, "label": label, "levels": list(levels), "section": section} for k, label, levels, section in PARTS],
		"powers": [{"key": k, "label": label} for k, label in POWERS],
		"limits": [{"key": k, "label": label} for k, label in LIMITS],
		"templates": job_templates(),
		"branches": frappe.get_all("Branch", pluck="name", order_by="name asc"),
		"pos_roles": frappe.get_all("POS Role", pluck="name") if frappe.db.exists("DocType", "POS Role") else [],
	}


def job_templates() -> list[dict]:
	"""Ready jobs to start from (the owner changes anything after)."""
	from xpos.xpos_restaurant.access import PARTS

	def every(level_for):
		return {k: level_for(k, levels) for k, _l, levels, _s in PARTS}

	def top(_k, levels):
		return levels[-1]

	full = every(top)
	full.update({"stock_count": "none", "supplier_pay": "none", "requests_approve": "none", "menu_prices": "none", "menu_recipes": "view", "costs": "none"})
	accountant = every(lambda k, levels: "none")
	for k in ("dashboard", "purchase_invoices", "suppliers", "supplier_statement", "expenses", "cash_book", "closings", "sales_reports", "shift_reports", "costs", "payroll", "staff_reports", "stock_balance"):
		accountant[k] = "view"
	for k in ("purchase_invoices", "suppliers", "expenses"):
		accountant[k] = "edit"
	storekeeper = every(lambda k, levels: "none")
	for k, lvl in {"stock_balance": "view", "stock_receive": "edit", "stock_transfer": "edit", "stock_waste": "edit", "min_stock": "edit", "purchase_invoices": "edit", "suppliers": "view", "menu_recipes": "view"}.items():
		storekeeper[k] = lvl
	hall = every(lambda k, levels: "none")
	for k, lvl in {"pos": "edit", "tables": "edit", "drawer": "edit", "kitchen": "view", "stop": "edit", "attendance": "view", "shifts": "view", "requests": "edit"}.items():
		hall[k] = lvl
	return [
		{"key": "branch_manager", "name": _("Full branch manager"), "areas": full, "limits": {"expense_once": 1000, "waste_day": 500}},
		{"key": "accountant", "name": _("Accountant"), "areas": accountant, "limits": {}},
		{"key": "storekeeper", "name": _("Storekeeper"), "areas": storekeeper, "limits": {"purchase_once": 5000, "waste_day": 300}},
		{"key": "hall", "name": _("Hall supervisor"), "areas": hall, "limits": {}},
	]


@frappe.whitelist()
def get_job_activity(job: str, days: int = 7) -> list[dict]:
	"""What the people in this job saved lately (expenses, purchases, stock, offers, requests...)."""
	_guard()
	from frappe.utils import add_days, nowdate

	users = frappe.get_all("User", filters={"xpos_job": job}, pluck="name")
	if not users:
		return []
	names = {u.name: u.full_name for u in frappe.get_all("User", filters={"name": ["in", users]}, fields=["name", "full_name"])}
	since = add_days(nowdate(), -max(1, min(cint(days) or 7, 90)))
	kinds = [
		("Journal Entry", _("Expense"), "total_debit"),
		("Purchase Invoice", _("Supplier invoice"), "grand_total"),
		("Payment Entry", _("Payment"), "paid_amount"),
		("Stock Entry", _("Stock"), "total_outgoing_value"),
		("Stock Reconciliation", _("Stock count"), None),
		("Staff Request", _("Advance / leave"), None),
		("POS Offer", _("Offer"), None),
		("Staff Approval", _("Asked for approval"), "amount"),
	]
	out = []
	for doctype, label, amount_field in kinds:
		if not frappe.db.exists("DocType", doctype):
			continue
		fields = ["name", "owner", "creation", "docstatus"] + ([amount_field] if amount_field else [])
		for r in frappe.get_all(doctype, filters={"owner": ["in", users], "creation": [">=", since]}, fields=fields, order_by="creation desc", limit_page_length=100):
			extra = ""
			if doctype == "Stock Entry":
				extra = frappe.db.get_value("Stock Entry", r.name, "purpose") or ""
			out.append(
				{
					"when": str(r.creation)[:16],
					"who": names.get(r.owner, r.owner),
					"what": label + (f" ({_(extra)})" if extra else ""),
					"name": r.name,
					"doctype": doctype,
					"amount": flt(r.get(amount_field)) if amount_field else None,
					"cancelled": r.docstatus == 2,
				}
			)
	out.sort(key=lambda x: x["when"], reverse=True)
	return out[:300]


@frappe.whitelist(methods=["POST"])
def save_job(data) -> dict:
	_guard()
	import json

	from xpos.xpos_restaurant.access import parse

	data = frappe.parse_json(data) if isinstance(data, str) else frappe._dict(data or {})
	title = (data.get("name") or "").strip()
	old = data.get("old_name")
	if not title:
		frappe.throw(_("Write the job's name."))
	if title.lower() in {"owner", "manager", "cashier", "kitchen"} or title in ("الأونر", "مدير فرع", "أمين الصندوق", "المطبخ"):
		frappe.throw(_("This name is taken by a ready job."))
	if old and old != title:
		if frappe.db.exists("Staff Job", title):
			frappe.throw(_("There is already a job called {0}.").format(title))
		frappe.rename_doc("Staff Job", old, title, force=True)
	if old or frappe.db.exists("Staff Job", title):
		if not old:
			frappe.throw(_("There is already a job called {0}.").format(title))
		doc = frappe.get_doc("Staff Job", title)
	else:
		doc = frappe.new_doc("Staff Job")
		doc.job_name = title
	doc.job_name = title
	doc.access = json.dumps(
		parse(
			{
				"areas": data.get("areas") or {},
				"powers": data.get("powers") or [],
				"limits": data.get("limits") or {},
				"menu_scope": data.get("menu_scope"),
				"branches": [b for b in (data.get("branches") or []) if frappe.db.exists("Branch", b)],
				"returns": data.get("returns") or {},
			}
		),
		ensure_ascii=False,
	)
	pos_role = data.get("pos_role") or None
	doc.pos_role = pos_role if pos_role and frappe.db.exists("POS Role", pos_role) else None
	doc.flags.ignore_permissions = True
	doc.save() if not doc.is_new() else doc.insert()
	# People in this job get its new roles and tills right away.
	for user in frappe.get_all("User", filters={"xpos_job": doc.name}, pluck="name"):
		u = frappe.get_doc("User", user)
		_set_roles(u, "job", doc.name)
		u.flags.ignore_permissions = True
		u.save()
		branches = frappe.get_all("User Permission", filters={"user": user, "allow": "Branch"}, pluck="for_value")
		fixed = parse(doc.access).get("branches")
		if fixed:
			from xpos.api.branches import apply_branch_permissions

			branches = [b for b in fixed if frappe.db.exists("Branch", b)]
			apply_branch_permissions(user, branches)
		_set_job_tills(user, doc.name, branches)
		frappe.clear_cache(user=user)
	_forget_jobs()
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def delete_job(name: str) -> dict:
	_guard()
	if frappe.db.count("User", {"xpos_job": name}):
		frappe.throw(_("People have this job: move them to another job first."))
	frappe.delete_doc("Staff Job", name, ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist()
def get_cashier_roles() -> list[dict]:
	"""Each cashier permission profile with what it may do."""
	_guard()
	meta = frappe.get_meta("POS Permission")
	label_field = next((f for f in ("label", "permission_label", "description", "title") if meta.has_field(f)), None)
	labels = {}
	if label_field:
		labels = dict(frappe.get_all("POS Permission", fields=["name", label_field], as_list=True))
	out = []
	for name in frappe.get_all("POS Role", pluck="name", order_by="name asc"):
		doc = frappe.get_doc("POS Role", name)
		out.append(
			{
				"name": name,
				"users": len(frappe.get_all("POS Profile User", filters={"pos_role": name, "parenttype": "POS Profile"}, pluck="user", distinct=True)),
				"permissions": [
					{"permission": p.permission, "label": labels.get(p.permission) or p.permission, "enabled": cint(p.enabled)} for p in doc.permissions
				],
			}
		)
	return out


@frappe.whitelist(methods=["POST"])
def set_cashier_permission(role: str, permission: str, enabled: int) -> dict:
	_guard()
	doc = frappe.get_doc("POS Role", role)
	for p in doc.permissions:
		if p.permission == permission:
			p.enabled = 1 if cint(enabled) else 0
	doc.flags.ignore_permissions = True
	doc.save()
	return {"ok": True}


def _forget_jobs():
	from xpos.xpos_restaurant.access import forget

	forget()
