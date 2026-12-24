# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Kitchen tickets (KOT): sending cart items to kitchen stations and running the kitchen screen."""

import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, flt, now_datetime

from xpos.api.profiles import user_may_use_profile
from xpos.xpos_restaurant.doctype.kitchen_order.kitchen_order import next_ticket_no

ACTIVE_STATUSES = ("New", "Preparing", "Ready")
ALL_STATUSES = ("New", "Preparing", "Ready", "Served", "Cancelled")
ORDER_TYPES = ("", "Takeaway", "Delivery", "Dine In")
SOURCES = ("POS", "WhatsApp", "Other")
DEFAULT_STATION = "Kitchen"


def _parse(data):
	if isinstance(data, str):
		data = json.loads(data or "{}")
	return frappe._dict(data or {})


def _check_kitchen_read():
	if not frappe.has_permission("Kitchen Order", "read"):
		frappe.throw(_("Not permitted to view kitchen orders"), frappe.PermissionError)


def _station_fields() -> list[str]:
	extra = [f for f in ("branch", "label") if frappe.get_meta("Kitchen Station").has_field(f)]
	return ["name", "company", "is_default", "print_mode", "copies", *extra]


def _active_stations(company: str | None) -> list[dict]:
	"""Enabled stations of the company, plus stations not tied to any company."""
	stations = frappe.get_all(
		"Kitchen Station",
		filters={"disabled": 0},
		fields=_station_fields(),
		order_by="is_default desc, creation asc",
	)
	return [s for s in stations if not s.get("company") or s.get("company") == company]


def _ensure_default_station(company: str | None) -> dict:
	"""A site without stations still gets a working kitchen: one default station is created on first use."""
	if not frappe.db.exists("Kitchen Station", DEFAULT_STATION):
		station = frappe.get_doc(
			{
				"doctype": "Kitchen Station",
				"station_name": DEFAULT_STATION,
				"is_default": 1,
				"print_mode": "Print Station",
				"copies": 1,
			}
		)
		station.insert(ignore_permissions=True)
	return frappe.db.get_value(
		"Kitchen Station", DEFAULT_STATION, ["name", "is_default", "print_mode", "copies"], as_dict=True
	)


def _group_station_map(stations: list[dict]) -> list[tuple[int, int, str]]:
	"""(lft, rgt, station) for every item group a station claims, narrowest first."""
	ranges = []
	for station in stations:
		groups = frappe.get_all(
			"Kitchen Station Item Group",
			filters={"parent": station["name"], "parenttype": "Kitchen Station"},
			pluck="item_group",
		)
		for group in groups:
			lft, rgt = frappe.db.get_value("Item Group", group, ["lft", "rgt"]) or (None, None)
			if lft is not None:
				ranges.append((cint(lft), cint(rgt), station["name"], cint(station.get("is_default"))))
	# Narrowest group first; a group claimed by the main section and another goes to the other one.
	ranges.sort(key=lambda r: (r[1] - r[0], r[3]))
	return [(lft, rgt, name) for lft, rgt, name, _d in ranges]


def _branch_rows(station: str) -> dict[str, dict]:
	"""{branch: its printer} for a section set per branch (empty: the section is in every branch)."""
	if not frappe.db.exists("DocType", "Kitchen Station Branch"):
		return {}
	rows = frappe.get_all(
		"Kitchen Station Branch",
		filters={"parent": station, "parenttype": "Kitchen Station"},
		fields=["branch", "printer_ip", "printer_port", "paper_width", "copies"],
	)
	return {r.branch: r for r in rows}


def _till_branch(pos_profile: str | None) -> str | None:
	return frappe.db.get_value("POS Profile", pos_profile, "xpos_branch") if pos_profile else None


def stations_in_branch(company: str | None, branch: str | None) -> list[dict]:
	"""The sections a branch has: its own (Other settings > Kitchen sections); before it has its
	own, the shared ones set for it or not set per branch at all."""
	stations = _active_stations(company)
	if not branch:
		return [s for s in stations if not s.get("branch")] or stations
	own = [s for s in stations if s.get("branch") == branch]
	if own:
		return own
	return [s for s in stations if not s.get("branch") and (not (rows := _branch_rows(s["name"])) or branch in rows)]


