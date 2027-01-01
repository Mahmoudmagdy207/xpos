# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Restaurant features of the POS: item modifiers, order types and tables (open tabs per table)."""

import re

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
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
	_guard_busy_table(invoice_doc, data)
	if invoice_doc.meta.has_field("xpos_placed") and (data.get("xpos_placed") or invoice_doc.get("xpos_placed")):
		invoice_doc.xpos_placed = 1
		if invoice_doc.meta.has_field("xpos_placed_by") and not invoice_doc.get("xpos_placed_by"):
			from xpos.xpos_restaurant.cashier_rules import actor

			invoice_doc.xpos_placed_by = actor()
	from xpos.xpos_restaurant.discounts import apply_discount_fields

	apply_discount_fields(invoice_doc, data)
	from xpos.api.charges import apply_fields as apply_service_fields

	apply_service_fields(invoice_doc, data)
	source = data.get("xpos_source")
	if source in SOURCES:
		invoice_doc.xpos_source = source
	for fieldname in ("xpos_contact_phone", "xpos_delivery_address"):
		if data.get(fieldname) is not None:
			invoice_doc.set(fieldname, data.get(fieldname))
	if invoice_doc.meta.has_field("xpos_pickup"):
		_apply_pickup(invoice_doc, data)
	if data.get("xpos_delivery_location") and invoice_doc.meta.has_field("xpos_delivery_location"):
		from xpos.api.zones import parse_location

		loc = parse_location(data.get("xpos_delivery_location"))
		if loc:
			invoice_doc.xpos_delivery_location = loc
	if invoice_doc.xpos_order_type == "Delivery":
		_fill_delivery_contact(invoice_doc)
		# Sent with a driver and settled on the desktop without internet: it arrives already paid.
		driver = data.get("xpos_driver")
		# A driver added on the cashier without internet: found (or added) here by name and phone.
		if driver and not frappe.db.exists("Delivery Driver", driver) and data.get("xpos_driver_new"):
			driver = _driver_from_till(data.get("xpos_driver_new"), invoice_doc.get("pos_profile"))
		if driver and data.get("xpos_delivery_status") == "Settled" and invoice_doc.meta.has_field("xpos_driver") and frappe.db.exists("Delivery Driver", driver):
			from frappe.utils import get_datetime, now_datetime

			invoice_doc.xpos_driver = driver
			invoice_doc.xpos_delivery_status = "Settled"
			for f in ("xpos_dispatched_at", "xpos_settled_at"):
				try:
					invoice_doc.set(f, get_datetime(data.get(f)) if data.get(f) else now_datetime())
				except Exception:
					invoice_doc.set(f, now_datetime())
			from xpos.xpos_restaurant.cashier_rules import actor

			invoice_doc.xpos_dispatched_by = actor()
			# An outside driver took the delivery fee from the customer (it is off the bill).
			external = frappe.db.get_value("Delivery Driver", driver, "driver_type") == "External"
			invoice_doc.xpos_driver_fee = flt(data.get("xpos_driver_fee")) if external else 0


def _driver_from_till(info, pos_profile: str | None) -> str | None:
	"""The driver a cashier computer added without internet ({name, phone, type})."""
	try:
		info = frappe.parse_json(info) if isinstance(info, str) else (info or {})
		if not (info.get("name") or "").strip():
			return None
		from xpos.api.delivery import add_driver

		return add_driver(info.get("name"), info.get("phone"), info.get("type") or "Shop", pos_profile).get("name")
	except Exception:
		frappe.log_error(title="Driver added offline", message=frappe.get_traceback())
		return None


def _fill_delivery_contact(invoice_doc) -> None:
	"""A delivery order carries the customer's phone and address for the driver and the ticket."""
	customer = invoice_doc.get("customer")
	if not customer:
		return
	if not invoice_doc.get("xpos_contact_phone"):
		invoice_doc.xpos_contact_phone = frappe.db.get_value("Customer", customer, "mobile_no") or None
	if not invoice_doc.get("xpos_delivery_address"):
		address = frappe.db.get_value("Customer", customer, "customer_primary_address")
		if not address:
			address = frappe.db.get_value(
				"Dynamic Link",
				{"link_doctype": "Customer", "link_name": customer, "parenttype": "Address"},
				"parent",
			)
		if address:
			from xpos.api.customer_addresses import address_text

			invoice_doc.xpos_delivery_address = address_text(frappe.get_doc("Address", address)) or None
	# The customer's door on the map (set by a cashier before): the driver's QR on the ticket.
	meta = getattr(invoice_doc, "meta", None)
	if meta and meta.has_field("xpos_delivery_location") and frappe.get_meta("Customer").has_field("xpos_delivery_location"):
		if invoice_doc.get("xpos_delivery_location"):
			# Saved as a change, so every cashier computer of the branch gets it (works offline there).
			if frappe.db.get_value("Customer", customer, "xpos_delivery_location") != invoice_doc.xpos_delivery_location:
				frappe.db.set_value("Customer", customer, "xpos_delivery_location", invoice_doc.xpos_delivery_location)
		elif invoice_doc.get("xpos_order_type") == "Delivery":
			invoice_doc.xpos_delivery_location = frappe.db.get_value("Customer", customer, "xpos_delivery_location") or None


