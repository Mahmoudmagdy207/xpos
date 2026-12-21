"""The simple Settings screen: the people who use the system (owner, branch manager, cashier,
kitchen) with their branch, and the cashier permission profiles.

A user is an ERPNext User with the same roles the setup gave the first users; a branch manager is
limited to their branch (User Permissions), a cashier is added to their branch's tills. Only the
owner manages users.
"""

import frappe
from frappe import _
from frappe.utils import cint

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
				"branches": perm if kind in ("manager", "kitchen") else _till_branches(u.name) if kind == "cashier" else [],
				"pos_role": profiles[0].pos_role if profiles else "",
				"last_active": str(u.last_active or "")[:16],
				"phone": u.mobile_no or "",
			}
		)
	return {
		"users": out,
		"branches": frappe.get_all("Branch", pluck="name", order_by="name asc"),
		"pos_roles": frappe.get_all("POS Role", pluck="name") if frappe.db.exists("DocType", "POS Role") else [],
	}


def _set_roles(user_doc, kind: str):
	spec = KINDS[kind]
	keep = {"Desk User", "All", "Guest"}
	managed = {r for k in KINDS.values() for r in k["roles"]} | {"Sales Manager", "Accounts Manager", "Stock User", "Stock Manager"}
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
			doc.flags.ignore_permissions = True
			doc.save()


@frappe.whitelist(methods=["POST"])
def save_user(data) -> dict:
	"""Add or change a user: name, email, kind, branch(es), cashier permissions, active. The
	password is only set when one is written (the owner types it; it is not shown again)."""
	_guard()
	data = frappe.parse_json(data) if isinstance(data, str) else frappe._dict(data or {})
	kind = data.get("kind")
	if kind not in KINDS:
		frappe.throw(_("Choose what this person does."))
	full_name = (data.get("full_name") or "").strip()
	if not full_name:
		frappe.throw(_("Write the name."))
	branches = [b for b in (data.get("branches") or []) if frappe.db.exists("Branch", b)]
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
	_set_roles(doc, kind)
	doc.flags.ignore_permissions = True
	doc.save()
	if data.get("password"):
		from frappe.utils.password import update_password

		update_password(email, data.get("password"))

	from xpos.api.branches import set_manager_branches

	if kind == "manager":
		set_manager_branches(email, branches)  # none = every branch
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
	_set_tills(email, branches if kind == "cashier" else [], data.get("pos_role"))
	frappe.clear_cache(user=email)
	return {"user": email}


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
