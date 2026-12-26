# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""A customer's delivery addresses: several per customer (home, work...), each with its details
(area, street, building, floor, apartment, landmark) and its door on the map. Kept as ERPNext
Address records linked to the customer; the one used last is the customer's default."""

import frappe
from frappe import _
from frappe.utils import cint

PARTS = ("xpos_area", "xpos_street", "xpos_building", "xpos_floor", "xpos_apartment", "xpos_landmark")
EMPTY = {"", "-", "—", "None"}


def _clean(v) -> str:
	v = (str(v or "")).strip()
	return "" if v in EMPTY else v


def address_text(row) -> str:
	"""One clear line for the ticket and the driver: area, street, building, floor, flat, landmark.
	Old addresses (one free line) show as they are, without the '-' placeholders."""
	get = row.get if hasattr(row, "get") else (lambda k, d=None: getattr(row, k, d))
	parts = []
	if _clean(get("xpos_area")):
		parts.append(_clean(get("xpos_area")))
	if _clean(get("xpos_street")):
		parts.append(_("Street {0}").format(_clean(get("xpos_street"))))
	if _clean(get("xpos_building")):
		parts.append(_("Building {0}").format(_clean(get("xpos_building"))))
	if _clean(get("xpos_floor")):
		parts.append(_("Floor {0}").format(_clean(get("xpos_floor"))))
	if _clean(get("xpos_apartment")):
		parts.append(_("Flat {0}").format(_clean(get("xpos_apartment"))))
	if not parts:
		for k in ("address_line1", "address_line2", "city"):
			for piece in _clean(get(k)).split("،"):
				piece = _clean(piece)
				if piece and piece not in parts:
					parts.append(piece)
	text = "، ".join(parts)
	if _clean(get("xpos_landmark")):
		text += (" — " if text else "") + _("Near {0}").format(_clean(get("xpos_landmark")))
	return text


def _links(customer: str) -> list[str]:
	return frappe.get_all(
		"Dynamic Link",
		filters={"link_doctype": "Customer", "link_name": customer, "parenttype": "Address"},
		pluck="parent",
	)


def _row(doc, default: str | None) -> dict:
	return {
		"name": doc.name,
		"title": doc.get("address_title") or "",
		"area": _clean(doc.get("xpos_area")),
		"street": _clean(doc.get("xpos_street")),
		"building": _clean(doc.get("xpos_building")),
		"floor": _clean(doc.get("xpos_floor")),
		"apartment": _clean(doc.get("xpos_apartment")),
		"landmark": _clean(doc.get("xpos_landmark")),
		"location": _clean(doc.get("xpos_location")),
		"phone": _clean(doc.get("phone")),
		"text": address_text(doc),
		"is_default": doc.name == default,
	}


@frappe.whitelist()
def get_customer_addresses(customer: str) -> list[dict]:
	"""The customer's addresses, the default first (kept on the cashier computer for offline)."""
	if not customer or not frappe.db.exists("Customer", customer):
		return []
	default = frappe.db.get_value("Customer", customer, "customer_primary_address")
	rows = []
	for name in _links(customer):
		doc = frappe.get_doc("Address", name)
		if cint(doc.get("disabled")):
			continue
		rows.append(_row(doc, default))
	rows.sort(key=lambda r: (not r["is_default"], r["title"]))
	return rows


def _remember(customer: str, doc) -> None:
	"""The address used last is the customer's default (and its one line for offline tills)."""
	frappe.db.set_value("Customer", customer, "customer_primary_address", doc.name)
	values = {"xpos_delivery_address": address_text(doc)}
	if frappe.get_meta("Customer").has_field("xpos_delivery_location"):
		values["xpos_delivery_location"] = _clean(doc.get("xpos_location")) or None
	frappe.db.set_value("Customer", customer, values)


@frappe.whitelist(methods=["POST"])
def save_customer_address(customer: str, address, make_default: int = 1) -> dict:
	"""Add or change one of the customer's addresses."""
	from xpos.api.zones import parse_location

	if not customer or not frappe.db.exists("Customer", customer):
		frappe.throw(_("Choose the customer."))
	a = frappe.parse_json(address) if isinstance(address, str) else frappe._dict(address or {})
	values = {k: _clean(a.get(k.replace("xpos_", ""))) for k in PARTS}
	if not any(values.values()):
		frappe.throw(_("Write the address."))
	loc = parse_location(a.get("location")) if a.get("location") else None
	name = a.get("name") if a.get("name") and frappe.db.exists("Address", a.get("name")) else None
	if name:
		doc = frappe.get_doc("Address", name)
		if customer not in [l.link_name for l in doc.links if l.link_doctype == "Customer"]:
			frappe.throw(_("This address belongs to another customer."), frappe.PermissionError)
	else:
		doc = frappe.new_doc("Address")
		doc.address_type = "Shipping"
		doc.append("links", {"link_doctype": "Customer", "link_name": customer})
		doc.country = frappe.db.get_single_value("System Settings", "country") or "Egypt"
	doc.update(values)
	doc.address_title = (a.get("title") or "").strip() or frappe.db.get_value("Customer", customer, "customer_name") or customer
	doc.address_line1 = (address_text(frappe._dict(values)) or "-")[:140]
	doc.city = values["xpos_area"] or doc.get("city") or "-"
	doc.xpos_location = loc
	if a.get("phone"):
		doc.phone = a.get("phone")
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save()
	if cint(make_default):
		_remember(customer, doc)
	return {"name": doc.name, "text": address_text(doc), "location": loc or "", "addresses": get_customer_addresses(customer)}


@frappe.whitelist(methods=["POST"])
def use_customer_address(customer: str, name: str) -> dict:
	"""The cashier chose this address for the order: it becomes the customer's default."""
	if not frappe.db.exists("Address", name):
		return {}
	doc = frappe.get_doc("Address", name)
	if customer not in [l.link_name for l in doc.links if l.link_doctype == "Customer"]:
		frappe.throw(_("This address belongs to another customer."), frappe.PermissionError)
	_remember(customer, doc)
	return {"ok": 1}