def apply_restaurant_item_fields(item, item_data: dict, copy_notes: bool = False) -> None:
	"""Keep the link between a modifier line and the line it modifies, and (for drafts) the item
	notes, so a recalled tab looks exactly like it did when it was saved."""
	if copy_notes and item_data.get("additional_notes") and item.meta.has_field("additional_notes"):
		item.additional_notes = item_data["additional_notes"]
	if not item.meta.has_field("xpos_line_uid"):
		return
	item.xpos_line_uid = (item_data.get("xpos_line_uid") or item_data.get("row_id") or "")[:140] or None
	item.xpos_modifier_of = (item_data.get("xpos_modifier_of") or "")[:140] or None


def _apply_pickup(invoice_doc, data: dict) -> None:
	"""A takeaway the customer picks up later: it waits in the active orders until paid."""
	if "xpos_pickup" not in data and not invoice_doc.get("xpos_pickup"):
		return
	pickup = invoice_doc.xpos_order_type == "Takeaway" and bool(cint(data.get("xpos_pickup", invoice_doc.get("xpos_pickup"))))
	invoice_doc.xpos_pickup = 1 if pickup else 0
	if not pickup:
		invoice_doc.xpos_pickup_at = None
		return
	if "xpos_pickup_at" in data:
		from frappe.utils import get_datetime

		try:
			invoice_doc.xpos_pickup_at = get_datetime(data.get("xpos_pickup_at")) if data.get("xpos_pickup_at") else None
		except Exception:
			invoice_doc.xpos_pickup_at = None


def restaurant_invoice_details(doc) -> dict:
	"""Extra header fields for get_invoice_details."""
	return {
		"xpos_order_type": doc.get("xpos_order_type"),
		"xpos_table": doc.get("xpos_table"),
		"xpos_source": doc.get("xpos_source"),
		"xpos_placed": doc.get("xpos_placed") or 0,
		"xpos_contact_phone": doc.get("xpos_contact_phone"),
		"xpos_delivery_address": doc.get("xpos_delivery_address"),
		"xpos_pickup": doc.get("xpos_pickup") or 0,
		"xpos_pickup_at": str(doc.get("xpos_pickup_at") or ""),
		"xpos_discount_by": doc.get("xpos_discount_by"),
		"xpos_discount_by_name": frappe.db.get_value("User", doc.get("xpos_discount_by"), "full_name") if doc.get("xpos_discount_by") else None,
		"xpos_discount_reason": doc.get("xpos_discount_reason"),
		"xpos_discount_offline": doc.get("xpos_discount_offline") or 0,
		"xpos_discount_at": str(doc.get("xpos_discount_at") or ""),
		"xpos_service_removed": doc.get("xpos_service_removed") or 0,
		"xpos_service_removed_by": doc.get("xpos_service_removed_by"),
		"xpos_service_reason": doc.get("xpos_service_reason"),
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


def _guard_busy_table(invoice_doc, data: dict) -> None:
	"""One open order per table: a new order on a table that already has one is refused (the
	cashier adds to the open one). Orders made on a cashier computer without internet are let in
	(they already happened; the owner merges them)."""
	table = invoice_doc.get("xpos_table")
	if not table or not invoice_doc.get("pos_profile") or data.get("pos_opening_shift_local_id"):
		return
	if not invoice_doc.is_new() and invoice_doc.get_db_value("xpos_table") == table:
		return  # the same order, still on its table
	busy = _open_tab_for_table(invoice_doc.doctype, invoice_doc.pos_profile, table, exclude=invoice_doc.name if not invoice_doc.is_new() else None)
	if busy:
		frappe.throw(
			_("Table {0} already has an open order ({1}). Open it and add to it.").format(table, busy),
			title=_("Table busy"),
		)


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
		fields=["name", "table_name", "floor", "seats", "company", "sort_order", "branch"],
		order_by="floor asc, sort_order asc, table_name asc",
	)
	from xpos.xpos_restaurant.branches import profile_branch

	branch = profile_branch(pos_profile)
	tables = [
		t for t in tables if (not t.company or t.company == profile.company) and (not t.branch or not branch or t.branch == branch)
	]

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
	old_table = doc.get("xpos_table") or ""
	doc.db_set({"xpos_table": table, "xpos_order_type": "Dine In"})
	frappe.db.sql(
		"update `tabKitchen Order` set table_no = %s where order_ref = %s and status in ('New','Preparing','Ready')",
		(table, invoice),
	)
	_note_on_screens(invoice, _("🔁 Moved from {0} to {1}").format(old_table, table) if old_table else _("🔁 Moved to {0}").format(table))
	return {
		"invoice": invoice,
		"table": table,
		"modified": str(frappe.db.get_value(doctype, invoice, "modified")),
	}