def _receipt_of(pos_profile: str | None) -> frappe._dict:
	receipt = (
		frappe.db.get_value(
			"POS Profile",
			pos_profile,
			["xpos_receipt_printer_ip", "xpos_receipt_printer_port", "xpos_receipt_paper_width"],
			as_dict=True,
		)
		if pos_profile
		else None
	) or {}
	return frappe._dict(
		printer_ip=receipt.get("xpos_receipt_printer_ip"),
		printer_port=receipt.get("xpos_receipt_printer_port"),
		paper_width=receipt.get("xpos_receipt_paper_width"),
		copies=1,
	)


def _branch_section_printer(station: dict, pos_profile: str | None) -> frappe._dict:
	"""Where a branch's own section prints: its printer, else the branch's main kitchen printer;
	with neither, nothing when the kitchen screen is on, otherwise the cashier's receipt printer."""
	ip = (station.get("printer_ip") or "").strip()
	if ip:
		return frappe._dict(print_mode="Cashier Device", copies=station.get("copies"), printer_ip=ip, printer_port=station.get("printer_port"), paper_width=station.get("paper_width"))
	main = frappe.db.get_value(
		"Kitchen Station",
		{"branch": station.get("branch"), "is_default": 1},
		["printer_ip", "printer_port", "paper_width"],
		as_dict=True,
	) or {}
	if (main.get("printer_ip") or "").strip():
		return frappe._dict(print_mode="Cashier Device", copies=station.get("copies"), printer_ip=main.printer_ip.strip(), printer_port=main.printer_port, paper_width=main.paper_width)
	if pos_profile and cint(frappe.db.get_value("POS Profile", pos_profile, "xpos_kitchen_screen")):
		return frappe._dict(print_mode="None", copies=1, printer_ip="", printer_port=9100, paper_width="80mm")
	r = _receipt_of(pos_profile)
	return frappe._dict(print_mode="Cashier Device", copies=station.get("copies"), printer_ip=(r.printer_ip or "").strip(), printer_port=r.printer_port, paper_width=r.paper_width)


def station_label(name: str | None) -> str:
	if not name:
		return ""
	if frappe.get_meta("Kitchen Station").has_field("label"):
		return frappe.db.get_value("Kitchen Station", name, "label") or name
	return name


def route_items(items: list[dict], company: str | None, pos_profile: str | None = None) -> dict[str, list[dict]]:
	"""Split ticket rows by kitchen section, using each section's item groups (the till's branch's
	sections only; a section the branch doesn't have sends its items to the branch's main one)."""
	stations = stations_in_branch(company, _till_branch(pos_profile))
	if not stations:
		# No sections in this branch: one ticket on the default section, printed at the cashier.
		stations = [s for s in _active_stations(company) if not s.get("branch")][:1] or [_ensure_default_station(company)]

	default = next((s["name"] for s in stations if s.get("is_default")), stations[0]["name"])
	ranges = _group_station_map(stations)

	routed: dict[str, list[dict]] = {}
	for row in items:
		station = default
		group = row.get("item_group") or (
			frappe.db.get_value("Item", row.get("item_code"), "item_group") if row.get("item_code") else None
		)
		if group and ranges:
			lft = frappe.db.get_value("Item Group", group, "lft")
			if lft is not None:
				for g_lft, g_rgt, name in ranges:
					if g_lft <= cint(lft) <= g_rgt:
						station = name
						break
		routed.setdefault(station, []).append(row)
	return routed


