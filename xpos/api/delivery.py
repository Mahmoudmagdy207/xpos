# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Delivery drivers: an order leaves with a driver unpaid, and its cash enters the drawer only
when the driver comes back and the cashier settles it.

* Shop driver: the delivery fee is shop income, so the driver hands in the whole bill.
* External driver: the customer pays the fee to the driver; it is taken off the bill (kept on the
  invoice only as ``xpos_driver_fee`` for the receipt), so the driver hands in the food total.
* A shift cannot close while orders are still out with a driver.
"""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from xpos.api.invoices import _get_default_pos_payment_mode, _mark_xpos_delivery_charges_managed

DOCTYPE = "Sales Invoice"


def _driver(name: str) -> dict:
	row = frappe.db.get_value(
		"Delivery Driver", name, ["name", "driver_name", "phone", "driver_type", "active"], as_dict=True
	)
	if not row:
		frappe.throw(_("Driver not found."))
	return row


@frappe.whitelist()
def get_drivers(pos_profile: str | None = None) -> list[dict]:
	"""Active drivers of this till's branch (and drivers for every branch), most used first."""
	from xpos.xpos_restaurant.branches import profile_branch

	rows = frappe.get_all(
		"Delivery Driver",
		filters={"active": 1},
		fields=["name", "driver_name", "phone", "driver_type", "branch"],
		order_by="modified desc",
		limit_page_length=200,
		ignore_permissions=True,
	)
	branch = profile_branch(pos_profile)
	return [r for r in rows if not branch or not r.branch or r.branch == branch]


@frappe.whitelist(methods=["POST"])
def add_driver(driver_name: str, phone: str | None = None, driver_type: str = "Shop", pos_profile: str | None = None) -> dict:
	"""The cashier adds today's driver on the spot (names change day to day)."""
	from xpos.xpos_restaurant.branches import profile_branch

	driver_name = (driver_name or "").strip()
	if not driver_name:
		frappe.throw(_("Write the driver's name."))
	if driver_type not in ("Shop", "External"):
		driver_type = "Shop"
	phone = (phone or "").strip() or None
	existing = frappe.db.get_value("Delivery Driver", {"driver_name": driver_name, "phone": phone}, "name")
	if existing:
		frappe.db.set_value("Delivery Driver", existing, {"active": 1, "driver_type": driver_type})
		return _driver(existing)
	doc = frappe.get_doc(
		{
			"doctype": "Delivery Driver",
			"driver_name": driver_name,
			"phone": phone,
			"driver_type": driver_type,
			"active": 1,
			"branch": profile_branch(pos_profile),
		}
	).insert(ignore_permissions=True)
	return _driver(doc.name)


def _summary(doc) -> dict:
	return {
		"name": doc.name,
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"phone": doc.get("xpos_contact_phone"),
		"address": doc.get("xpos_delivery_address"),
		"location": doc.get("xpos_delivery_location"),
		"zone": frappe.db.get_value("Delivery Charges", doc.get("pos_delivery_charges"), "label")
		if doc.get("pos_delivery_charges")
		else None,
		"driver": doc.get("xpos_driver"),
		"driver_name": frappe.db.get_value("Delivery Driver", doc.get("xpos_driver"), "driver_name")
		if doc.get("xpos_driver")
		else None,
		"driver_fee": flt(doc.get("xpos_driver_fee")),
		"grand_total": flt(doc.rounded_total or doc.grand_total),
		"dispatched_at": str(doc.get("xpos_dispatched_at") or ""),
		"posting_date": str(doc.posting_date),
		"posting_time": str(doc.posting_time or ""),
		"items": [
			{"item_code": i.item_code, "item_name": i.item_name, "qty": flt(i.qty), "rate": flt(i.rate), "amount": flt(i.amount)}
			for i in doc.items
		],
		"taxes": [{"description": t.description, "amount": flt(t.tax_amount)} for t in (doc.get("taxes") or [])],
		"net_total": flt(doc.net_total),
		"total_discount": flt(doc.discount_amount),
	}


@frappe.whitelist(methods=["POST"])
def dispatch(invoice: str, driver: str) -> dict:
	"""A saved delivery draft leaves with a driver: it stays unpaid until the driver settles."""
	doc = frappe.get_doc(DOCTYPE, invoice)
	if doc.docstatus != 0:
		frappe.throw(_("Only an unpaid order can go out with a driver."))
	if not frappe.has_permission(DOCTYPE, "write", doc):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	drv = _driver(driver)

	from xpos.api.restaurant import _fill_delivery_contact

	_fill_delivery_contact(doc)
	if not doc.get("xpos_contact_phone") or not doc.get("xpos_delivery_address"):
		frappe.throw(_("A delivery order needs the customer's phone and address."))

	doc.xpos_order_type = "Delivery"
	doc.xpos_driver = drv.name
	doc.xpos_delivery_status = "Out"
	doc.xpos_dispatched_at = now_datetime()
	doc.xpos_dispatched_by = frappe.session.user
	_mark_xpos_delivery_charges_managed(doc)
	if drv.driver_type == "External":
		# The customer pays the fee to the driver: not shop income, not in the drawer.
		fee = flt(doc.get("pos_delivery_charges_rate")) or flt(doc.get("xpos_driver_fee"))
		doc.xpos_driver_fee = fee
		if doc.get("pos_delivery_charges"):
			doc.pos_delivery_charges = None
			doc.pos_delivery_charges_rate = 0
	else:
		doc.xpos_driver_fee = 0
	doc.save()
	return _summary(doc)


