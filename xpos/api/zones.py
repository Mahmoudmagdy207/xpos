# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Delivery zones: an area drawn on the map, with its delivery fee and minimum order.

A zone is a "Delivery Charges" record (so the till's existing delivery-fee picker and invoice
charge row keep working) plus a polygon. The order page asks ``locate`` where a customer's pin
falls: inside a zone it gets that zone's fee, outside every zone the order is refused.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt

ZONE_DOCTYPE = "Delivery Charges"
FEE_ACCOUNT_NAME = "رسوم التوصيل"


def _may_manage() -> bool:
	roles = set(frappe.get_roles())
	return bool(roles & {"System Manager", "Restaurant Manager"})


def _polygon(raw) -> list[list[float]]:
	try:
		points = json.loads(raw) if isinstance(raw, str) else (raw or [])
		return [[float(p[0]), float(p[1])] for p in points if len(p) >= 2]
	except Exception:
		return []


def _inside(lat: float, lng: float, polygon: list[list[float]]) -> bool:
	"""Ray casting: is the point inside the polygon of [lat, lng] corners?"""
	inside = False
	n = len(polygon)
	j = n - 1
	for i in range(n):
		yi, xi = polygon[i]
		yj, xj = polygon[j]
		if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
			inside = not inside
		j = i
	return inside


def _zones(include_disabled: bool = False) -> list[dict]:
	filters = {} if include_disabled else {"disabled": 0}
	if frappe.get_meta(ZONE_DOCTYPE).has_field("xpos_archived"):
		filters["xpos_archived"] = 0
	rows = frappe.get_all(
		ZONE_DOCTYPE,
		filters=filters,
		fields=["name", "label", "default_rate", "disabled", "xpos_zone", "xpos_min_order", "xpos_color", "company", "xpos_branch"],
		ignore_permissions=True,
	)
	out = []
	for r in rows:
		poly = _polygon(r.xpos_zone)
		out.append(
			{
				"name": r.name,
				"label": r.label,
				"fee": flt(r.default_rate),
				"min_order": flt(r.xpos_min_order),
				"active": not cint(r.disabled),
				"color": r.xpos_color or "#EB5C0D",
				"polygon": poly,
				"company": r.company,
				"branch": r.xpos_branch,
			}
		)
	return out


@frappe.whitelist()
def get_zones() -> list[dict]:
	return _zones(include_disabled=True)


@frappe.whitelist(allow_guest=True)
def branch_zones(branch: str | None = None) -> list[dict]:
	"""The delivery zones the order page draws: one branch's, or all (the customer doesn't know),
	with the street names and building numbers the owner put on them (searched on the page)."""
	labels = {}
	if frappe.get_meta(ZONE_DOCTYPE).has_field("xpos_map_labels"):
		for r in frappe.get_all(ZONE_DOCTYPE, fields=["name", "xpos_map_labels"], ignore_permissions=True):
			try:
				labels[r.name] = json.loads(r.xpos_map_labels or "{}")
			except Exception:
				labels[r.name] = {}
	return [
		{
			"label": z["label"],
			"color": z["color"],
			"polygon": z["polygon"],
			"branch": z["branch"],
			"names": (labels.get(z["name"]) or {}).get("names") or [],
			"numbers": (labels.get(z["name"]) or {}).get("numbers") or [],
		}
		for z in _zones()
		# A zone not tied to a branch is delivered by any branch.
		if len(z["polygon"]) >= 3 and (not branch or not z["branch"] or z["branch"] == branch)
	]


@frappe.whitelist(allow_guest=True)
def locate(lat, lng, branch: str | None = None) -> dict:
	"""Which zone a delivery pin falls in (the order page and the till ask this). With a branch:
	only that branch's zones count (a pin in another branch's zone says which one)."""
	try:
		lat, lng = float(lat), float(lng)
	except (TypeError, ValueError):
		return {"in_zone": False}
	for z in _zones():
		if len(z["polygon"]) >= 3 and _inside(lat, lng, z["polygon"]):
			if branch and z["branch"] and z["branch"] != branch:
				return {"in_zone": False, "zone": None, "label": None, "fee": 0, "min_order": 0, "other_branch": z["branch"]}
			return {
				"in_zone": True,
				"zone": z["name"],
				"label": z["label"],
				"fee": z["fee"],
				"min_order": z["min_order"],
				"branch": z["branch"],
			}
	has_zones = any(len(z["polygon"]) >= 3 for z in _zones())
	# No zones drawn yet: do not block delivery orders.
	branches = sorted({z["branch"] for z in _zones() if z["branch"]})
	return {
		"in_zone": not has_zones,
		"zone": None,
		"label": None,
		"fee": 0,
		"min_order": 0,
		"no_zones": not has_zones,
		"branches": branches,
	}