def _ticket_dict(doc) -> dict:
	fields = ["print_mode", "copies", "printer_ip", "printer_port", "paper_width"]
	own_branch = frappe.get_meta("Kitchen Station").has_field("branch")
	station = (
		frappe.db.get_value("Kitchen Station", doc.kitchen_station, fields + (["branch", "label"] if own_branch else []), as_dict=True)
		or frappe._dict()
	)
	label = station.get("label") or doc.kitchen_station
	rows = {} if station.get("branch") else _branch_rows(doc.kitchen_station)
	if station.get("branch"):
		station = _branch_section_printer(station, doc.pos_profile)
	elif rows:
		# Set per branch: the cashier's computer prints it on this branch's printer for the section,
		# or on the cashier's own receipt printer when the branch doesn't have the section.
		branch = _till_branch(doc.pos_profile)
		row = rows.get(branch) or _receipt_of(doc.pos_profile)
		station = frappe._dict(
			print_mode="Cashier Device",
			copies=row.copies,
			printer_ip=(row.printer_ip or "").strip(),
			printer_port=row.printer_port,
			paper_width=row.paper_width,
		)
	return {
		"name": doc.name,
		"ticket_no": doc.ticket_no,
		"order_no": doc.get("order_no") or "",
		"status": doc.status,
		"kitchen_station": doc.kitchen_station,
		"station_label": label,
		"print_mode": station.get("print_mode") or "None",
		"copies": cint(station.get("copies")) or 1,
		"printer_ip": station.get("printer_ip") or "",
		"printer_port": cint(station.get("printer_port")) or 9100,
		"paper_width": station.get("paper_width") or "80mm",
		"order_type": doc.order_type,
		"table_no": doc.table_no,
		"customer_name": doc.customer_name,
		"source": doc.source,
		"notes": doc.notes,
		"order_ref": doc.order_ref,
		"cashier": doc.cashier,
		"is_cancellation": cint(doc.is_cancellation),
		"printed": cint(doc.printed),
		"creation": str(doc.creation),
		"started_at": str(doc.started_at) if doc.started_at else None,
		"ready_at": str(doc.ready_at) if doc.ready_at else None,
		"served_at": str(doc.served_at) if doc.served_at else None,
		"items": [
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"qty": flt(row.qty),
				"uom": row.uom,
				"notes": row.notes,
			}
			for row in doc.items
		],
	}


@frappe.whitelist()
def submit_kitchen_order(data: str | dict) -> list[dict]:
	"""Create kitchen tickets for the given rows, one per station. Safe to resend: the client UUID
	makes the call idempotent, so an offline queue can retry without duplicating tickets."""
	data = _parse(data)
	client_uuid = (data.client_uuid or "").strip()
	if not client_uuid:
		frappe.throw(_("Missing client_uuid"))

	if not data.pos_profile or not frappe.db.exists("POS Profile", data.pos_profile):
		frappe.throw(_("Invalid POS Profile"))
	if not user_may_use_profile(data.pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)

	existing = frappe.get_all(
		"Kitchen Order",
		filters={"client_uuid": ("like", f"{client_uuid}:%")},
		pluck="name",
		order_by="name asc",
	)
	if existing:
		return [_ticket_dict(frappe.get_doc("Kitchen Order", name)) for name in existing]

	rows = []
	for row in data.get("items") or []:
		qty = flt(row.get("qty"))
		if not qty:
			continue
		rows.append(
			{
				"item_code": row.get("item_code")
				if row.get("item_code") and frappe.db.exists("Item", row.get("item_code"))
				else None,
				"item_name": (row.get("item_name") or row.get("item_code") or "")[:140],
				"item_group": row.get("item_group"),
				"qty": qty,
				"uom": row.get("uom"),
				"notes": row.get("notes"),
			}
		)
	if not rows:
		frappe.throw(_("Nothing to send to the kitchen"))

	company = frappe.db.get_value("POS Profile", data.pos_profile, "company")
	order_type = data.order_type if data.order_type in ORDER_TYPES else ""
	source = data.source if data.source in SOURCES else "POS"

	# One order keeps one ticket number across stations and later additions, so the grill and the
	# bar call out the same number for the whole order.
	ticket_no = None
	if data.order_ref:
		ticket_no = frappe.db.get_value(
			"Kitchen Order",
			{"order_ref": data.order_ref, "creation": (">=", add_to_date(now_datetime(), hours=-24))},
			"ticket_no",
			order_by="creation desc",
		)
	ticket_no = ticket_no or next_ticket_no(company)
	tickets = []
	for station, station_rows in route_items(rows, company, data.pos_profile).items():
		doc = frappe.get_doc(
			{
				"doctype": "Kitchen Order",
				"status": "New",
				"ticket_no": ticket_no,
				"kitchen_station": station,
				"pos_profile": data.pos_profile,
				"company": company,
				"order_ref": (data.order_ref or "")[:140],
				"order_no": (data.order_no or "")[:140],
				"order_type": order_type,
				"table_no": (data.table_no or "")[:140],
				"customer_name": (data.customer_name or "")[:140],
				"source": source,
				"contact_phone": (data.contact_phone or "")[:140],
				"notes": data.notes,
				"cashier": data.cashier or frappe.session.user,
				"client_uuid": f"{client_uuid}:{station}"[:140],
				"items": [{k: v for k, v in r.items() if k != "item_group"} for r in station_rows],
			}
		)
		doc.insert(ignore_permissions=True)
		tickets.append(_ticket_dict(doc))
	return tickets