def _save_contact(customer: str, phone: str | None, address: str | None) -> None:
	"""Keep what the cashier typed on the customer, so the next order is filled in."""
	if not customer:
		return
	if phone and not frappe.db.get_value("Customer", customer, "mobile_no"):
		frappe.db.set_value("Customer", customer, "mobile_no", phone)
	if address:
		has_address = frappe.db.get_value(
			"Dynamic Link", {"link_doctype": "Customer", "link_name": customer, "parenttype": "Address"}, "parent"
		)
		if not has_address:
			doc = frappe.get_doc(
				{
					"doctype": "Address",
					"address_title": frappe.db.get_value("Customer", customer, "customer_name") or customer,
					"address_type": "Shipping",
					"address_line1": address[:140],
					"city": "-",
					"country": frappe.db.get_single_value("System Settings", "country") or "Egypt",
					"phone": phone,
					"links": [{"link_doctype": "Customer", "link_name": customer}],
				}
			)
			doc.insert(ignore_permissions=True)
			frappe.db.set_value("Customer", customer, "customer_primary_address", doc.name)
		else:
			# The cashier typed a new address: it becomes the customer's address.
			current = frappe.db.get_value("Address", has_address, "address_line1") or ""
			if address[:140] != current:
				frappe.db.set_value("Address", has_address, {"address_line1": address[:140], "address_line2": None})
		from xpos.xpos_restaurant.customer_contact import refresh

		refresh(customer)


@frappe.whitelist(methods=["POST"])
def send_with_driver(
	data, driver: str, phone: str | None = None, address: str | None = None, location: str | None = None
) -> dict:
	"""Save the cart and send it out with the driver in one step: if anything fails (no phone,
	no address, ...) nothing is saved, so no stray draft is left behind."""
	from xpos.api.invoices import save_draft_invoice

	data = frappe.parse_json(data) if isinstance(data, str) else data
	phone = (phone or "").strip() or None
	address = (address or "").strip() or None
	if not phone or not address:
		frappe.throw(_("A delivery order needs the customer's phone and address."))
	data["xpos_order_type"] = "Delivery"
	data["xpos_contact_phone"] = phone
	data["xpos_delivery_address"] = address
	saved = save_draft_invoice(data)
	name = saved.get("name") if isinstance(saved, dict) else saved
	doc = frappe.get_doc(DOCTYPE, name)
	doc.xpos_contact_phone = phone
	doc.xpos_delivery_address = address
	from xpos.api.zones import parse_location

	loc = parse_location(location)
	if loc:
		doc.xpos_delivery_location = loc
		if doc.customer:
			frappe.db.set_value("Customer", doc.customer, "xpos_delivery_location", loc)
	doc.save()
	_save_contact(doc.customer, phone, address)
	return dispatch(name, driver)


@frappe.whitelist()
def get_customer_contact(customer: str) -> dict:
	"""Phone and address shown (and editable) in the 'out with a driver' window."""
	from xpos.api.restaurant import _fill_delivery_contact

	probe = frappe._dict(customer=customer, xpos_contact_phone=None, xpos_delivery_address=None)
	_fill_delivery_contact(probe)
	return {
		"phone": probe.xpos_contact_phone or "",
		"address": probe.xpos_delivery_address or "",
		"location": frappe.db.get_value("Customer", customer, "xpos_delivery_location") or "",
	}


@frappe.whitelist()
def get_out_orders(pos_profile: str | None = None) -> list[dict]:
	"""Orders still out with drivers (what each driver must hand in). A cashier sees the orders
	they sent out (only they settle them with the driver); a manager sees all of the till's."""
	filters = {"docstatus": 0, "xpos_delivery_status": "Out"}
	if pos_profile:
		filters["pos_profile"] = pos_profile
	rows = frappe.get_all(DOCTYPE, filters=filters, fields=["name", "xpos_dispatched_by"], order_by="xpos_dispatched_at asc")
	mine = _is_manager()
	names = [r.name for r in rows if mine or (r.xpos_dispatched_by or frappe.session.user) == frappe.session.user]
	out = []
	for n in names:
		doc = frappe.get_doc(DOCTYPE, n)
		row = _summary(doc)
		by = doc.get("xpos_dispatched_by")
		if by and by != frappe.session.user:
			row["sent_by"] = frappe.db.get_value("User", by, "full_name") or by
		out.append(row)
	return out


