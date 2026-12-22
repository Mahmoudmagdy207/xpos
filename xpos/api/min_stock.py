"""Minimum stock of each material per branch, set from one simple screen.

It fills ERPNext's own "Auto re-order" rows on the item (one per branch store), so the dashboard's
"running low" list and ERPNext's reorder reports use the same numbers.
"""

import frappe
from frappe import _
from frappe.utils import flt

from xpos.xpos_restaurant.branches import branch_profiles, check_branch, visible_branches

ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner", "Stock Manager"}


def _guard(write: bool = False, part=None):
	from xpos.xpos_restaurant.access import require

	def legacy():
		if not ROLES & set(frappe.get_roles()):
			frappe.throw(_("Only a manager can set the minimum stock."), frappe.PermissionError)
		return True

	require(part or 'stock', write, legacy)


def _branch_store(branch: str) -> str | None:
	for p in branch_profiles(branch):
		wh = frappe.db.get_value("POS Profile", p, "warehouse")
		if wh:
			return wh
	return None


@frappe.whitelist()
def get_min_stock(branch: str | None = None) -> dict:
	_guard(False, 'min_stock')
	branches = visible_branches()
	branch = branch if branch in branches else (branches[0] if branches else None)
	if not branch:
		return {"branches": [], "branch": None, "warehouse": None, "rows": []}
	check_branch(branch)
	wh = _branch_store(branch)
	rows = []
	if wh:
		levels = {
			r.parent: r
			for r in frappe.get_all(
				"Item Reorder", filters={"warehouse": wh, "parenttype": "Item"}, fields=["parent", "warehouse_reorder_level", "warehouse_reorder_qty"]
			)
		}
		qty = dict(frappe.get_all("Bin", filters={"warehouse": wh}, fields=["item_code", "actual_qty"], as_list=True))
		for it in frappe.get_all(
			"Item",
			filters={"is_stock_item": 1, "disabled": 0, "has_variants": 0},
			fields=["name", "item_name", "stock_uom", "item_group"],
			order_by="item_group asc, item_name asc",
			limit_page_length=2000,
		):
			lv = levels.get(it.name)
			rows.append(
				{
					"item": it.name,
					"item_name": it.item_name,
					"uom": it.stock_uom,
					"group": it.item_group,
					"qty": flt(qty.get(it.name)),
					"min": flt(lv.warehouse_reorder_level) if lv else 0,
					"order_qty": flt(lv.warehouse_reorder_qty) if lv else 0,
				}
			)
	return {"branches": branches, "branch": branch, "warehouse": wh, "rows": rows}


@frappe.whitelist(methods=["POST"])
def save_min_stock(branch: str, rows) -> dict:
	"""rows: [{item, min, order_qty}]. A zero minimum removes the item's row for this store."""
	_guard(True, 'min_stock')
	check_branch(branch)
	wh = _branch_store(branch)
	if not wh:
		frappe.throw(_("This branch has no till with a store yet."))
	rows = frappe.parse_json(rows) if isinstance(rows, str) else (rows or [])
	changed = 0
	for r in rows:
		item = r.get("item")
		if not item or not frappe.db.exists("Item", item):
			continue
		level, order_qty = max(flt(r.get("min")), 0), max(flt(r.get("order_qty")), 0)
		existing = frappe.db.get_value(
			"Item Reorder", {"parent": item, "parenttype": "Item", "warehouse": wh}, ["name", "warehouse_reorder_level", "warehouse_reorder_qty"], as_dict=True
		)
		if existing and not level:
			frappe.db.delete("Item Reorder", existing.name)
			changed += 1
		elif existing:
			if flt(existing.warehouse_reorder_level) != level or flt(existing.warehouse_reorder_qty) != (order_qty or level):
				frappe.db.set_value(
					"Item Reorder", existing.name, {"warehouse_reorder_level": level, "warehouse_reorder_qty": order_qty or level}
				)
				changed += 1
		elif level:
			idx = (frappe.db.sql("select max(idx) from `tabItem Reorder` where parent=%s", item)[0][0] or 0) + 1
			frappe.get_doc(
				{
					"doctype": "Item Reorder",
					"parent": item,
					"parenttype": "Item",
					"parentfield": "reorder_levels",
					"idx": idx,
					"warehouse": wh,
					"warehouse_reorder_level": level,
					"warehouse_reorder_qty": order_qty or level,
					"material_request_type": "Purchase",
				}
			).db_insert()
			changed += 1
	return {"changed": changed}
