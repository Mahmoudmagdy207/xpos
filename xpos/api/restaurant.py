# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Restaurant features of the POS: item modifiers, order types and tables (open tabs per table)."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from xpos.api.profiles import user_may_use_profile
from xpos.api.utilities import get_invoice_type

ORDER_TYPES = ("Takeaway", "Delivery", "Dine In")
SOURCES = ("POS", "WhatsApp", "Other")


# ------------------------------------------------------------------ invoice field helpers


def apply_restaurant_fields(invoice_doc, data: dict) -> None:
	"""Copy the restaurant header fields the POS sends onto the invoice."""
	if not invoice_doc.meta.has_field("xpos_order_type"):
		return
	order_type = data.get("xpos_order_type")
	invoice_doc.xpos_order_type = order_type if order_type in ORDER_TYPES else None
	table = data.get("xpos_table")
	invoice_doc.xpos_table = table if table and frappe.db.exists("Restaurant Table", table) else None
	if invoice_doc.xpos_table and not invoice_doc.xpos_order_type:
		invoice_doc.xpos_order_type = "Dine In"
	source = data.get("xpos_source")
	if source in SOURCES:
		invoice_doc.xpos_source = source
	for fieldname in ("xpos_contact_phone", "xpos_delivery_address"):
		if data.get(fieldname) is not None:
			invoice_doc.set(fieldname, data.get(fieldname))


def apply_restaurant_item_fields(item, item_data: dict, copy_notes: bool = False) -> None:
	"""Keep the link between a modifier line and the line it modifies, and (for drafts) the item
	notes, so a recalled tab looks exactly like it did when it was saved."""
	if copy_notes and item_data.get("additional_notes") and item.meta.has_field("additional_notes"):
		item.additional_notes = item_data["additional_notes"]
	if not item.meta.has_field("xpos_line_uid"):
		return
	item.xpos_line_uid = (item_data.get("xpos_line_uid") or item_data.get("row_id") or "")[:140] or None
	item.xpos_modifier_of = (item_data.get("xpos_modifier_of") or "")[:140] or None


def restaurant_invoice_details(doc) -> dict:
	"""Extra header fields for get_invoice_details."""
	return {
		"xpos_order_type": doc.get("xpos_order_type"),
		"xpos_table": doc.get("xpos_table"),
		"xpos_source": doc.get("xpos_source"),
		"xpos_contact_phone": doc.get("xpos_contact_phone"),
		"xpos_delivery_address": doc.get("xpos_delivery_address"),
	}


def restaurant_item_details(row) -> dict:
	return {
		"additional_notes": row.get("additional_notes"),
		"xpos_line_uid": row.get("xpos_line_uid"),
		"xpos_modifier_of": row.get("xpos_modifier_of"),
	}


# ------------------------------------------------------------------ modifiers


@frappe.whitelist()
def get_modifier_config(pos_profile: str | None = None) -> dict:
	"""Every enabled modifier group with its options, and which items / item groups use them.
	The POS caches this so modifiers keep working offline."""
	groups = {}
	for group in frappe.get_all(
		"Item Modifier Group",
		filters={"disabled": 0},
		fields=["name", "group_name", "min_select", "max_select", "sort_order"],
		order_by="sort_order asc, group_name asc",
	):
		options = frappe.get_all(
			"Item Modifier Option",
			filters={"parent": group.name, "parenttype": "Item Modifier Group"},
			fields=["name", "option_name", "price", "item", "is_default"],
			order_by="idx asc",
		)
		groups[group.name] = {
			"name": group.name,
			"label": group.group_name,
			"min": cint(group.min_select),
			"max": cint(group.max_select),
			"sort": cint(group.sort_order),
			"options": [
				{
					"id": o.name,
					"label": o.option_name,
					"price": flt(o.price),
					"item": o.item,
					"is_default": cint(o.is_default),
				}
				for o in options
			],
		}

	def links(parenttype: str) -> dict[str, list[str]]:
		out: dict[str, list[str]] = {}
		for row in frappe.get_all(
			"Item Modifier Group Link",
			filters={"parenttype": parenttype, "parentfield": "xpos_modifier_groups"},
			fields=["parent", "modifier_group"],
			order_by="idx asc",
		):
			if row.modifier_group in groups:
				out.setdefault(row.parent, []).append(row.modifier_group)
		return out

	items = links("Item")
	group_links = links("Item Group")

	# A group's modifiers apply to its sub-groups too, unless a sub-group sets its own.
	by_item_group: dict[str, list[str]] = {}
	if group_links:
		tree = frappe.get_all("Item Group", fields=["name", "lft", "rgt"], order_by="lft asc")
		bounds = {g.name: (g.lft, g.rgt) for g in tree}
		for name, (lft, _rgt) in bounds.items():
			best = None
			for linked, mods in group_links.items():
				if linked not in bounds:
					continue
				g_lft, g_rgt = bounds[linked]
				if g_lft <= lft <= g_rgt and (best is None or g_rgt - g_lft < best[0]):
					best = (g_rgt - g_lft, mods)
			if best:
				by_item_group[name] = best[1]

	return {"groups": groups, "items": items, "item_groups": by_item_group}


# ------------------------------------------------------------------ tables