@frappe.whitelist()
def get_payment_methods(pos_profile: str) -> list[dict]:
	"""The methods a delivery can be paid with on this till (cash first)."""
	profile = frappe.get_cached_doc("POS Profile", pos_profile)
	rows = [
		{"mode": p.mode_of_payment, "type": frappe.db.get_value("Mode of Payment", p.mode_of_payment, "type") or ""}
		for p in profile.payments
	]
	return sorted(rows, key=lambda r: r["type"] != "Cash")


@frappe.whitelist(methods=["POST"])
def settle(invoices, pos_opening_shift: str) -> dict:
	"""The driver is back (or the customer paid online): each order is paid now, into this cashier's
	shift. ``invoices`` is a list of names (cash) or of ``{"name", "mode"}`` (InstaPay, Visa, ...)."""
	invoices = frappe.parse_json(invoices) if isinstance(invoices, str) else (invoices or [])
	if not invoices:
		frappe.throw(_("Choose the orders to settle."))
	modes = {}
	names = []
	for row in invoices:
		if isinstance(row, dict):
			names.append(row.get("name"))
			if row.get("mode"):
				modes[row.get("name")] = row.get("mode")
		else:
			names.append(row)
	invoices = [n for n in names if n]
	shift = frappe.db.get_value(
		"POS Opening Shift", pos_opening_shift, ["name", "status", "pos_profile", "user", "docstatus"], as_dict=True
	)
	if not shift or shift.status != "Open" or cint(shift.docstatus) != 1:
		frappe.throw(_("Open a shift first."))
	profile = frappe.get_cached_doc("POS Profile", shift.pos_profile)
	cash_mode = next(
		(p.mode_of_payment for p in profile.payments if frappe.db.get_value("Mode of Payment", p.mode_of_payment, "type") == "Cash"),
		None,
	) or _get_default_pos_payment_mode(profile)

	settled, total, cash_total = [], 0.0, 0.0
	for name in invoices:
		doc = frappe.get_doc(DOCTYPE, name)
		by = doc.get("xpos_dispatched_by")
		if by and by != shift.user and not _is_manager():
			frappe.throw(
				_("Order {0} was sent out by {1}; only they can settle it.").format(
					name, frappe.db.get_value("User", by, "full_name") or by
				)
			)
		if doc.docstatus != 0 or doc.get("xpos_delivery_status") != "Out":
			continue
		if not frappe.has_permission(DOCTYPE, "submit", doc):
			frappe.throw(_("Not permitted"), frappe.PermissionError)
		doc.is_pos = 1
		doc.pos_profile = shift.pos_profile
		if doc.meta.has_field("pos_opening_shift"):
			doc.pos_opening_shift = shift.name
		doc.set_posting_time = 1
		doc.posting_date = frappe.utils.today()
		doc.posting_time = frappe.utils.nowtime()
		_mark_xpos_delivery_charges_managed(doc)
		doc.calculate_taxes_and_totals()
		amount = flt(doc.rounded_total or doc.grand_total)
		mode = modes.get(name) or cash_mode
		if mode not in {p.mode_of_payment for p in profile.payments}:
			frappe.throw(_("{0} is not a payment method of this till.").format(mode))
		doc.set("payments", [])
		doc.append("payments", {"mode_of_payment": mode, "amount": amount})
		doc.xpos_delivery_status = "Settled"
		doc.xpos_settled_at = now_datetime()
		doc.calculate_taxes_and_totals()
		doc.save()
		doc.submit()
		settled.append(doc.name)
		total += amount
		if mode == cash_mode:
			cash_total += amount
	return {"settled": settled, "total": total, "cash": cash_total}


def _is_manager() -> bool:
	return bool({"System Manager", "Restaurant Manager"} & set(frappe.get_roles()))


def assert_no_out_orders(pos_profile: str | None, user: str | None = None) -> None:
	"""Called before a shift closes: every order this cashier sent out must be settled first
	(another cashier's drivers don't block this shift)."""
	if not pos_profile:
		return
	filters = {"docstatus": 0, "xpos_delivery_status": "Out", "pos_profile": pos_profile}
	rows = frappe.get_all(
		DOCTYPE,
		filters=filters,
		fields=["name", "xpos_driver", "grand_total", "xpos_dispatched_by", "owner"],
	)
	if user:
		# Orders sent out before we kept who dispatched them belong to whoever rang them up.
		rows = [r for r in rows if (r.xpos_dispatched_by or r.owner) == user]
	if not rows:
		return
	by_driver: dict[str, list] = {}
	for r in rows:
		name = frappe.db.get_value("Delivery Driver", r.xpos_driver, "driver_name") or _("No driver")
		by_driver.setdefault(name, []).append(r)
	lines = "<br>".join(
		f"{d}: {len(v)} — {sum(flt(x.grand_total) for x in v):.2f}" for d, v in by_driver.items()
	)
	frappe.throw(
		_("{0} delivery order(s) are still out with drivers. Settle them before closing the shift.").format(len(rows))
		+ "<br>"
		+ lines,
		title=_("Settle the drivers first"),
	)


