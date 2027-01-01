# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt


import frappe
from frappe import _
from frappe.sessions import get_csrf_token as session_csrf_token
from frappe.utils import cint, flt

ALL_PERMISSION_KEYS = (
	"close_shift",
	"allow_reprint_invoice",
	"print_draft_invoice",
	"shift_report",
	"view_expected_amount",
	"resolve_fiscal_check",
	"apply_additional_discount",
	"show_edit_discount_field",
	"allow_change_price",
	"sale_return",
	"recall_other_shift_tabs",
	"settle_outstanding_invoice",
	"sell_gift_card",
	"redeem_gift_card",
	"expense",
	"bank_drop",
	"current_stock_by_brand",
	"current_stock_report",
	"manage_role_permissions",
)

DEFAULT_ROLE = "Cashier"
DEFAULT_DISCOUNT_LIMIT = 100
ROLE_CACHE_KEY = "xpos_role_permissions"


def resolve_role_permissions(role_name: str) -> dict:
	"""Build the full permission map for a role from its POS Role Permission rows."""
	perms = {key: False for key in ALL_PERMISSION_KEYS}

	if not role_name or not frappe.db.exists("POS Role", role_name):
		return perms

	rows = frappe.get_all(
		"POS Role Permission",
		filters={"parent": role_name, "parenttype": "POS Role"},
		fields=["permission", "enabled"],
		ignore_permissions=True,
	)
	for row in rows:
		if row.permission in perms:
			perms[row.permission] = bool(row.enabled)

	return perms


def get_user_pos_role(user: str, pos_profile: str | None = None) -> str:
	"""Resolve a user's POS Role from the POS Profile User child rows."""
	filters = {"user": user, "parenttype": "POS Profile"}
	if pos_profile:
		filters["parent"] = pos_profile

	rows = frappe.get_all(
		"POS Profile User",
		filters=filters,
		fields=["pos_role"],
		order_by="parent asc, idx asc",
		ignore_permissions=True,
	)
	for row in rows:
		if row.pos_role:
			return row.pos_role

	return DEFAULT_ROLE


def get_role_permissions(role_name: str) -> dict:
	"""Cached accessor for :func:`resolve_role_permissions`."""
	role_name = role_name or DEFAULT_ROLE
	return frappe.cache().hget(
		ROLE_CACHE_KEY,
		role_name,
		generator=lambda: resolve_role_permissions(role_name),
	)


def clear_role_permission_cache(role_name: str | None = None) -> None:
	"""Invalidate the cached permission map for a role (or all roles)."""
	if role_name:
		frappe.cache().hdel(ROLE_CACHE_KEY, role_name)
	else:
		frappe.cache().delete_key(ROLE_CACHE_KEY)


def all_enabled() -> dict:
	"""Permission map with every flag granted (System Manager / Administrator)."""
	return {key: True for key in ALL_PERMISSION_KEYS}


def is_superuser(user: str) -> bool:
	return user == "Administrator" or "System Manager" in frappe.get_roles(user)


def is_owner_user(user: str) -> bool:
	"""The restaurant's owner (Users settings: "Owner"): every till right, with or without a till
	row (an owner's till rows are taken off, and closing a shift was then refused)."""
	return "Restaurant Owner" in frappe.get_roles(user)


def is_pos_manager(user: str | None = None) -> bool:
	"""Whether ``user`` may act on POS records owned by another cashier."""
	user = user or frappe.session.user
	if user == "Guest":
		return False
	if is_superuser(user):
		return True
	return user_has_pos_permission("recall_other_shift_tabs", user)


def user_has_pos_permission(key: str, user: str | None = None, pos_profile: str | None = None) -> bool:
	"""Whether ``user``'s POS Role grants the permission ``key``."""
	user = user or frappe.session.user
	if user == "Guest":
		return False
	if is_superuser(user) or is_owner_user(user):
		return True
	role_name = get_user_pos_role(user, pos_profile)
	return bool(get_role_permissions(role_name).get(key))