@frappe.whitelist()
def get_sent_quantities(order_ref: str) -> list[dict]:
	"""What has already gone to the kitchen for an order, so resending only sends the difference."""
	if not order_ref:
		return []
	_check_kitchen_read()
	return frappe.db.sql(
		"""select i.item_code, i.item_name, ifnull(i.notes, '') as notes, sum(i.qty) as qty
		from `tabKitchen Order Item` i join `tabKitchen Order` o on o.name = i.parent
		where o.order_ref = %s
		group by i.item_code, i.item_name, ifnull(i.notes, '')""",
		(order_ref,),
		as_dict=True,
	)


@frappe.whitelist()
def get_kitchen_stations(pos_profile: str | None = None, branch: str | None = None) -> list[dict]:
	"""The sections (of the till's branch when given), with the printer each prints on there and the
	item groups it takes, so the till can route and print tickets by itself without internet."""
	_check_kitchen_read()
	fields = ["name", "company", "is_default", "print_mode", "copies", "printer_ip", "printer_port", "paper_width"]
	own_branch = frappe.get_meta("Kitchen Station").has_field("branch")
	if own_branch:
		fields += ["branch", "label"]
	stations = frappe.get_all("Kitchen Station", filters={"disabled": 0}, fields=fields, order_by="is_default desc, station_name asc")
	for s in stations:
		s["label"] = s.get("label") or s.name
	if not pos_profile and not branch:
		return stations
	branch = branch or _till_branch(pos_profile)
	own = [s for s in stations if own_branch and branch and s.get("branch") == branch]
	out = []
	for s in own or [s for s in stations if not s.get("branch")]:
		if s.get("branch"):
			s.update(_branch_section_printer(s, pos_profile))
		else:
			rows = _branch_rows(s.name)
			if rows and branch not in rows:
				continue
			if rows:
				r = rows[branch]
				s.update(
					print_mode="Cashier Device",
					printer_ip=(r.printer_ip or "").strip(),
					printer_port=r.printer_port,
					paper_width=r.paper_width,
					copies=r.copies,
				)
		groups = set()
		for g in frappe.get_all("Kitchen Station Item Group", filters={"parent": s.name}, pluck="item_group"):
			lft_rgt = frappe.db.get_value("Item Group", g, ["lft", "rgt"])
			if lft_rgt:
				groups.update(frappe.get_all("Item Group", filters={"lft": [">=", lft_rgt[0]], "rgt": ["<=", lft_rgt[1]]}, pluck="name"))
		s["groups"] = sorted(groups)
		out.append(s)
	return out


def my_screen_section(user: str | None = None) -> dict | None:
	"""The section a kitchen-screen person is put on (Other settings > Kitchen sections)."""
	user = user or frappe.session.user
	if not frappe.get_meta("Kitchen Station").has_field("screen_users"):
		return None
	from xpos.api.kitchen_setup import users_of

	for s in frappe.get_all(
		"Kitchen Station",
		filters={"disabled": 0, "screen_users": ["like", f"%{user}%"]},
		fields=["name", "label", "branch", "screen_users"],
	):
		if user in users_of(s.screen_users):
			return {"station": s.name, "label": s.label or s.name, "branch": s.branch}
	return None