@frappe.whitelist()
def driver_report(
	from_date: str | None = None, to_date: str | None = None, pos_profile: str | None = None, branch: str | None = None
) -> dict:
	"""Per driver for a period: orders, money by payment method, what is still out, fees kept by
	external drivers and the average time from leaving to settling."""
	from frappe.utils import getdate, time_diff_in_seconds, today

	from xpos.xpos_restaurant.access import require

	require(
		"delivery",
		False,
		lambda: bool(set(frappe.get_roles()) & {"System Manager", "Restaurant Manager", "Accounts Manager", "Sales Manager"}),
		_("Only a manager can see the drivers report."),
	)
	from_date = getdate(from_date or today())
	to_date = getdate(to_date or from_date)
	filters = {
		"xpos_driver": ["is", "set"],
		"docstatus": ["<", 2],
		"xpos_dispatched_at": ["between", [f"{from_date} 00:00:00", f"{to_date} 23:59:59"]],
	}
	from xpos.xpos_restaurant.branches import branch_profiles, check_branch, user_branches

	if branch:
		check_branch(branch)
		filters["pos_profile"] = ["in", branch_profiles(branch) or [""]]
	elif user_branches() is not None:
		filters["pos_profile"] = ["in", [p for b in user_branches() for p in branch_profiles(b)] or [""]]
	if pos_profile:
		filters["pos_profile"] = pos_profile
	invoices = frappe.get_all(
		DOCTYPE,
		filters=filters,
		fields=[
			"name", "xpos_driver", "docstatus", "xpos_delivery_status", "grand_total", "rounded_total",
			"xpos_driver_fee", "xpos_dispatched_at", "xpos_settled_at", "customer_name", "pos_delivery_charges_rate",
		],
		order_by="xpos_dispatched_at asc",
	)
	payments = {}
	settled_names = [i.name for i in invoices if i.docstatus == 1]
	if settled_names:
		for p in frappe.get_all(
			"Sales Invoice Payment",
			filters={"parent": ["in", settled_names], "parenttype": DOCTYPE},
			fields=["parent", "mode_of_payment", "amount"],
		):
			payments.setdefault(p.parent, []).append(p)

	drivers: dict[str, dict] = {}
	for inv in invoices:
		d = drivers.get(inv.xpos_driver)
		if not d:
			info = frappe.db.get_value(
				"Delivery Driver", inv.xpos_driver, ["driver_name", "phone", "driver_type", "branch"], as_dict=True
			) or {}
			d = drivers[inv.xpos_driver] = {
				"driver": inv.xpos_driver,
				"driver_name": info.get("driver_name") or inv.xpos_driver,
				"phone": info.get("phone"),
				"driver_type": info.get("driver_type") or "Shop",
				"branch": info.get("branch"),
				"orders": 0,
				"total": 0.0,
				"by_method": {},
				"out_count": 0,
				"out_amount": 0.0,
				"driver_fees": 0.0,
				"shop_fees": 0.0,
				"_minutes": [],
				"returned": 0,
			}
		if inv.xpos_delivery_status == "Returned":
			d["returned"] += 1  # never paid: not in the money
			continue
		amount = flt(inv.rounded_total or inv.grand_total)
		d["orders"] += 1
		d["total"] += amount
		d["driver_fees"] += flt(inv.xpos_driver_fee)
		d["shop_fees"] += flt(inv.pos_delivery_charges_rate)
		if inv.docstatus == 0 and inv.xpos_delivery_status == "Out":
			d["out_count"] += 1
			d["out_amount"] += amount
		for p in payments.get(inv.name, []):
			d["by_method"][p.mode_of_payment] = d["by_method"].get(p.mode_of_payment, 0.0) + flt(p.amount)
		if inv.xpos_dispatched_at and inv.xpos_settled_at:
			d["_minutes"].append(time_diff_in_seconds(inv.xpos_settled_at, inv.xpos_dispatched_at) / 60)

	rows = []
	for d in drivers.values():
		mins = d.pop("_minutes")
		d["avg_minutes"] = round(sum(mins) / len(mins)) if mins else None
		rows.append(d)
	rows.sort(key=lambda r: -r["total"])
	totals = {
		"orders": sum(r["orders"] for r in rows),
		"total": sum(r["total"] for r in rows),
		"out_amount": sum(r["out_amount"] for r in rows),
		"driver_fees": sum(r["driver_fees"] for r in rows),
		"returned": sum(r.get("returned", 0) for r in rows),
		"by_method": {},
	}
	for r in rows:
		for m, v in r["by_method"].items():
			totals["by_method"][m] = totals["by_method"].get(m, 0.0) + v
	return {"from_date": str(from_date), "to_date": str(to_date), "drivers": rows, "totals": totals}


# ------------------------------------------------- orders waiting to go out (cashier's badges)


