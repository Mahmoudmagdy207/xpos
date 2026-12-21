"""A different price for some items in one branch.

The menu keeps one main price list. A branch with its own prices gets its own list (made the first
time, a full copy of the main list) and its tills sell from it. The main list stays the source:
every change there is copied to the branch lists, except the items the branch prices itself
(Item Price.xpos_branch_price). A branch list never misses an item, so nothing sells without a
price.
"""

import frappe
from frappe import _
from frappe.utils import flt


def _has_fields() -> bool:
	return frappe.get_meta("Price List").has_field("xpos_branch") and frappe.get_meta("Item Price").has_field("xpos_branch_price")


def main_list() -> str:
	"""Where the menu writes prices: the first till's list (or the list a branch list copies)."""
	pl = frappe.db.get_value("POS Profile", {"disabled": 0}, "selling_price_list", order_by="creation asc")
	if pl and _has_fields():
		base = frappe.db.get_value("Price List", pl, "xpos_base")
		if base:
			pl = base
	return pl or frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"


def branch_lists(main: str | None = None) -> dict[str, str]:
	"""{branch: its price list}."""
	if not _has_fields():
		return {}
	main = main or main_list()
	rows = frappe.get_all("Price List", filters={"xpos_base": main, "xpos_branch": ["is", "set"]}, fields=["name", "xpos_branch"])
	return {r.xpos_branch: r.name for r in rows}


def _copy_row(src, price_list: str, rate: float | None = None, own: int = 0):
	doc = frappe.get_doc(
		{
			"doctype": "Item Price",
			"item_code": src.item_code,
			"uom": src.uom,
			"price_list": price_list,
			"price_list_rate": flt(src.price_list_rate if rate is None else rate),
			"xpos_branch_price": own,
		}
	)
	doc.flags.xpos_syncing = True
	doc.insert(ignore_permissions=True)
	return doc


def _ensure_branch_list(branch: str) -> str:
	lists = branch_lists()
	if branch in lists:
		return lists[branch]
	main = main_list()
	base = frappe.get_doc("Price List", main)
	name = f"{main} - {branch}"
	if not frappe.db.exists("Price List", name):
		pl = frappe.get_doc(
			{
				"doctype": "Price List",
				"price_list_name": name,
				"currency": base.currency,
				"selling": 1,
				"enabled": 1,
				"xpos_branch": branch,
				"xpos_base": main,
			}
		)
		pl.insert(ignore_permissions=True)
	else:
		frappe.db.set_value("Price List", name, {"xpos_branch": branch, "xpos_base": main, "selling": 1, "enabled": 1})
	have = set(frappe.get_all("Item Price", filters={"price_list": name}, pluck="item_code"))
	for row in frappe.get_all("Item Price", filters={"price_list": main}, fields=["item_code", "uom", "price_list_rate"]):
		if row.item_code not in have:
			_copy_row(row, name)
	_point_tills(branch, name)
	return name


def _point_tills(branch: str, price_list: str):
	for till in frappe.get_all("POS Profile", filters={"xpos_branch": branch}, pluck="name"):
		if frappe.db.get_value("POS Profile", till, "selling_price_list") != price_list:
			doc = frappe.get_doc("POS Profile", till)
			doc.selling_price_list = price_list
			doc.flags.ignore_permissions = True
			doc.save()


def get_branch_prices(item: str) -> list[dict]:
	out = []
	for branch, pl in branch_lists().items():
		row = frappe.db.get_value("Item Price", {"item_code": item, "price_list": pl, "xpos_branch_price": 1}, "price_list_rate")
		if row is not None:
			out.append({"branch": branch, "price": flt(row)})
	return sorted(out, key=lambda r: r["branch"])