def _fee_account(company: str) -> str:
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{FEE_ACCOUNT_NAME} - {abbr}"
	if frappe.db.exists("Account", name):
		return name
	parent = frappe.db.get_value(
		"Account", {"company": company, "root_type": "Income", "is_group": 1, "account_name": ["like", "%Direct Income%"]}, "name"
	) or frappe.db.get_value("Account", {"company": company, "root_type": "Income", "is_group": 1}, "name")
	frappe.get_doc(
		{"doctype": "Account", "account_name": FEE_ACCOUNT_NAME, "company": company, "parent_account": parent, "is_group": 0, "root_type": "Income"}
	).insert(ignore_permissions=True)
	return name


@frappe.whitelist(methods=["POST"])
def save_zone(zone) -> dict:
	"""Create or update a zone from the map editor."""
	if not _may_manage():
		frappe.throw(_("Only a manager can change delivery zones."), frappe.PermissionError)
	zone = frappe.parse_json(zone) if isinstance(zone, str) else zone
	label = (zone.get("label") or "").strip()
	if not label:
		frappe.throw(_("Write the zone name."))
	polygon = _polygon(zone.get("polygon"))
	if len(polygon) < 3:
		frappe.throw(_("Draw the zone on the map (at least 3 points)."))
	company = zone.get("company") or frappe.defaults.get_global_default("company") or frappe.get_all("Company", pluck="name")[0]
	name = zone.get("name") or (label if frappe.db.exists(ZONE_DOCTYPE, label) else None)
	doc = frappe.get_doc(ZONE_DOCTYPE, name) if name and frappe.db.exists(ZONE_DOCTYPE, name) else frappe.new_doc(ZONE_DOCTYPE)
	if doc.is_new():
		doc.label = label
		doc.company = company
		doc.shipping_account = _fee_account(company)
		doc.cost_center = frappe.get_cached_value("Company", company, "cost_center")
	doc.default_rate = flt(zone.get("fee"))
	doc.disabled = 0 if zone.get("active", True) else 1
	redraw = doc.is_new() or doc.get("xpos_zone") != json.dumps(polygon) or not doc.get("xpos_map_image")
	doc.xpos_zone = json.dumps(polygon)
	doc.xpos_min_order = flt(zone.get("min_order"))
	doc.xpos_color = zone.get("color") or "#EB5C0D"
	if "branch" in zone:
		branch = zone.get("branch") or None
		if branch and not frappe.db.exists("Branch", branch):
			frappe.throw(_("Choose the branch."))
		doc.xpos_branch = branch
	doc.flags.ignore_permissions = True
	doc.save()
	if doc.label != label:
		frappe.db.set_value(ZONE_DOCTYPE, doc.name, "label", label)
	# Its map picture for the cashier without internet: made again by itself when the zone changes.
	if redraw:
		from xpos.api.zone_maps import queue

		queue(doc.name)
	# Zones only work if the tills pick delivery fees.
	for profile in frappe.get_all("POS Profile", filters={"company": doc.company, "disabled": 0}, pluck="name"):
		if not frappe.db.get_value("POS Profile", profile, "use_delivery_charges"):
			frappe.db.set_value("POS Profile", profile, "use_delivery_charges", 1)
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def delete_zone(name: str) -> dict:
	if not _may_manage():
		frappe.throw(_("Only a manager can change delivery zones."), frappe.PermissionError)
	used = any(
		frappe.db.exists(dt, {"pos_delivery_charges": name})
		for dt in ("Sales Invoice", "POS Invoice")
		if frappe.db.exists("DocType", dt) and frappe.get_meta(dt).has_field("pos_delivery_charges")
	)
	if used:
		# Old invoices point at it: it stays for them, switched off and gone from every list.
		frappe.db.set_value(ZONE_DOCTYPE, name, {"disabled": 1, "xpos_archived": 1})
		return {"deleted": True, "kept_for_invoices": True}
	# What points at it goes first: its map pictures and customers' addresses.
	for f in frappe.get_all("File", filters={"attached_to_doctype": ZONE_DOCTYPE, "attached_to_name": name}, pluck="name"):
		frappe.delete_doc("File", f, ignore_permissions=True)
	if frappe.get_meta("Address").has_field("delivery_charges"):
		for a in frappe.get_all("Address", filters={"delivery_charges": name}, pluck="name"):
			frappe.db.set_value("Address", a, "delivery_charges", None)
	frappe.delete_doc(ZONE_DOCTYPE, name, ignore_permissions=True, force=True)
	return {"deleted": True}


def parse_location(text: str | None) -> str | None:
	"""'30.05,31.23', a Google Maps link or a geo: link -> 'lat,lng' (None if not found)."""
	import re

	if not text:
		return None
	m = re.search(r"(-?\d{1,2}\.\d{3,})\s*,\s*(-?\d{1,3}\.\d{3,})", str(text))
	if not m:
		m = re.search(r"@(-?\d{1,2}\.\d+),(-?\d{1,3}\.\d+)", str(text))
	if not m:
		return None
	return f"{float(m.group(1)):.6f},{float(m.group(2)):.6f}"