def _note_on_screens(order_ref: str, note: str) -> None:
	"""The kitchen / packing screens show the move on the order's open tickets."""
	for name, notes in frappe.db.sql(
		"select name, notes from `tabKitchen Order` where order_ref = %s and status in ('New','Preparing','Ready')", (order_ref,)
	):
		frappe.db.set_value("Kitchen Order", name, "notes", f"{note}\n{notes}" if notes else note, update_modified=True)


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
	_note_on_screens(target.name, _("🔁 {0} merged into {1}").format(source.get("xpos_table") or source.name, target.get("xpos_table") or target.name))
	frappe.delete_doc(doctype, source.name, ignore_permissions=True)
	return {
		"invoice": target.name,
		"grand_total": flt(target.grand_total),
		"modified": str(target.modified),
	}


# ---------------------------------------------------------------------------------------------
# Drawer spot check: count the cash while the cashier keeps selling.
# ---------------------------------------------------------------------------------------------

COUNTER_ROLES = {"System Manager", "Restaurant Manager"}


def currency_info(company: str | None = None) -> dict:
	"""Currency code and how to show its symbol, for screens that run without the POS settings."""
	code = (
		company and frappe.get_cached_value("Company", company, "default_currency")
	) or frappe.db.get_default("currency")
	symbol, on_right = (
		frappe.get_cached_value("Currency", code, ["symbol", "symbol_on_right"]) if code else (None, 0)
	) or (None, 0)
	return {"currency": code, "symbol": symbol or code or "", "symbol_on_right": cint(on_right)}


def _may_count_drawer(pos_profile: str | None = None, user: str | None = None) -> bool:
	"""Managers, and POS users allowed to see the expected amount, may count a drawer."""
	from xpos.api.auth import user_has_pos_permission

	user = user or frappe.session.user
	if user == "Administrator" or COUNTER_ROLES & set(frappe.get_roles(user)):
		return True
	from xpos.xpos_restaurant.access import level

	if level("drawer", user) == "edit":
		return True
	return bool(pos_profile) and user_has_pos_permission("view_expected_amount", user, pos_profile)


def _expected_cash(opening) -> tuple[str, float]:
	from xpos.api.shifts import (
		CLOSING_INVOICE_FIELDS,
		get_shift_expected_amounts,
		get_shift_invoices,
		resolve_cash_mode_of_payment,
	)

	doctype = get_invoice_type()
	invoices = get_shift_invoices(opening, doctype, CLOSING_INVOICE_FIELDS)
	expected = get_shift_expected_amounts(opening, doctype, invoices)
	cash_mode = resolve_cash_mode_of_payment(opening.pos_profile)
	return cash_mode, flt((expected.get(cash_mode) or {}).get("amount"))