def _kitchen_state(order_ref: str, rows: list) -> dict:
	"""When the order last went to the kitchen, and whether anything was added since."""
	from xpos.api.kitchen import get_sent_quantities

	sent_at = frappe.db.get_value(
		"Kitchen Order", {"order_ref": order_ref}, "creation", order_by="creation desc"
	)
	sent = {(r.item_code, r.notes or ""): flt(r.qty) for r in get_sent_quantities(order_ref)} if sent_at else {}
	wanted: dict = {}
	for r in rows:
		key = (r["item_code"], r.get("notes") or "")
		wanted[key] = wanted.get(key, 0) + flt(r["qty"])
	keys = set(wanted) | set(sent)
	changed = any(abs(wanted.get(k, 0) - sent.get(k, 0)) > 0.0001 for k in keys)
	return {"kitchen_sent_at": str(sent_at) if sent_at else None, "kitchen_pending": bool(changed)}


def _kitchen_rows(doc) -> list[dict]:
	rows = []
	for it in doc.items:
		if it.get("xpos_modifier_of") or flt(it.qty) <= 0:
			continue
		rows.append(
			{
				"item_code": it.item_code,
				"item_name": it.get("local_item_name") or it.item_name,
				"item_group": it.item_group,
				"qty": flt(it.qty),
				"uom": it.uom,
				"notes": (it.get("additional_notes") or "").strip() or None,
			}
		)
	return rows


@frappe.whitelist()
def get_waiting_orders(pos_profile: str, kind: str = "web") -> list[dict]:
	"""Orders that have not gone out with a driver yet: 'web' = online/WhatsApp orders,
	'phone' = delivery orders the cashier took by phone and saved."""
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	meta = frappe.get_meta(DOCTYPE)
	if not meta.has_field("xpos_source"):
		return []
	filters = {"docstatus": 0, "pos_profile": pos_profile}
	if meta.has_field("xpos_placed"):
		filters["xpos_placed"] = 0  # taken already: it is in the active orders
	pickups = meta.has_field("xpos_pickup")
	if kind == "phone":
		filters["xpos_source"] = ("!=", "WhatsApp")
		if pickups:
			filters["xpos_order_type"] = ["in", ["Delivery", "Takeaway"]]
		else:
			filters["xpos_order_type"] = "Delivery"
	elif kind == "scheduled":
		if not pickups:
			return []
		filters["xpos_pickup"] = 1
		filters["xpos_order_type"] = "Takeaway"
	else:
		filters["xpos_source"] = "WhatsApp"
	fields = ["name", "customer_name", "grand_total", "creation", "xpos_order_type", "xpos_contact_phone", "xpos_delivery_address", "xpos_delivery_status", "xpos_source", "pos_notes"]
	if pickups:
		fields += ["xpos_pickup", "xpos_pickup_at"]
	rows = frappe.get_all(DOCTYPE, filters=filters, fields=fields, order_by="creation desc", limit=100)
	from xpos.api import online_hours
	from xpos.xpos_restaurant.branches import profile_branch

	before = online_hours.show_before(profile_branch(pos_profile))
	now = frappe.utils.now_datetime()
	out = []
	for r in rows:
		if r.xpos_delivery_status in ("Out", "Settled", "Returned"):
			continue  # with a driver (drivers' settlement) or brought back (owner's returned orders)
		pickup = bool(pickups and r.get("xpos_pickup") and r.xpos_order_type == "Takeaway")
		if kind == "phone" and r.xpos_order_type == "Takeaway" and not pickup:
			continue  # a takeaway held at the cashier is a draft, not a waiting order
		# A pickup shows to the cashier only shortly before its time (until then: "scheduled").
		r["due_at"] = str(frappe.utils.get_datetime(r.xpos_pickup_at) - timedelta(minutes=before)) if pickup and r.get("xpos_pickup_at") else ""
		scheduled = pickup and r["due_at"] and frappe.utils.get_datetime(r["due_at"]) > now
		if (kind == "scheduled") != bool(scheduled):
			continue
		doc = frappe.get_doc(DOCTYPE, r.name)
		r.update(_kitchen_state(r.name, _kitchen_rows(doc)))
		out.append(r)
	return out


@frappe.whitelist(methods=["POST"])
def send_order_to_kitchen(name: str, pos_profile: str) -> dict:
	"""From the cashier's badge: send a waiting order (or what was added to it) to the kitchen."""
	from xpos.api.kitchen import get_sent_quantities, submit_kitchen_order
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.docstatus != 0 or doc.pos_profile != pos_profile:
		frappe.throw(_("This order is not open on this till."))
	rows = _kitchen_rows(doc)
	sent = {(r.item_code, r.notes or ""): flt(r.qty) for r in get_sent_quantities(name)}
	wanted: dict = {}
	for r in rows:
		key = (r["item_code"], r["notes"] or "")
		if key in wanted:
			wanted[key]["qty"] += r["qty"]
		else:
			wanted[key] = dict(r)
	delta = []
	for key, r in wanted.items():
		diff = round(r["qty"] - sent.get(key, 0), 3)
		if diff:
			delta.append({**r, "qty": diff})
	for key, qty in sent.items():
		if qty > 0 and key not in wanted:
			delta.append({"item_code": key[0], "item_name": key[0], "qty": -qty, "notes": key[1] or None})
	if doc.meta.has_field("xpos_placed") and not doc.get("xpos_placed"):
		from xpos.xpos_restaurant.cashier_rules import actor

		values = {"xpos_placed": 1}  # taken by the cashier: an active order now
		if doc.meta.has_field("xpos_placed_by"):
			values["xpos_placed_by"] = actor()
		doc.db_set(values, update_modified=False)
	if not delta:
		return {"nothing": True, **_kitchen_state(name, rows)}
	tickets = submit_kitchen_order(
		{
			"client_uuid": f"{name}-{frappe.generate_hash(length=8)}",
			"pos_profile": pos_profile,
			"order_ref": name,
			"order_type": doc.get("xpos_order_type") or "Delivery",
			"customer_name": doc.customer_name,
			"contact_phone": doc.get("xpos_contact_phone") or "",
			"notes": doc.get("pos_notes") or "",
			"source": "WhatsApp" if doc.get("xpos_source") == "WhatsApp" else "POS",
			"cashier": frappe.session.user,
			"items": delta,
		}
	)
	return {"tickets": tickets, **_kitchen_state(name, rows)}


