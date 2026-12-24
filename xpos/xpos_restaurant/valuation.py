# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""A sale never stops because a raw material has no cost yet.

ERPNext refuses to submit a sale that takes stock of an item with no valuation (a material added
from the menu without a purchase yet). The till must keep selling: the row is allowed a zero
valuation for this sale only, and the material's cost is filled in later by its first purchase.
"""

import frappe
from frappe.utils import flt


def _has_value(item_code: str, warehouse: str | None) -> bool:
	if flt(frappe.db.get_value("Item", item_code, "valuation_rate")):
		return True
	filters = {"item_code": item_code, "valuation_rate": [">", 0], "is_cancelled": 0}
	if warehouse:
		filters["warehouse"] = warehouse
	return bool(frappe.db.exists("Stock Ledger Entry", filters))


def allow_zero_valuation(doc, method=None):
	"""before_submit: rows whose item (or recipe material) has no cost yet are allowed zero valuation."""
	if not doc.get("update_stock") or doc.get("is_return"):
		return
	packed: dict[str, list] = {}
	for p in doc.get("packed_items") or []:
		packed.setdefault(p.parent_detail_docname, []).append(p)
	for row in doc.get("items") or []:
		if row.get("allow_zero_valuation_rate"):
			continue
		lines = packed.get(row.name) or []
		materials = [(p.item_code, p.warehouse or row.warehouse) for p in lines] or (
			[(row.item_code, row.warehouse)] if frappe.db.get_value("Item", row.item_code, "is_stock_item") else []
		)
		if any(frappe.db.get_value("Item", code, "is_stock_item") and not _has_value(code, wh) for code, wh in materials):
			row.allow_zero_valuation_rate = 1