@frappe.whitelist()
def get_drawer_count_shifts() -> dict:
	"""Open shifts the current user may count, with today's earlier counts."""
	from xpos.xpos_restaurant.branches import profile_branch, user_branches

	mine = user_branches()
	shifts = []
	for row in frappe.get_all(
		"POS Opening Shift",
		filters={"status": "Open", "docstatus": 1},
		fields=["name", "user", "pos_profile", "company", "period_start_date"],
		order_by="period_start_date desc",
		ignore_permissions=True,
	):
		if not _may_count_drawer(row.pos_profile):
			continue
		if mine is not None and profile_branch(row.pos_profile) not in mine:
			continue  # a branch manager counts their own branch's drawers
		row.cashier_name = frappe.utils.get_fullname(row.user)
		row.branch = profile_branch(row.pos_profile)
		row.counts = frappe.get_all(
			"Drawer Count",
			filters={"pos_opening_shift": row.name},
			fields=["name", "count_time", "counted_by", "expected_amount", "counted_amount", "difference", "result"],
			order_by="count_time desc",
			ignore_permissions=True,
		)
		shifts.append(row)
	return {
		"shifts": shifts,
		"allowed": _may_count_drawer() or bool(shifts),
		**currency_info(shifts[0].company if shifts else None),
	}


def _record_count(opening, counted_amount, counted_by: str, notes: str | None = None) -> dict:
	if opening.docstatus != 1 or opening.status != "Open":
		frappe.throw(_("This shift is already closed."))
	counted = flt(counted_amount)
	if counted < 0:
		frappe.throw(_("The counted amount cannot be negative."))
	cash_mode, expected = _expected_cash(opening)
	difference = flt(counted - expected, 2)
	result = "Balanced" if abs(difference) < 0.01 else ("Short" if difference < 0 else "Over")

	doc = frappe.get_doc(
		{
			"doctype": "Drawer Count",
			"pos_opening_shift": opening.name,
			"cashier": opening.user,
			"pos_profile": opening.pos_profile,
			"company": opening.company,
			"count_time": frappe.utils.now_datetime(),
			"counted_by": counted_by,
			"mode_of_payment": cash_mode,
			"expected_amount": expected,
			"counted_amount": counted,
			"difference": difference,
			"result": result,
			"notes": notes,
		}
	)
	doc.insert(ignore_permissions=True)
	return {
		"name": doc.name,
		"expected_amount": expected,
		"counted_amount": counted,
		"difference": difference,
		"result": result,
		"mode_of_payment": cash_mode,
		"cashier": opening.user,
		"cashier_name": frappe.utils.get_fullname(opening.user),
		"counted_by": counted_by,
		"count_time": str(doc.count_time),
		**currency_info(opening.company),
	}


@frappe.whitelist(methods=["POST"])
def count_drawer(opening_shift: str, counted_amount: float, notes: str | None = None) -> dict:
	"""Record what is in the drawer now against what should be there. The shift stays open."""
	opening = frappe.get_doc("POS Opening Shift", opening_shift)
	if not _may_count_drawer(opening.pos_profile):
		frappe.throw(_("Only a manager can count the drawer."), frappe.PermissionError)
	return _record_count(opening, counted_amount, frappe.session.user, notes)


def _manager_user(login: str) -> str | None:
	login = (login or "").strip()
	if not login:
		return None
	if frappe.db.exists("User", login):
		return login
	return frappe.db.get_value("User", {"username": login}) or frappe.db.get_value(
		"User", {"mobile_no": login}
	)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=300)
def count_drawer_with_manager(
	opening_shift: str, manager: str, password: str, counted_amount: float, notes: str | None = None
) -> dict:
	"""Count the drawer at the cashier's own till: the manager signs it off with their own login,
	the cashier stays signed in and keeps selling. The expected amount is not sent back, so the
	cashier only learns whether the drawer was right, short or over."""
	from frappe.utils.password import check_password

	opening = frappe.get_doc("POS Opening Shift", opening_shift)
	if opening.user != frappe.session.user and not _may_count_drawer(opening.pos_profile):
		frappe.throw(_("You can only count your own drawer."), frappe.PermissionError)

	manager_user = _manager_user(manager)
	try:
		if not manager_user or not frappe.db.get_value("User", manager_user, "enabled"):
			raise frappe.AuthenticationError
		check_password(manager_user, password)
	except frappe.AuthenticationError:
		# Not an AuthenticationError: Frappe answers that with 401 and clears the session cookies,
		# which would sign the cashier out of their own till.
		frappe.throw(_("Wrong manager login or password."), frappe.ValidationError)
	if not _may_count_drawer(opening.pos_profile, manager_user):
		frappe.throw(_("This user is not allowed to count the drawer."), frappe.PermissionError)

	result = _record_count(opening, counted_amount, manager_user, notes)
	result.pop("expected_amount", None)
	result["counted_by_name"] = frappe.utils.get_fullname(manager_user)
	return result


COUNT_CODE_ITERATIONS = 150_000