def set_branch_prices(item: str, rows: list[dict]) -> None:
	"""The item's own price in some branches; branches left out go back to the main price."""
	if not _has_fields():
		return
	main = main_list()
	wanted = {}
	for r in rows or []:
		branch = (r.get("branch") or "").strip()
		if not branch:
			continue
		if not frappe.db.exists("Branch", branch):
			frappe.throw(_("Choose the branch."))
		if flt(r.get("price")) < 0:
			frappe.throw(_("The price can't be below zero."))
		wanted[branch] = flt(r.get("price"))
	main_row = frappe.db.get_value("Item Price", {"item_code": item, "price_list": main}, ["item_code", "uom", "price_list_rate"], as_dict=True)
	for branch, price in wanted.items():
		pl = _ensure_branch_list(branch)
		name = frappe.db.get_value("Item Price", {"item_code": item, "price_list": pl}, "name")
		if name:
			doc = frappe.get_doc("Item Price", name)
			doc.price_list_rate = price
			doc.xpos_branch_price = 1
			doc.flags.xpos_syncing = True
			doc.save(ignore_permissions=True)
		else:
			src = main_row or frappe._dict(item_code=item, uom=frappe.db.get_value("Item", item, "stock_uom"), price_list_rate=price)
			_copy_row(src, pl, price, 1)
	for branch, pl in branch_lists(main).items():
		if branch in wanted:
			continue
		name = frappe.db.get_value("Item Price", {"item_code": item, "price_list": pl, "xpos_branch_price": 1}, "name")
		if name:
			doc = frappe.get_doc("Item Price", name)
			doc.xpos_branch_price = 0
			doc.price_list_rate = flt(main_row.price_list_rate) if main_row else doc.price_list_rate
			doc.flags.xpos_syncing = True
			doc.save(ignore_permissions=True)


# ---- keep branch lists in step with the main list (doc_events) ----------------------------------


def sync_price(doc, method=None):
	if doc.flags.xpos_syncing or not _has_fields() or not doc.price_list:
		return
	if frappe.db.get_value("Price List", doc.price_list, "xpos_branch"):
		return  # a branch list itself
	lists = branch_lists()
	if not lists or doc.price_list != main_list():
		return
	for pl in lists.values():
		name = frappe.db.get_value("Item Price", {"item_code": doc.item_code, "price_list": pl}, ["name", "xpos_branch_price"], as_dict=True)
		if name and name.xpos_branch_price:
			continue
		if name:
			frappe.db.set_value("Item Price", name.name, "price_list_rate", flt(doc.price_list_rate))
		else:
			_copy_row(doc, pl)


def remove_price(doc, method=None):
	if doc.flags.xpos_syncing or not _has_fields() or not doc.price_list:
		return
	if frappe.db.get_value("Price List", doc.price_list, "xpos_branch") or doc.price_list != main_list():
		return
	for pl in branch_lists().values():
		for name in frappe.get_all("Item Price", filters={"item_code": doc.item_code, "price_list": pl}, pluck="name"):
			frappe.delete_doc("Item Price", name, ignore_permissions=True, flags=frappe._dict(xpos_syncing=True))


def till_price_list(doc, method=None):
	"""A till of a branch with its own prices sells from the branch list (new tills too)."""
	if not _has_fields() or not doc.get("xpos_branch"):
		return
	pl = branch_lists().get(doc.xpos_branch)
	if pl and doc.selling_price_list != pl:
		doc.selling_price_list = pl
	elif not pl and doc.selling_price_list:
		# Copied from a till of another branch with its own prices: back to the main list.
		base = frappe.db.get_value("Price List", doc.selling_price_list, "xpos_base")
		if base and frappe.db.get_value("Price List", doc.selling_price_list, "xpos_branch") != doc.xpos_branch:
			doc.selling_price_list = base


def custom_fields() -> dict:
	return {
		"Price List": [
			{"fieldname": "xpos_branch", "fieldtype": "Link", "options": "Branch", "label": "Prices of branch", "insert_after": "currency", "read_only": 1},
			{"fieldname": "xpos_base", "fieldtype": "Link", "options": "Price List", "label": "Copies the price list", "insert_after": "xpos_branch", "read_only": 1},
		],
		"Item Price": [
			{"fieldname": "xpos_branch_price", "fieldtype": "Check", "label": "Branch's own price", "insert_after": "price_list_rate", "read_only": 1},
		],
	}