@frappe.whitelist(methods=["POST"])
def cancel_waiting_order(name: str, pos_profile: str) -> dict:
	"""Cancel a waiting order from the cashier's badge — only before it went to the kitchen.
	The order is kept in Deleted Documents, so the owner can still see what was cancelled."""
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.docstatus != 0 or doc.pos_profile != pos_profile:
		frappe.throw(_("This order is not open on this till."))
	if doc.get("xpos_delivery_status") in ("Out", "Settled"):
		frappe.throw(_("This order is already out with a driver."))
	if frappe.db.exists("Kitchen Order", {"order_ref": name}):
		frappe.throw(_("This order already went to the kitchen, so it can't be cancelled here."))
	frappe.delete_doc(DOCTYPE, name, ignore_permissions=True, force=True)
	return {"ok": True}


# ---------------------------------------------------------------------------------------------
# An order the customer did not take: the driver brings it back.
# ---------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def return_order(invoice: str, reason: str) -> dict:
	"""The driver brought the order back. It was never paid and nothing left the stock (the sale is
	still a draft), so the stock stays as it was; the order waits for the owner on the web
	(sold to someone else, or parts wasted). Safe to send twice."""
	from xpos.xpos_restaurant.cashier_rules import actor

	reason = (reason or "").strip()[:500]
	if not reason:
		frappe.throw(_("Write why the order came back."))
	doc = frappe.get_doc(DOCTYPE, invoice)
	if doc.get("xpos_delivery_status") == "Returned":
		return {"name": doc.name, "duplicate": True}
	if doc.docstatus != 0 or doc.get("xpos_delivery_status") != "Out":
		frappe.throw(_("Order {0} is not out with a driver.").format(doc.name))
	who = actor()
	by = doc.get("xpos_dispatched_by")
	if by and by != who and not _is_manager():
		frappe.throw(_("Order {0} was sent out by {1}; only they can return it.").format(doc.name, frappe.db.get_value("User", by, "full_name") or by))
	doc.db_set(
		{
			"xpos_delivery_status": "Returned",
			"xpos_return_reason": reason,
			"xpos_returned_at": now_datetime(),
			"xpos_returned_by": who,
		}
	)
	# The kitchen screens forget it.
	frappe.db.sql(
		"update `tabKitchen Order` set status = 'Served' where order_ref = %s and status in ('New','Preparing','Ready')",
		doc.name,
	)
	return {"name": doc.name}


def _may_resolve() -> bool:
	from xpos.xpos_restaurant.owner import is_owner

	return is_owner() or _is_manager()


@frappe.whitelist()
def get_returned_orders(branch: str | None = None, pending_only: int = 1, from_date: str | None = None, to_date: str | None = None) -> list[dict]:
	"""Returned orders for the owner / manager: who, why, which driver, the items (to decide)."""
	if not _may_resolve():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	from xpos.xpos_restaurant.branches import branch_profiles, check_branch, user_branches

	filters = {"xpos_delivery_status": "Returned", "docstatus": 0}
	if cint(pending_only):
		filters["xpos_return_result"] = ["in", ["", None]]
	if from_date or to_date:
		filters["xpos_returned_at"] = ["between", [f"{from_date or '2000-01-01'} 00:00:00", f"{to_date or '2999-12-31'} 23:59:59"]]
	if branch:
		check_branch(branch)
		filters["pos_profile"] = ["in", branch_profiles(branch) or [""]]
	elif user_branches() is not None:
		filters["pos_profile"] = ["in", [p for b in user_branches() for p in branch_profiles(b)] or [""]]
	out = []
	for name in frappe.get_all(DOCTYPE, filters=filters, pluck="name", order_by="xpos_returned_at desc", limit_page_length=200):
		doc = frappe.get_doc(DOCTYPE, name)
		row = _summary(doc)
		row.update(
			{
				"reason": doc.get("xpos_return_reason"),
				"returned_at": str(doc.get("xpos_returned_at") or ""),
				"returned_by": frappe.db.get_value("User", doc.get("xpos_returned_by"), "full_name") if doc.get("xpos_returned_by") else "",
				"result": doc.get("xpos_return_result") or "",
				"waste_entry": doc.get("xpos_waste_entry") or "",
				"pos_profile": doc.pos_profile,
			}
		)
		row["items"] = [
			{
				"row": i.name,
				"item_code": i.item_code,
				"item_name": i.item_name,
				"qty": flt(i.qty),
				"stock": bool(frappe.db.get_value("Item", i.item_code, "is_stock_item")) or bool(frappe.db.exists("Product Bundle", {"new_item_code": i.item_code})),
			}
			for i in doc.items
		]
		out.append(row)
	return out