def _hash_count_code(code: str, salt: str | None = None) -> str:
	"""pbkdf2-sha256 (the till checks it with WebCrypto without internet): iter$salt$hex."""
	import hashlib
	import secrets

	salt = salt or secrets.token_hex(16)
	digest = hashlib.pbkdf2_hmac("sha256", code.encode(), bytes.fromhex(salt), COUNT_CODE_ITERATIONS).hex()
	return f"{COUNT_CODE_ITERATIONS}${salt}${digest}"


def _check_count_code(user: str, code: str) -> bool:
	import hmac

	stored = frappe.db.get_value("User", user, "xpos_count_code") if frappe.get_meta("User").has_field("xpos_count_code") else None
	if not stored or not code:
		return False
	try:
		_iters, salt, digest = stored.split("$")
	except ValueError:
		return False
	return hmac.compare_digest(_hash_count_code(code, salt).split("$")[2], digest)


@frappe.whitelist(methods=["POST"])
def set_count_code(code: str, user: str | None = None) -> dict:
	"""A manager sets their own drawer-count code (6 digits); the owner may set anyone's."""
	from xpos.xpos_restaurant.owner import is_owner

	user = user or frappe.session.user
	if user != frappe.session.user and not is_owner():
		frappe.throw(_("Only the owner sets another user's code."), frappe.PermissionError)
	code = (code or "").strip()
	if not (code.isdigit() and len(code) == 6):
		frappe.throw(_("The code is 6 digits."))
	if not _may_count_drawer(None, user) and not frappe.get_all("POS Profile User", filters={"user": user}, limit=1):
		frappe.throw(_("This user is not allowed to count the drawer."), frappe.PermissionError)
	frappe.db.set_value("User", user, "xpos_count_code", _hash_count_code(code), update_modified=False)
	return {"ok": True}


@frappe.whitelist()
def count_code_users() -> list[dict]:
	"""Owner: who may count drawers and whether each has a code."""
	from xpos.xpos_restaurant.owner import is_owner

	if not is_owner():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	out = []
	for u in frappe.get_all("User", filters={"enabled": 1, "user_type": "System User", "name": ["not in", ["Guest"]]}, fields=["name", "full_name"] + (["xpos_count_code"] if frappe.get_meta("User").has_field("xpos_count_code") else [])):
		if _may_count_drawer(None, u.name):
			out.append({"user": u.name, "full_name": u.full_name or u.name, "has_code": bool(u.get("xpos_count_code"))})
	return out


@frappe.whitelist(methods=["POST"])
def verify_drawer_counter(pos_profile: str, manager: str, password: str = "", code: str = "") -> dict:
	"""Online check of who counts (code or password); the count itself is worked out on the till."""
	from frappe.utils.password import check_password

	user = _manager_user(manager)
	if not user or not frappe.db.get_value("User", user, "enabled"):
		frappe.throw(_("Wrong manager login or password."), frappe.ValidationError)
	if code:
		if not _check_count_code(user, code):
			frappe.throw(_("Wrong code."), frappe.ValidationError)
	else:
		try:
			check_password(user, password)
		except frappe.AuthenticationError:
			frappe.throw(_("Wrong manager login or password."), frappe.ValidationError)
	if not _may_count_drawer(pos_profile, user):
		frappe.throw(_("This user is not allowed to count the drawer."), frappe.PermissionError)
	return {"user": user, "full_name": frappe.utils.get_fullname(user)}


@frappe.whitelist()
def get_drawer_counters(pos_profile: str) -> list[dict]:
	"""Who may count the drawer on this till: kept on the cashier computer, so that without internet
	it checks the password it already knows for them."""
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	users = set(frappe.get_all("POS Profile User", filters={"parent": pos_profile}, pluck="user"))
	users.add("Administrator")
	users |= set(frappe.get_all("Has Role", filters={"role": ["in", list(COUNTER_ROLES)], "parenttype": "User"}, pluck="parent"))
	if frappe.get_meta("User").has_field("xpos_job"):
		users |= set(frappe.get_all("User", filters={"xpos_job": ["is", "set"], "enabled": 1}, pluck="name"))
	out = []
	for u in sorted(users):
		if u == "Guest" or not frappe.db.get_value("User", u, "enabled"):
			continue
		if _may_count_drawer(pos_profile, u):
			row = {"user": u, "full_name": frappe.utils.get_fullname(u)}
			# The code's hash goes to the cashier computer only (kept encrypted there), for offline counts.
			if frappe.flags.get("xpos_till_caller") and frappe.get_meta("User").has_field("xpos_count_code"):
				row["code"] = frappe.db.get_value("User", u, "xpos_count_code") or ""
			out.append(row)
	return out