def can_manage_role_permissions(user: str | None = None) -> bool:
	"""Whether ``user`` may view and edit the POS role permission matrix."""
	return user_has_pos_permission("manage_role_permissions", user)


def require_manage_permissions() -> None:
	if not can_manage_role_permissions():
		frappe.throw(
			_("You are not permitted to manage POS role permissions."),
			frappe.PermissionError,
		)


@frappe.whitelist()
def get_my_pos_permissions(pos_profile: str | None = None) -> dict:
	"""Return POS permission flags for the current logged-in user (browser mode)."""
	user = frappe.session.user
	if user == "Guest":
		return {key: False for key in ALL_PERMISSION_KEYS}

	if is_superuser(user) or is_owner_user(user):
		return all_enabled()

	role_name = get_user_pos_role(user, pos_profile)
	return get_role_permissions(role_name)


def get_current_user_permissions() -> dict:
	"""Return the current session user's xPOS role and permission flags."""
	user = frappe.session.user
	if user == "Guest":
		return {}

	role_name = get_user_pos_role(user)

	if is_superuser(user) or is_owner_user(user):
		permissions = all_enabled()
	else:
		permissions = get_role_permissions(role_name)

	return {
		"role": role_name,
		"permissions": permissions,
	}


@frappe.whitelist(methods=["GET"])
def get_csrf_token() -> str:
	"""Return the session's CSRF token, so a page loaded from the offline cache can recover.

	GET is not CSRF-checked, which is what lets a page holding a stale token ask for the current one.
	"""
	if frappe.session.user == "Guest":
		frappe.throw(_("Not logged in"), frappe.AuthenticationError)
	return session_csrf_token()


def _allowed_on_this_computer(user: str, assigned: list[str], branch: str | None) -> str:
	"""Tills ``user`` may open on the computer asking: "*" = every till (admin, owner, a manager of
	every branch); otherwise their own tills, limited to this computer's branch; "-" = none."""
	from xpos.xpos_restaurant.branches import branch_profiles, user_branches

	roles = set(frappe.get_roles(user))
	head = (
		user == "Administrator"
		or roles & {"System Manager", "Restaurant Owner"}
		or ("Restaurant Manager" in roles and user_branches(user) is None)
	)
	if head:
		# On a computer tied to a branch, even the admin and owner work as that branch.
		return "\n".join(branch_profiles(branch)) or "*" if branch else "*"
	tills = assigned
	if branch:
		here = set(branch_profiles(branch))
		tills = [t for t in tills if t in here]
	return "\n".join(tills) or "-"