def _waste_rows(doc, waste: list) -> list[dict]:
	"""What leaves the stock for the chosen lines: a recipe (Product Bundle) by its materials, a
	stock item itself; a service line nothing."""
	chosen = {}
	for w in waste or []:
		qty = flt(w.get("qty"))
		if w.get("row") and qty > 0:
			chosen[w.get("row")] = qty
	rows: dict[tuple, float] = {}
	warehouse_default = doc.get("set_warehouse") or frappe.db.get_value("POS Profile", doc.pos_profile, "warehouse")
	for item in doc.items:
		qty = chosen.get(item.name)
		if not qty:
			continue
		qty = min(qty, flt(item.qty))
		warehouse = item.get("warehouse") or warehouse_default
		bundle = frappe.db.get_value("Product Bundle", {"new_item_code": item.item_code, "disabled": 0}, "name")
		if bundle:
			for b in frappe.get_all("Product Bundle Item", filters={"parent": bundle}, fields=["item_code", "qty"]):
				if frappe.db.get_value("Item", b.item_code, "is_stock_item"):
					key = (b.item_code, warehouse)
					rows[key] = rows.get(key, 0) + flt(b.qty) * qty
		elif frappe.db.get_value("Item", item.item_code, "is_stock_item"):
			key = (item.item_code, warehouse)
			rows[key] = rows.get(key, 0) + qty * flt(item.conversion_factor or 1)
	return [{"item_code": k[0], "s_warehouse": k[1], "qty": v} for k, v in rows.items() if v > 0]


@frappe.whitelist(methods=["POST"])
def resolve_returned(invoice: str, action: str, waste=None) -> dict:
	"""Owner / manager: the returned order was sold to another customer (left as it is), or parts of
	it are waste (only the chosen lines and quantities leave the stock, as a Material Issue)."""
	if not _may_resolve():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	doc = frappe.get_doc(DOCTYPE, invoice)
	if doc.get("xpos_delivery_status") != "Returned" or doc.docstatus != 0:
		frappe.throw(_("Order {0} is not a returned order.").format(invoice))
	if doc.get("xpos_return_result"):
		return {"name": doc.name, "result": doc.xpos_return_result, "waste_entry": doc.get("xpos_waste_entry")}
	if action == "Resold":
		doc.db_set("xpos_return_result", "Resold")
		return {"name": doc.name, "result": "Resold"}
	if action != "Wasted":
		frappe.throw(_("Choose what happened to the order."))
	from xpos.xpos_restaurant.owner import is_owner

	if not is_owner():
		frappe.throw(_("Only the owner can write off waste."), frappe.PermissionError)
	waste = frappe.parse_json(waste) if isinstance(waste, str) else (waste or [])
	rows = _waste_rows(doc, waste)
	entry = None
	if rows:
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Issue",
				"purpose": "Material Issue",
				"company": doc.company,
				"remarks": _("Waste of returned delivery order {0}: {1}").format(doc.name, doc.get("xpos_return_reason") or ""),
				"items": [
					{**r, "allow_zero_valuation_rate": 1}
					for r in rows
				],
			}
		)
		se.insert(ignore_permissions=True)
		se.submit()
		entry = se.name
	doc.db_set({"xpos_return_result": "Wasted", "xpos_waste_entry": entry})
	return {"name": doc.name, "result": "Wasted", "waste_entry": entry}


# ---------------------------------------------------------------------------------------------
# Active orders: dine-in and delivery orders placed (sent to the kitchen, priced bill printed) and
# not paid / not out with a driver yet, plus the online orders the cashier took.
# ---------------------------------------------------------------------------------------------