@frappe.whitelist(methods=["POST"])
def record_offline_drawer_count(
	pos_opening_shift: str, manager: str, counted_amount: float, expected_amount: float, at: str, client_id: str
) -> dict:
	"""A drawer count made on the cashier without internet (the manager's password was checked on
	that computer, against the expected cash it worked out from its own sales). Safe to send twice."""
	opening = frappe.get_doc("POS Opening Shift", pos_opening_shift)
	if opening.user != frappe.session.user and not _may_count_drawer(opening.pos_profile):
		frappe.throw(_("You can only count your own drawer."), frappe.PermissionError)
	if not _may_count_drawer(opening.pos_profile, manager):
		frappe.throw(_("This user is not allowed to count the drawer."), frappe.PermissionError)
	tag = f"offline:{(client_id or '')[:60]}"
	existing = frappe.db.get_value("Drawer Count", {"pos_opening_shift": opening.name, "notes": ["like", f"%{tag}%"]}, "name")
	if existing:
		return {"name": existing, "duplicate": True}
	from xpos.api.shifts import resolve_cash_mode_of_payment

	counted = flt(counted_amount)
	expected = flt(expected_amount)
	difference = flt(counted - expected, 2)
	try:
		when = frappe.utils.get_datetime(at)
	except Exception:
		when = frappe.utils.now_datetime()
	doc = frappe.get_doc(
		{
			"doctype": "Drawer Count",
			"pos_opening_shift": opening.name,
			"cashier": opening.user,
			"pos_profile": opening.pos_profile,
			"company": opening.company,
			"count_time": when,
			"counted_by": manager,
			"mode_of_payment": resolve_cash_mode_of_payment(opening.pos_profile),
			"expected_amount": expected,
			"counted_amount": counted,
			"difference": difference,
			"result": "Balanced" if abs(difference) < 0.01 else ("Short" if difference < 0 else "Over"),
			"notes": _("Expected worked out on the cashier computer") + f" · {tag}",
		}
	)
	# The server's own figure when it got the count (sales after the count would show here too).
	try:
		if opening.status == "Open":
			_mode, server_now = _expected_cash(opening)
			if abs(flt(server_now) - expected) >= 0.01:
				doc.notes += " · " + _("Server when received: {0}").format(flt(server_now, 2))
	except Exception:
		pass
	doc.insert(ignore_permissions=True)
	return {"name": doc.name}


# ---------------------------------------------------------------------------------------------
# One-tap language switch (Arabic / English), from the POS and from the desk.
# ---------------------------------------------------------------------------------------------

SWITCHABLE_LANGUAGES = ("ar", "en")


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60)
def set_language(lang: str) -> str:
	"""Switch the signed-in user's language (or the visitor's, by cookie, on the sign-in page)."""
	if lang not in SWITCHABLE_LANGUAGES:
		frappe.throw(_("Unsupported language"))
	cookie_manager = getattr(frappe.local, "cookie_manager", None)
	if cookie_manager:
		cookie_manager.set_cookie("preferred_language", lang)
	if frappe.session.user != "Guest":
		frappe.db.set_value("User", frappe.session.user, "language", lang, update_modified=False)
		frappe.clear_cache(user=frappe.session.user)
	return lang


# ---------------------------------------------------------------------------------------------
# Shift closings made on a device while the server was unreachable.
# ---------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def close_shift_deferred(opening_shift: str, closing_details: str | list, local_id: str, payouts: str | list | None = None) -> dict:
	"""Close a shift the till closed offline. Safe to send twice: the device's ``local_id`` (or an
	already closed shift) returns the existing closing instead of making another one."""
	from xpos.api.shifts import close_shift

	if not local_id:
		frappe.throw(_("A local id is required"))
	existing = frappe.db.get_value("POS Closing Shift", {"xpos_local_id": local_id, "docstatus": 1}, "name")
	if not existing:
		existing = frappe.db.get_value(
			"POS Closing Shift", {"pos_opening_shift": opening_shift, "docstatus": 1}, "name"
		)
	if existing:
		return {"name": existing, "duplicate": True, **_closing_result(existing)}

	# Drawer payouts made on the till without internet come with the closing and are recorded first,
	# so the expected cash counts them (each once; a failure here only logs and the closing goes on).
	if payouts:
		from xpos.api.shifts import apply_till_payouts

		apply_till_payouts(frappe.get_doc("POS Opening Shift", opening_shift), payouts)

	frappe.flags.xpos_deferred_close = True
	try:
		result = close_shift(opening_shift, closing_details)
	finally:
		frappe.flags.xpos_deferred_close = False
	if result and result.get("name"):
		frappe.db.set_value("POS Closing Shift", result["name"], "xpos_local_id", local_id, update_modified=False)
	return result