@frappe.whitelist()
def get_pos_users(
	limit_start: int = 0,
	limit_page_length: int = 100,
):
	"""Return POS-enabled Frappe users for offline authentication sync.

	Returns:
	    list[dict]: One record per user with at minimum
	"""
	limit_start = cint(limit_start)
	limit_page_length = cint(limit_page_length)

	profile_users = frappe.db.sql(
		"""
        SELECT user, pos_profile, pos_role, discount_limit, warehouse, company
        FROM (
            SELECT pu.user, pu.parent AS pos_profile, pu.pos_role, pu.discount_limit,
                   pp.warehouse, pp.company,
                   ROW_NUMBER() OVER (
                       PARTITION BY pu.user ORDER BY pu.parent ASC, pu.idx ASC
                   ) AS rn
            FROM `tabPOS Profile User` pu
            INNER JOIN `tabPOS Profile` pp ON pp.name = pu.parent
            WHERE pp.disabled = 0
        ) ranked
        WHERE rn = 1
        ORDER BY user
        LIMIT %(limit)s OFFSET %(offset)s
        """,
		{"limit": limit_page_length, "offset": limit_start},
		as_dict=True,
	)

	if not profile_users:
		return _with_pins(_head_users(set())) if limit_start == 0 else []

	# Every till each user may open, so a desktop shows a cashier only their own branch's tills.
	allowed: dict[str, list[str]] = {}
	for row in frappe.db.sql(
		"""SELECT pu.user, pu.parent FROM `tabPOS Profile User` pu
		INNER JOIN `tabPOS Profile` pp ON pp.name = pu.parent
		WHERE pp.disabled = 0 AND pu.user IN %(users)s ORDER BY pu.parent""",
		{"users": [r.user for r in profile_users]},
		as_dict=True,
	):
		allowed.setdefault(row.user, []).append(row.parent)

	from xpos.xpos_restaurant.devices import desktop_branch

	here = desktop_branch()

	user_meta = {
		u.name: u
		for u in frappe.get_all(
			"User",
			filters={"name": ["in", [r.user for r in profile_users]]},
			fields=["name", "username", "full_name", "enabled", "modified"],
			ignore_permissions=True,
		)
	}

	results = []
	for pu in profile_users:
		user = user_meta.get(pu.user)
		if not user:
			continue
		role_name = pu.pos_role or DEFAULT_ROLE
		perms = get_role_permissions(role_name)
		discount_limit = (
			flt(pu.discount_limit) if pu.discount_limit not in (None, "") else DEFAULT_DISCOUNT_LIMIT
		)
		row = {
			"name": user.name,
			"username": user.username or user.name,
			"full_name": user.full_name or user.name,
			"enabled": cint(user.enabled),
			"modified": str(user.modified) if user.modified else None,
			"password_hash": "",
			"role": role_name,
			"pos_profile": pu.pos_profile or "",
			"allowed_profiles": _allowed_on_this_computer(pu.user, allowed.get(pu.user, []), here),
			"warehouse": pu.warehouse or "",
			"company": pu.company or "",
			"theme": "Default",
			"discount_limit": discount_limit,
			**{key: cint(perms.get(key, False)) for key in ALL_PERMISSION_KEYS},
		}
		results.append(row)

	if limit_start == 0:
		results.extend(_head_users({r["name"] for r in results}))
		results.extend(_kitchen_users({r["name"] for r in results}))

	return _with_pins(results)


def _with_pins(rows: list[dict]) -> list[dict]:
	"""The 4-digit cashier PIN's hash (pbkdf2), checked on the cashier computer, even offline."""
	if not rows or not frappe.get_meta("User").has_field("xpos_pin"):
		return rows
	pins = dict(frappe.get_all("User", filters={"name": ["in", [r["name"] for r in rows]], "xpos_pin": ["is", "set"]}, fields=["name", "xpos_pin"], as_list=True))
	for r in rows:
		r["pin_hash"] = pins.get(r["name"]) or ""
	return rows


def _head_users(skip: set) -> list[dict]:
	"""Admin, owner and managers of every branch: they sign in on any computer and open any till,
	even when they are not listed as cashiers on a till."""

	from xpos.xpos_restaurant.branches import branch_profiles
	from xpos.xpos_restaurant.devices import desktop_branch

	branch = desktop_branch()
	here = branch_profiles(branch) if branch else []
	profile = frappe.db.get_value(
		"POS Profile",
		{"disabled": 0, **({"name": ["in", here]} if here else {})},
		["name", "company", "warehouse"],
		as_dict=True,
		order_by="creation asc",
	)
	if not profile:
		return []
	names = set(
		frappe.get_all(
			"Has Role",
			filters={"role": ["in", ["System Manager", "Restaurant Owner", "Restaurant Manager"]], "parenttype": "User"},
			pluck="parent",
			ignore_permissions=True,
		)
	) | {"Administrator"}
	rows = []
	for user in frappe.get_all(
		"User",
		filters={"name": ["in", list(names - skip)], "enabled": 1, "user_type": "System User"},
		fields=["name", "username", "full_name", "modified"],
		ignore_permissions=True,
	):
		if user.name.endswith("@kak.local") and user.name.startswith(("till-", "attendance-")):
			continue  # machine keys, not people
		if _allowed_on_this_computer(user.name, [], None) != "*":
			continue  # a branch manager signs in on their own branch's tills only
		rows.append(
			{
				"name": user.name,
				"username": user.username or user.name,
				"full_name": user.full_name or user.name,
				"enabled": 1,
				"modified": str(user.modified) if user.modified else None,
				"password_hash": "",
				"role": "Administrator",
				"pos_profile": profile.name,
				"allowed_profiles": "\n".join(here) if here else "*",
				"warehouse": profile.warehouse or "",
				"company": profile.company or "",
				"theme": "Default",
				"discount_limit": 100,
				**{key: 1 for key in ALL_PERMISSION_KEYS},
			}
		)
	return rows