@frappe.whitelist()
def get_active_orders(pos_profile: str, for_user: str | None = None) -> list[dict]:
	# for_user: only keys the till's kept copy per user (the list is always for the signed-in user).
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	meta = frappe.get_meta(DOCTYPE)
	if not meta.has_field("xpos_order_type"):
		return []
	fields = ["name", "customer", "customer_name", "grand_total", "total_qty", "creation", "modified", "xpos_order_type", "xpos_table"]
	for f in ("xpos_source", "xpos_contact_phone", "xpos_delivery_address", "xpos_delivery_status", "xpos_placed_by", "owner", "xpos_pickup", "xpos_pickup_at", "pos_notes"):
		if meta.has_field(f):
			fields.append(f)
	filters = {"docstatus": 0, "pos_profile": pos_profile, "is_return": 0}
	if meta.has_field("xpos_placed"):
		filters["xpos_placed"] = 1  # placed by the cashier (or an online order taken)
	else:
		filters["xpos_order_type"] = ["in", ["Dine In", "Delivery"]]
	rows = frappe.get_all(
		DOCTYPE,
		filters=filters,
		fields=fields,
		order_by="creation asc",
		limit_page_length=300,
	)
	# Pickups kept for later (not in the kitchen yet) are listed too, marked as scheduled, so the
	# cashier always finds them.
	if meta.has_field("xpos_pickup") and meta.has_field("xpos_placed"):
		later = frappe.get_all(
			DOCTYPE,
			filters={"docstatus": 0, "pos_profile": pos_profile, "is_return": 0, "xpos_placed": 0, "xpos_pickup": 1},
			fields=fields,
			order_by="xpos_pickup_at asc",
			limit_page_length=100,
		)
		for r in later:
			r["scheduled"] = 1
		rows += later
	rows = [r for r in rows if (r.get("xpos_delivery_status") or "") not in ("Out", "Settled", "Returned")]
	# The branch may keep each cashier to their own active orders (off: all of the till's, shared).
	from xpos.xpos_restaurant.branches import profile_branch

	branch = profile_branch(pos_profile)
	if (
		branch
		and frappe.get_meta("Branch").has_field("xpos_active_own")
		and cint(frappe.db.get_value("Branch", branch, "xpos_active_own"))
		and not _is_manager()
	):
		from xpos.xpos_restaurant.owner import is_owner

		if not is_owner():
			me = frappe.session.user
			rows = [r for r in rows if r.get("scheduled") or (r.get("xpos_placed_by") or r.get("owner")) == me]
	return rows


@frappe.whitelist()
def scheduled_count(pos_profile: str) -> int:
	"""Pickups kept for later on this till (shown when a shift closes: they stay and come up in
	the next shift at their time)."""
	meta = frappe.get_meta(DOCTYPE)
	if not (meta.has_field("xpos_pickup") and meta.has_field("xpos_placed")):
		return 0
	return frappe.db.count(DOCTYPE, {"docstatus": 0, "pos_profile": pos_profile, "is_return": 0, "xpos_placed": 0, "xpos_pickup": 1})


def assert_no_active_orders(pos_profile: str | None, user: str | None) -> None:
	"""Called before a shift closes: the orders this cashier placed or took (sent to the kitchen)
	must be finished first: paid, out with a driver, returned or deleted."""
	if not pos_profile or not user:
		return
	meta = frappe.get_meta(DOCTYPE)
	if not meta.has_field("xpos_placed"):
		return
	fields = ["name", "customer_name", "grand_total", "xpos_order_type", "xpos_table", "owner"]
	for f in ("xpos_delivery_status", "xpos_placed_by"):
		if meta.has_field(f):
			fields.append(f)
	rows = frappe.get_all(DOCTYPE, filters={"docstatus": 0, "pos_profile": pos_profile, "xpos_placed": 1}, fields=fields)
	mine = [
		r
		for r in rows
		if (r.get("xpos_delivery_status") or "") not in ("Out", "Settled", "Returned")
		and (r.get("xpos_placed_by") or r.owner) == user
	]
	if not mine:
		return
	lines = "<br>".join(
		f"• {r.xpos_table or r.customer_name} — {flt(r.grand_total):g}" for r in mine[:20]
	)
	frappe.throw(
		_("{0} active order(s) are still open: pay them, send them out with a driver or delete them before closing the shift.").format(len(mine))
		+ "<br>"
		+ lines,
		title=_("Finish the active orders first"),
	)


@frappe.whitelist(methods=["POST"])
def claim_web_order(name: str, pos_profile: str) -> dict:
	"""Pressing Pay on an online order nobody took yet: it is taken here first (before the kitchen
	paper), so two cashiers pressing at the same second never take it twice."""
	from xpos.api.profiles import user_may_use_profile
	from xpos.utils import read_latest_on_lock
	from xpos.xpos_restaurant.cashier_rules import actor

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	read_latest_on_lock()
	frappe.db.get_value(DOCTYPE, name, "name", for_update=True)
	row = frappe.db.get_value(DOCTYPE, name, ["docstatus", "pos_profile", "xpos_placed", "xpos_placed_by", "owner"], as_dict=True)
	if not row or row.docstatus == 2:
		frappe.throw(_("This order was cancelled."))
	me = actor()
	if row.docstatus == 1 or (row.xpos_placed and (row.xpos_placed_by or "") != me):
		who = frappe.db.get_value("User", row.xpos_placed_by, "full_name") if row.xpos_placed_by else ""
		frappe.throw(_("This order was already taken by {0}.").format(who or _("another cashier")))
	if row.pos_profile != pos_profile:
		frappe.throw(_("This order is not open on this till."))
	if not row.xpos_placed:
		frappe.db.set_value(DOCTYPE, name, {"xpos_placed": 1, "xpos_placed_by": me}, update_modified=False)
	return {"ok": 1}