def _closing_result(name: str) -> dict:
	rows = frappe.get_all(
		"POS Closing Shift Detail",
		filters={"parent": name, "parenttype": "POS Closing Shift"},
		fields=["difference"],
		ignore_permissions=True,
	)
	return {"total_difference": sum(flt(r.difference) for r in rows)}


@frappe.whitelist()
def get_receipt_printer(pos_profile: str) -> dict:
	"""The network receipt printer set on the POS Profile (cached by the POS for offline printing)."""
	if not (
		frappe.has_permission("POS Profile", "read", pos_profile)
		or frappe.db.exists("POS Profile User", {"parent": pos_profile, "user": frappe.session.user})
	):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	values = frappe.db.get_value(
		"POS Profile",
		pos_profile,
		["xpos_receipt_printer_ip", "xpos_receipt_printer_port", "xpos_receipt_paper_width"],
		as_dict=True,
	) or {}
	from xpos.api.kitchen_setup import this_device_printer

	# A printer set for this very device (Other settings > Printers) wins over the till's.
	return this_device_printer() or {
		"ip": (values.get("xpos_receipt_printer_ip") or "").strip(),
		"port": cint(values.get("xpos_receipt_printer_port")) or 9100,
		"paper_width": values.get("xpos_receipt_paper_width") or "80mm",
	}


# ---------------------------------------------------------------------------------------------
# Printer setup from the POS screen (receipt printer and kitchen station printers).
# ---------------------------------------------------------------------------------------------

PAPER_WIDTHS = ("80mm", "58mm")