def _check_profile(pos_profile: str) -> frappe._dict:
	if not pos_profile or not frappe.db.exists("POS Profile", pos_profile):
		frappe.throw(_("Invalid POS Profile"))
	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	return frappe.db.get_value("POS Profile", pos_profile, ["name", "company"], as_dict=True)


def _open_tab_for_table(doctype: str, pos_profile: str, table: str, exclude: str | None = None):
	filters = {"docstatus": 0, "pos_profile": pos_profile, "xpos_table": table}
	if exclude:
		filters["name"] = ("!=", exclude)
	return frappe.db.get_value(doctype, filters, "name", order_by="creation asc")


@frappe.whitelist()
def get_tables(pos_profile: str) -> dict:
	"""Tables with their open tab (a draft invoice on the table), for the floor screen."""
	profile = _check_profile(pos_profile)
	doctype = get_invoice_type()
	tables = frappe.get_all(
		"Restaurant Table",
		filters={"disabled": 0},
		fields=["name", "table_name", "floor", "seats", "company", "sort_order"],
		order_by="floor asc, sort_order asc, table_name asc",
	)
	tables = [t for t in tables if not t.company or t.company == profile.company]

	tabs = {}
	if frappe.get_meta(doctype).has_field("xpos_table"):
		for row in frappe.get_all(
			doctype,
			filters={"docstatus": 0, "pos_profile": pos_profile, "xpos_table": ("is", "set")},
			fields=[
				"name",
				"xpos_table",
				"grand_total",
				"customer_name",
				"creation",
				"modified",
				"total_qty",
			],
			order_by="creation asc",
		):
			tabs.setdefault(row.xpos_table, row)

	result = []
	for table in tables:
		tab = tabs.get(table.name)
		result.append(
			{
				"name": table.name,
				"floor": table.floor or "",
				"seats": cint(table.seats),
				"status": "Occupied" if tab else "Free",
				"invoice": tab.name if tab else None,
				"grand_total": flt(tab.grand_total) if tab else 0,
				"total_qty": flt(tab.total_qty) if tab else 0,
				"customer_name": tab.customer_name if tab else None,
				"since": str(tab.creation) if tab else None,
			}
		)
	return {"tables": result, "server_time": str(frappe.utils.now_datetime()), "doctype": doctype}


def _get_draft(doctype: str, name: str, pos_profile: str):
	doc = frappe.get_doc(doctype, name)
	if doc.docstatus != 0:
		frappe.throw(_("{0} is no longer an open tab").format(name))
	if doc.pos_profile != pos_profile:
		frappe.throw(_("{0} belongs to another POS Profile").format(name))
	return doc


@frappe.whitelist()
def transfer_table(pos_profile: str, invoice: str, table: str) -> dict:
	"""Move an open tab to another (free) table."""
	_check_profile(pos_profile)
	doctype = get_invoice_type()
	if not frappe.db.exists("Restaurant Table", table):
		frappe.throw(_("Table {0} does not exist").format(table))
	doc = _get_draft(doctype, invoice, pos_profile)
	busy = _open_tab_for_table(doctype, pos_profile, table, exclude=invoice)
	if busy:
		frappe.throw(_("Table {0} already has an open tab ({1}). Use Merge instead.").format(table, busy))
	doc.db_set({"xpos_table": table, "xpos_order_type": "Dine In"})
	frappe.db.sql(
		"update `tabKitchen Order` set table_no = %s where order_ref = %s and status in ('New','Preparing','Ready')",
		(table, invoice),
	)
	return {
		"invoice": invoice,
		"table": table,
		"modified": str(frappe.db.get_value(doctype, invoice, "modified")),
	}


@frappe.whitelist()
def merge_tabs(pos_profile: str, source_invoice: str, target_invoice: str) -> dict:
	"""Move every line of one open tab into another and remove the emptied tab. Kitchen tickets
	follow the order, so later sends compare against the merged tab."""
	_check_profile(pos_profile)
	if source_invoice == target_invoice:
		frappe.throw(_("Choose two different tabs"))
	doctype = get_invoice_type()
	source = _get_draft(doctype, source_invoice, pos_profile)
	target = _get_draft(doctype, target_invoice, pos_profile)
	source.check_permission("write")
	target.check_permission("write")

	copy_fields = (
		"item_code",
		"item_name",
		"qty",
		"uom",
		"conversion_factor",
		"price_list_rate",
		"rate",
		"discount_percentage",
		"discount_amount",
		"warehouse",
		"additional_notes",
		"xpos_line_uid",
		"xpos_modifier_of",
		"item_tax_template",
		"serial_no",
		"batch_no",
	)
	for row in source.items:
		target.append("items", {f: row.get(f) for f in copy_fields if row.meta.has_field(f)})
	notes = " / ".join(n for n in (target.get("pos_notes"), source.get("pos_notes")) if n)
	if notes and target.meta.has_field("pos_notes"):
		target.pos_notes = notes
	target.flags.ignore_permissions = True
	target.save()

	frappe.db.sql(
		"update `tabKitchen Order` set order_ref = %s, table_no = %s where order_ref = %s",
		(target.name, target.get("xpos_table") or "", source.name),
	)
	frappe.delete_doc(doctype, source.name, ignore_permissions=True)
	return {
		"invoice": target.name,
		"grand_total": flt(target.grand_total),
		"modified": str(target.modified),
	}