def _kitchen_users(skip: set) -> list[dict]:
	"""Kitchen-screen users, so the desktop app can sign them in to the kitchen screen only."""
	profile = frappe.db.get_value(
		"POS Profile", {"disabled": 0}, ["name", "company", "warehouse"], as_dict=True, order_by="name asc"
	)
	if not profile:
		return []
	users = frappe.get_all(
		"Has Role",
		filters={"role": "Kitchen User", "parenttype": "User"},
		pluck="parent",
		ignore_permissions=True,
	)
	rows = []
	for user in frappe.get_all(
		"User",
		filters={"name": ["in", list(set(users) - skip)], "enabled": 1},
		fields=["name", "username", "full_name", "enabled", "modified"],
		ignore_permissions=True,
	):
		rows.append(
			{
				"name": user.name,
				"username": user.username or user.name,
				"full_name": user.full_name or user.name,
				"enabled": 1,
				"modified": str(user.modified) if user.modified else None,
				"password_hash": "",
				"role": "Kitchen",
				"pos_profile": profile.name,
				"warehouse": profile.warehouse or "",
				"company": profile.company or "",
				"theme": "Default",
				"discount_limit": 0,
				**{key: 0 for key in ALL_PERMISSION_KEYS},
			}
		)
	return rows


@frappe.whitelist()
def get_role_permission_matrix() -> dict:
	"""Return the full role/permission matrix for the admin UI.

	Shape::

	    {
	        "roles": [{"name", "role_name"}],
	        "permissions": [{"name", "label", "group"}],
	        "matrix": {role_name: {permission_name: bool}},
	    }
	"""
	require_manage_permissions()
	roles = frappe.get_all(
		"POS Role",
		fields=["name", "role_name"],
		order_by="role_name asc",
		ignore_permissions=True,
	)
	permissions = frappe.get_all(
		"POS Permission",
		fields=["name", "permission_label as label"],
		ignore_permissions=True,
	)
	# Order permissions by the canonical catalog order; tag with group.
	from xpos.install import POS_PERMISSIONS

	group_of = {name: group for name, _label, group in POS_PERMISSIONS}
	order = {name: idx for idx, (name, _l, _g) in enumerate(POS_PERMISSIONS)}
	for perm in permissions:
		perm["group"] = group_of.get(perm.name, "Other")
	permissions.sort(key=lambda p: order.get(p["name"], len(order)))

	matrix: dict[str, dict[str, bool]] = {}
	for role in roles:
		matrix[role.name] = resolve_role_permissions(role.name)

	return {"roles": roles, "permissions": permissions, "matrix": matrix}


@frappe.whitelist()
def set_role_permission(role: str, permission: str, enabled: bool | int | str) -> dict:
	"""Upsert a single POS Role Permission child row and bust the cache."""
	require_manage_permissions()
	if not frappe.db.exists("POS Role", role):
		frappe.throw(_("POS Role {0} not found").format(role))

	enabled = 1 if cint(enabled) else 0
	doc = frappe.get_doc("POS Role", role)

	target = next((row for row in doc.permissions if row.permission == permission), None)
	if target:
		target.enabled = enabled
	else:
		doc.append("permissions", {"permission": permission, "enabled": enabled})

	doc.save(ignore_permissions=True)
	clear_role_permission_cache(role)

	return {"role": role, "permission": permission, "enabled": enabled}


@frappe.whitelist()
def is_system_manager() -> bool:
	"""The desktop asks before showing owner-only items (linking a computer)."""
	return "System Manager" in frappe.get_roles()


def can_open_control_panel() -> bool:
	"""Apps screen tile: the owner and managers."""
	return bool({"System Manager", "Restaurant Manager", "HR Manager"} & set(frappe.get_roles()))