def my_packing_branch(user: str | None = None) -> str | None:
	user = user or frappe.session.user
	if not frappe.get_meta("Branch").has_field("xpos_packing_users"):
		return None
	from xpos.api.kitchen_setup import users_of

	for b in frappe.get_all("Branch", filters={"xpos_packing_users": ["like", f"%{user}%"]}, fields=["name", "xpos_packing_users"]):
		if user in users_of(b.xpos_packing_users):
			return b.name
	return None


@frappe.whitelist()
def get_kitchen_board(station: str | None = None, include_served: int = 0, branch: str | None = None) -> dict:
	"""Tickets plus the server clock, so ticket ages are right even when the screen's clock is off.
	Someone put on one section sees only that section (locked)."""
	locked = my_screen_section()
	return {
		"server_time": str(now_datetime()),
		"locked": locked,
		"packing_branch": my_packing_branch(),
		"tickets": get_kitchen_orders(station, include_served, branch),
	}


@frappe.whitelist()
def get_kitchen_branches() -> list[str]:
	"""Branches this user may pick on the kitchen screen (none when the computer is tied to one)."""
	from xpos.xpos_restaurant.branches import visible_branches
	from xpos.xpos_restaurant.devices import desktop_branch

	if desktop_branch():
		return []
	return visible_branches()


def _kitchen_tills(branch: str | None) -> list[str] | None:
	"""Tills whose tickets this kitchen screen shows: its branch's only (the computer's branch, or
	the kitchen user's single branch); None = every branch."""
	from xpos.xpos_restaurant.branches import branch_profiles, user_branches
	from xpos.xpos_restaurant.devices import desktop_branch

	if desktop_branch():
		branch = desktop_branch()
	elif branch and branch in {(my_screen_section() or {}).get("branch"), my_packing_branch()}:
		pass  # the owner put this person on this branch's screen
	elif branch:
		from xpos.xpos_restaurant.branches import check_branch

		check_branch(branch)
	if not branch:
		mine = user_branches()
		branch = mine[0] if mine and len(mine) == 1 else None
	return branch_profiles(branch) if branch else None


@frappe.whitelist()
def get_kitchen_orders(station: str | None = None, include_served: int = 0, branch: str | None = None) -> list[dict]:
	"""Open tickets for the kitchen screen, oldest first. Served tickets of the last hour can be
	included so a mistake can be undone. Each branch's kitchen sees its own branch's tickets."""
	_check_kitchen_read()
	locked = my_screen_section()
	if locked:
		station, branch = locked["station"], locked["branch"] or branch
	filters = {"status": ("in", ACTIVE_STATUSES)}
	if station:
		filters["kitchen_station"] = station
	tills = _kitchen_tills(branch)
	if tills is not None:
		filters["pos_profile"] = ("in", tills or [""])
	names = frappe.get_all("Kitchen Order", filters=filters, pluck="name", order_by="creation asc", limit=300)
	if cint(include_served):
		served_filters = {"status": "Served", "served_at": (">=", add_to_date(now_datetime(), hours=-1))}
		if tills is not None:
			served_filters["pos_profile"] = ("in", tills or [""])
		if station:
			served_filters["kitchen_station"] = station
		names += frappe.get_all(
			"Kitchen Order", filters=served_filters, pluck="name", order_by="served_at desc", limit=50
		)
	return [_ticket_dict(frappe.get_doc("Kitchen Order", name)) for name in names]


@frappe.whitelist()
def set_kitchen_order_status(name: str, status: str) -> dict:
	if status not in ALL_STATUSES:
		frappe.throw(_("Invalid status {0}").format(status))
	doc = frappe.get_doc("Kitchen Order", name)
	doc.check_permission("write")
	doc.status = status
	doc.save()
	return _ticket_dict(doc)


@frappe.whitelist()
def mark_printed(names: str | list) -> int:
	if isinstance(names, str):
		names = json.loads(names) if names.startswith("[") else [names]
	count = 0
	for name in names or []:
		if frappe.db.exists("Kitchen Order", name) and frappe.has_permission("Kitchen Order", "write", name):
			frappe.db.set_value("Kitchen Order", name, "printed", 1, update_modified=False)
			count += 1
	return count