def _may_manage_printers(pos_profile: str, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator" or set(frappe.get_roles(user)) & COUNTER_ROLES:
		return True
	return bool(
		frappe.db.exists("POS Profile User", {"parent": pos_profile, "user": user, "pos_role": "Manager"})
	)


def _clean_printer(row: dict | None) -> dict:
	row = row or {}
	ip = (row.get("ip") or "").strip()
	if ip and not re.fullmatch(r"[A-Za-z0-9.\-:]{1,64}", ip):
		frappe.throw(_("Printer address {0} is not valid.").format(ip))
	port = cint(row.get("port")) or 9100
	if not 1 <= port <= 65535:
		frappe.throw(_("Printer port must be between 1 and 65535."))
	width = row.get("paper_width") if row.get("paper_width") in PAPER_WIDTHS else "80mm"
	return {"ip": ip, "port": port, "paper_width": width}


@frappe.whitelist()
def get_printer_settings(pos_profile: str) -> dict:
	"""Receipt printer (this device's, else the till's) and the printers of the till's branch's
	kitchen sections."""
	from xpos.api.kitchen import _branch_rows, stations_in_branch

	receipt = get_receipt_printer(pos_profile)
	branch, company = frappe.db.get_value("POS Profile", pos_profile, ["xpos_branch", "company"]) or (None, None)
	stations = []
	for st in stations_in_branch(company, branch):
		s = frappe.db.get_value("Kitchen Station", st["name"], ["name", "printer_ip", "printer_port", "paper_width"], as_dict=True)
		if not st.get("branch"):
			rows = _branch_rows(s.name)
			if rows:
				r = rows[branch]
				s = frappe._dict(name=s.name, printer_ip=r.printer_ip, printer_port=r.printer_port, paper_width=r.paper_width)
		stations.append(
			{
				"name": s.name,
				"label": st.get("label") or s.name,
				"ip": (s.printer_ip or "").strip(),
				"port": cint(s.printer_port) or 9100,
				"paper_width": s.paper_width or "80mm",
			}
		)
	return {"can_edit": _may_manage_printers(pos_profile), "receipt": receipt, "device_printer": cint(receipt.get("device")), "stations": stations, "branch": branch}


@frappe.whitelist(methods=["POST"])
def save_printer_settings(pos_profile: str, receipt=None, stations=None) -> dict:
	"""Managers set the printers from the POS screen instead of the desk."""
	if not _may_manage_printers(pos_profile):
		frappe.throw(_("Only a manager can change the printers."), frappe.PermissionError)
	receipt = frappe.parse_json(receipt) if isinstance(receipt, str) else receipt
	stations = frappe.parse_json(stations) if isinstance(stations, str) else (stations or [])

	from xpos.api.kitchen_setup import this_device_printer

	if receipt is not None and this_device_printer():
		# This device has its own printer: that one changes, not the till's.
		from xpos.xpos_restaurant.devices import DESKTOP_ID_HEADER, _clean_id, _cookie_id, _header

		raw = _header(DESKTOP_ID_HEADER)
		device_id = _clean_id("desk-" + "".join(c for c in raw if c.isalnum())[:64]) if raw else _cookie_id()
		r = _clean_printer(receipt)
		frappe.db.set_value(
			"POS Device",
			{"device_id": device_id},
			{"xpos_printer_ip": r["ip"], "xpos_printer_port": r["port"], "xpos_paper_width": r["paper_width"]},
		)
		receipt = None
	if receipt is not None:
		r = _clean_printer(receipt)
		frappe.db.set_value(
			"POS Profile",
			pos_profile,
			{
				"xpos_receipt_printer_ip": r["ip"],
				"xpos_receipt_printer_port": r["port"],
				"xpos_receipt_paper_width": r["paper_width"],
			},
		)
	for row in stations or []:
		name = (row or {}).get("name")
		if not name or not frappe.db.exists("Kitchen Station", name):
			continue
		s = _clean_printer(row)
		from xpos.api.kitchen import _branch_rows

		branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
		own = frappe.db.get_value("Kitchen Station", name, "branch") if frappe.get_meta("Kitchen Station").has_field("branch") else None
		if own:
			if own == branch:  # a section of this till's branch
				frappe.db.set_value("Kitchen Station", name, {"printer_ip": s["ip"], "printer_port": s["port"], "paper_width": s["paper_width"]})
			continue
		rows = _branch_rows(name)
		if rows and branch in rows:
			# A section set per branch: only this branch's printer changes.
			frappe.db.set_value(
				"Kitchen Station Branch",
				{"parent": name, "branch": branch},
				{"printer_ip": s["ip"], "printer_port": s["port"], "paper_width": s["paper_width"]},
			)
			continue
		if rows:
			continue  # the branch doesn't have this section
		frappe.db.set_value(
			"Kitchen Station",
			name,
			{"printer_ip": s["ip"], "printer_port": s["port"], "paper_width": s["paper_width"]},
		)
	return get_printer_settings(pos_profile)


# ------------------------------------------------------------------ receipt design

RECEIPT_DESIGN_KEYS = {
	"font": str, "font_size": int, "show_logo": bool, "logo_size": int, "name_size": int,
	"show_name": bool, "header_text": str, "show_address": bool, "show_phone": bool,
	"show_tax_id": bool, "show_cashier": bool, "show_customer": bool, "show_item_code": bool,
	"show_notes": bool, "show_payments": bool, "total_size": int, "thank_you": str,
	"footer_text": str, "show_invoice_code": bool, "separator": str,
}


@frappe.whitelist()
def get_receipt_design(pos_profile: str) -> dict:
	raw = frappe.db.get_value("POS Profile", pos_profile, "xpos_receipt_design") or "{}"
	return {"can_edit": _may_manage_printers(pos_profile), "design": frappe.parse_json(raw) or {}}


@frappe.whitelist(methods=["POST"])
def save_receipt_design(pos_profile: str, design=None) -> dict:
	"""Managers shape the receipt from the POS: what shows, sizes and texts."""
	if not _may_manage_printers(pos_profile):
		frappe.throw(_("Only a manager can change the receipt."), frappe.PermissionError)
	design = frappe.parse_json(design) if isinstance(design, str) else (design or {})
	clean = {}
	for key, kind in RECEIPT_DESIGN_KEYS.items():
		if key not in design:
			continue
		value = design[key]
		if kind is bool:
			clean[key] = bool(value)
		elif kind is int:
			clean[key] = max(6, min(int(value or 0), 200))
		else:
			clean[key] = str(value or "")[:500]
	frappe.db.set_value("POS Profile", pos_profile, "xpos_receipt_design", frappe.as_json(clean))
	frappe.clear_document_cache("POS Profile", pos_profile)
	return {"design": clean}
