"""Stop a menu item in one branch ("finished for today" / not sold there).

Kept on the item as a list of branches (Item.xpos_stopped_branches, one per line). The tills ask
for their branch's list and refuse to add a stopped item; saved invoices are never blocked, so an
offline sale made before the stop still uploads.
"""

import frappe
from frappe import _

from xpos.xpos_restaurant.branches import check_branch, profile_branch, visible_branches

ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner"}


def _branches_of(value: str | None) -> list[str]:
	return [b.strip() for b in (value or "").splitlines() if b.strip()]


@frappe.whitelist()
def get_stopped_items(pos_profile: str | None = None) -> list[str]:
	"""Item codes stopped in this till's branch (any signed-in till may ask)."""
	branch = profile_branch(pos_profile) if pos_profile else None
	if not branch:
		from xpos.xpos_restaurant.devices import desktop_branch

		branch = desktop_branch()
	if not branch or not frappe.get_meta("Item").has_field("xpos_stopped_branches"):
		return []
	rows = frappe.get_all(
		"Item", filters={"xpos_stopped_branches": ["like", f"%{branch}%"]}, fields=["name", "xpos_stopped_branches"], ignore_permissions=True
	)
	return [r.name for r in rows if branch in _branches_of(r.xpos_stopped_branches)]


def _guard(write: bool = False):
	from xpos.xpos_restaurant.access import require

	def legacy():
		if not ROLES & set(frappe.get_roles()):
			frappe.throw(_("Only a manager can stop items."), frappe.PermissionError)
		return True

	require('stop', write, legacy)


@frappe.whitelist()
def get_menu_stops(branch: str | None = None) -> dict:
	_guard()
	branches = visible_branches()
	branch = branch if branch in branches else (branches[0] if branches else None)
	rows = []
	if branch:
		for it in frappe.get_all(
			"Item",
			filters={"is_sales_item": 1, "disabled": 0, "has_variants": 0},
			fields=["name", "item_name", "item_group", "xpos_stopped_branches"],
			order_by="item_group asc, item_name asc",
			limit_page_length=3000,
		):
			rows.append(
				{"item": it.name, "item_name": it.item_name, "group": it.item_group, "stopped": branch in _branches_of(it.xpos_stopped_branches)}
			)
	return {"branches": branches, "branch": branch, "rows": rows}


def set_stops(item: str, stop: list[str] | set[str], start: list[str] | set[str] = ()) -> None:
	"""Stop an item in some branches and sell it again in others (callers check the rights)."""
	current = set(_branches_of(frappe.db.get_value("Item", item, "xpos_stopped_branches")))
	current = (current | set(stop)) - set(start)
	frappe.db.set_value("Item", item, "xpos_stopped_branches", "\n".join(sorted(current)), update_modified=False)


def stopped_in(item: str) -> set[str]:
	return set(_branches_of(frappe.db.get_value("Item", item, "xpos_stopped_branches")))


@frappe.whitelist(methods=["POST"])
def set_item_stopped(item: str, branch: str, stopped: int | str = 1) -> dict:
	_guard(True)
	if not frappe.db.exists("Branch", branch):
		frappe.throw(_("Choose the branch."))
	check_branch(branch)
	if not frappe.db.exists("Item", item):
		frappe.throw(_("Choose the item."))
	current = _branches_of(frappe.db.get_value("Item", item, "xpos_stopped_branches"))
	current = [b for b in current if b != branch]
	if int(stopped):
		current.append(branch)
	frappe.db.set_value("Item", item, "xpos_stopped_branches", "\n".join(sorted(set(current))), update_modified=False)
	return {"item": item, "stopped": bool(int(stopped))}