@frappe.whitelist()
def link_order_ref(old_ref: str, new_ref: str) -> int:
	"""A cart that was sent to the kitchen and then saved as a draft: its tickets now belong to the
	draft, so table moves, merges and later sends find them."""
	if not old_ref or not new_ref or old_ref == new_ref:
		return 0
	if not frappe.has_permission("Kitchen Order", "write"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	names = frappe.get_all("Kitchen Order", filters={"order_ref": old_ref}, pluck="name")
	for name in names:
		frappe.db.set_value("Kitchen Order", name, "order_ref", new_ref[:140], update_modified=False)
	return len(names)


# ---------------------------------------------------------------------- packing (gathering orders)


@frappe.whitelist()
def get_packing_board(branch: str | None = None) -> dict:
	"""Today's open orders of the branch, each with its sections and whether each is ready, so the
	packer gathers an order once every section is done."""
	_check_kitchen_read()
	mine = my_packing_branch()
	if mine:
		branch = mine
	tills = _kitchen_tills(branch)
	since = add_to_date(now_datetime(), hours=-16)
	filters = {"creation": (">=", since), "status": ("!=", "Cancelled")}
	if tills is not None:
		filters["pos_profile"] = ("in", tills or [""])
	tickets = frappe.get_all(
		"Kitchen Order",
		filters=filters,
		fields=["name", "ticket_no", "order_no", "status", "kitchen_station", "order_type", "table_no", "customer_name", "notes", "creation", "ready_at", "served_at", "is_cancellation"],
		order_by="creation asc",
		limit=600,
	)
	orders: dict[int, dict] = {}
	for t in tickets:
		o = orders.setdefault(
			t.order_no or t.ticket_no,
			{"ticket_no": t.ticket_no, "order_no": t.order_no or "", "order_type": t.order_type, "table_no": t.table_no, "customer_name": t.customer_name, "created": str(t.creation), "sections": {}, "served_at": None},
		)
		sec = o["sections"].setdefault(t.kitchen_station, {"station": t.kitchen_station, "label": station_label(t.kitchen_station), "status": [], "items": []})
		sec["status"].append(t.status)
		for row in frappe.get_all("Kitchen Order Item", filters={"parent": t.name}, fields=["item_name", "qty", "notes"], order_by="idx asc"):
			sec["items"].append({"item_name": row.item_name, "qty": flt(row.qty), "notes": row.notes})
		if t.served_at:
			o["served_at"] = max(o["served_at"] or "", str(t.served_at))
	out = []
	recent = add_to_date(now_datetime(), minutes=-30)
	for o in orders.values():
		sections = list(o["sections"].values())
		for sec in sections:
			states = set(sec.pop("status"))
			sec["state"] = "Served" if states == {"Served"} else "Ready" if states <= {"Ready", "Served"} else "Preparing" if "Preparing" in states else "New"
		served = all(sec["state"] == "Served" for sec in sections)
		if served and (not o["served_at"] or str(o["served_at"]) < str(recent)):
			continue
		o["sections"] = sections
		o["ready"] = all(sec["state"] in ("Ready", "Served") for sec in sections)
		o["served"] = served
		out.append(o)
	return {"server_time": str(now_datetime()), "branch": branch, "locked": bool(mine), "orders": out}


@frappe.whitelist(methods=["POST"])
def deliver_packed_order(ticket_no: int, branch: str | None = None, undo: int = 0, order_no: str | None = None) -> dict:
	"""The packer handed the order over: every section's ticket of it is served (undo: back to ready)."""
	_check_kitchen_read()
	mine = my_packing_branch()
	if mine:
		branch = mine
	tills = _kitchen_tills(branch)
	filters = {**({"order_no": order_no} if order_no else {"ticket_no": cint(ticket_no)}), "creation": (">=", add_to_date(now_datetime(), hours=-16)), "status": ("in", ("Served",) if cint(undo) else ACTIVE_STATUSES)}
	if tills is not None:
		filters["pos_profile"] = ("in", tills or [""])
	for name in frappe.get_all("Kitchen Order", filters=filters, pluck="name"):
		doc = frappe.get_doc("Kitchen Order", name)
		doc.check_permission("write")
		doc.status = "Ready" if cint(undo) else "Served"
		doc.save()
	return get_packing_board(branch)
