# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Other settings > Kitchen sections and Printers, per branch.

Each branch has its own kitchen sections: a main one (the branch's kitchen printer) and any others,
each with its printer, its menu groups and the users whose kitchen screen opens on it. A branch can
also have a packing station: a screen, a printer, and a copy the cashier prints when it has none.

Every device that sells for the branch (desktop or phone) can have its own receipt printer; a
device without one prints on its till's printer.
"""

import frappe
from frappe import _
from frappe.utils import cint

PAPER = ("80mm", "58mm")
PACKING_COPY = ("", "Invoice", "Slip")


def _manager():
	from xpos.api.setup_simple import _manager as check

	check()


def _owner():
	from xpos.xpos_restaurant.owner import is_owner

	if not is_owner():
		frappe.throw(_("Only the owner changes these settings."), frappe.PermissionError)


def _branch(branch: str | None) -> str:
	from xpos.xpos_restaurant.branches import check_branch

	if not branch or not frappe.db.exists("Branch", branch):
		frappe.throw(_("Choose the branch."))
	check_branch(branch)
	return branch


def _printer(data: dict | None, prefix: str = "") -> dict:
	from xpos.api.restaurant import _clean_printer

	data = data or {}
	return _clean_printer({"ip": data.get(prefix + "ip"), "port": data.get(prefix + "port"), "paper_width": data.get(prefix + "paper_width")})


def users_of(text: str | None) -> list[str]:
	return [u.strip() for u in (text or "").replace(",", "\n").splitlines() if u.strip()]


def has_branch_sections() -> bool:
	return frappe.get_meta("Kitchen Station").has_field("branch")


def _groups(station: str) -> list[str]:
	return frappe.get_all("Kitchen Station Item Group", filters={"parent": station, "parenttype": "Kitchen Station"}, pluck="item_group")


def _unique_name(label: str, branch: str) -> str:
	base = f"{label} - {branch}"[:130]
	name, n = base, 2
	while frappe.db.exists("Kitchen Station", name):
		name, n = f"{base} {n}", n + 1
	return name


def _new_section(branch: str, label: str, **values) -> str:
	doc = frappe.new_doc("Kitchen Station")
	doc.station_name = _unique_name(label, branch)
	doc.branch = branch
	doc.label = label
	doc.print_mode = "Cashier Device"
	doc.is_default = cint(values.get("is_default"))
	doc.printer_ip = (values.get("printer_ip") or "").strip()
	doc.printer_port = cint(values.get("printer_port")) or 9100
	doc.paper_width = values.get("paper_width") if values.get("paper_width") in PAPER else "80mm"
	doc.copies = max(1, cint(values.get("copies") or 1))
	valid = set(frappe.get_all("Item Group", pluck="name"))
	doc.set("item_groups", [{"item_group": g} for g in dict.fromkeys(values.get("groups") or []) if g in valid])
	doc.flags.ignore_permissions = True
	doc.insert()
	return doc.name


def ensure_branch_sections(branch: str | None) -> None:
	"""The first time a branch is opened here it gets its own copy of the sections it had (with the
	printer it used); a branch without any gets one main kitchen."""
	if not branch or not has_branch_sections() or frappe.db.exists("Kitchen Station", {"branch": branch}):
		return
	from xpos.api.kitchen import _branch_rows

	made = 0
	for s in frappe.get_all(
		"Kitchen Station",
		filters={"disabled": 0, "branch": ["is", "not set"]},
		fields=["name", "station_name", "is_default", "printer_ip", "printer_port", "paper_width", "copies", "print_mode"],
		order_by="is_default desc, creation asc",
	):
		rows = _branch_rows(s.name)
		if rows and branch not in rows:
			continue
		r = rows.get(branch) if rows else s
		_new_section(
			branch,
			s.station_name or s.name,
			is_default=s.is_default and not made,
			printer_ip=r.get("printer_ip") if (rows or s.print_mode != "None") else "",
			printer_port=r.get("printer_port"),
			paper_width=r.get("paper_width"),
			copies=r.get("copies"),
			groups=_groups(s.name),
		)
		made += 1
	if not made:
		_new_section(branch, _("Kitchen"), is_default=1)
	elif not frappe.db.exists("Kitchen Station", {"branch": branch, "is_default": 1}):
		first = frappe.get_all("Kitchen Station", filters={"branch": branch}, pluck="name", order_by="creation asc", limit=1)
		frappe.db.set_value("Kitchen Station", first[0], "is_default", 1)


def _section_dict(name: str) -> dict:
	s = frappe.get_doc("Kitchen Station", name)
	return {
		"name": s.name,
		"label": s.get("label") or s.station_name or s.name,
		"is_default": cint(s.is_default),
		"disabled": cint(s.disabled),
		"ip": (s.printer_ip or "").strip(),
		"port": cint(s.printer_port) or 9100,
		"paper_width": s.paper_width or "80mm",
		"copies": cint(s.copies) or 1,
		"groups": [r.item_group for r in s.item_groups],
		"users": users_of(s.get("screen_users")),
		"used": bool(frappe.db.exists("Kitchen Order", {"kitchen_station": s.name})),
		"screens": [
			d.device_name or d.name
			for d in frappe.get_all("POS Device", filters={"xpos_screen_station": s.name, "xpos_screen_kind": "Kitchen"}, fields=["name", "device_name"])
		]
		if frappe.get_meta("POS Device").has_field("xpos_screen_station")
		else [],
	}


def _screen_users() -> list[dict]:
	"""People who can be put on a kitchen or packing screen."""
	return [
		{"user": u.name, "name": u.full_name or u.name}
		for u in frappe.get_all(
			"User",
			filters={"enabled": 1, "user_type": "System User", "name": ["not in", ["Administrator", "Guest"]]},
			fields=["name", "full_name"],
			order_by="full_name asc",
		)
	]


@frappe.whitelist()
def get_branch_kitchen(branch: str | None = None) -> dict:
	"""A branch's kitchen: on/off, kitchen screen, packing, and its sections."""
	_manager()
	from xpos.xpos_restaurant.branches import branch_profiles, visible_branches
	from xpos.xpos_restaurant.owner import is_owner

	branches = visible_branches()
	branch = branch if branch in branches else (branches[0] if branches else None)
	if not branch:
		return {"branches": [], "branch": None, "sections": []}
	if is_owner():
		ensure_branch_sections(branch)
	tills = branch_profiles(branch)
	flags = [frappe.db.get_value("POS Profile", t, ["xpos_enable_kitchen", "xpos_kitchen_screen"], as_dict=True) for t in tills]
	b = frappe.db.get_value(
		"Branch",
		branch,
		["xpos_packing_screen", "xpos_packing_copy", "xpos_packing_printer_ip", "xpos_packing_printer_port", "xpos_packing_paper_width", "xpos_packing_users", "xpos_late_minutes"]
		+ [f for f in ("xpos_packing_at_cashier", "xpos_bill_on_kitchen", "xpos_pickup_remind", "xpos_pickup_prep", "xpos_pickup_show") if frappe.get_meta("Branch").has_field(f)],
		as_dict=True,
	) or {}
	return {
		"branches": branches,
		"branch": branch,
		"tills": tills,
		"can_edit": is_owner(),
		"send": 1 if flags and all(cint(f.xpos_enable_kitchen) for f in flags) else 0,
		"screen": 1 if flags and all(cint(f.xpos_kitchen_screen) for f in flags) else 0,
		"packing": {
			"screen": cint(b.get("xpos_packing_screen")),
			"copy": b.get("xpos_packing_copy") or "",
			"ip": (b.get("xpos_packing_printer_ip") or "").strip(),
			"port": cint(b.get("xpos_packing_printer_port")) or 9100,
			"paper_width": b.get("xpos_packing_paper_width") or "80mm",
			"users": users_of(b.get("xpos_packing_users")),
			"at_cashier": cint(b.get("xpos_packing_at_cashier")),
		},
		"bill_on_kitchen": cint(b.get("xpos_bill_on_kitchen")),
		"pickup": {
			"remind": cint(b.get("xpos_pickup_remind")) if b.get("xpos_pickup_remind") is not None else 10,
			"prep": cint(b.get("xpos_pickup_prep")) if b.get("xpos_pickup_prep") is not None else 20,
			"show": cint(b.get("xpos_pickup_show")) if b.get("xpos_pickup_show") is not None else 30,
		},
		"late_minutes": cint(b.get("xpos_late_minutes")) or 15,
		"sections": [
			_section_dict(n)
			for n in frappe.get_all("Kitchen Station", filters={"branch": branch}, pluck="name", order_by="is_default desc, creation asc")
		]
		if has_branch_sections()
		else [],
		"groups": frappe.get_all("Item Group", filters={"name": ["!=", "All Item Groups"]}, pluck="name", order_by="name asc"),
		"users": _screen_users(),
	}


def _minutes(value, default: int) -> int:
	"""Minutes typed on the settings page: 0 to 240 (empty = the default)."""
	if value in (None, ""):
		return default
	return max(0, min(cint(value), 240))


@frappe.whitelist(methods=["POST"])
def save_branch_kitchen(branch: str, data) -> dict:
	"""Owner: the branch's kitchen switches and packing station (copied to its tills, so the
	cashier knows offline what to print)."""
	_owner()
	branch = _branch(branch)
	from xpos.xpos_restaurant.branches import branch_profiles

	data = frappe._dict(frappe.parse_json(data) if isinstance(data, str) else (data or {}))
	packing = frappe._dict(data.get("packing") or {})
	pickup = frappe._dict(data.get("pickup") or {})
	printer = _printer(packing)
	copy = packing.get("copy") if packing.get("copy") in PACKING_COPY else ""
	valid_users = {u["user"] for u in _screen_users()}
	frappe.db.set_value(
		"Branch",
		branch,
		{
			"xpos_packing_screen": 1 if cint(packing.get("screen")) else 0,
			"xpos_packing_copy": copy,
			"xpos_packing_printer_ip": printer["ip"],
			"xpos_packing_printer_port": printer["port"],
			"xpos_packing_paper_width": printer["paper_width"],
			"xpos_packing_users": "\n".join(u for u in dict.fromkeys(packing.get("users") or []) if u in valid_users),
			"xpos_late_minutes": max(1, cint(data.get("late_minutes") or 15)),
			**(
				{"xpos_packing_at_cashier": 1 if cint(packing.get("at_cashier")) else 0, "xpos_bill_on_kitchen": 1 if cint(data.get("bill_on_kitchen")) else 0}
				if frappe.get_meta("Branch").has_field("xpos_bill_on_kitchen")
				else {}
			),
			**(
				{"xpos_pickup_remind": _minutes(pickup.get("remind"), 10), "xpos_pickup_prep": _minutes(pickup.get("prep"), 20), "xpos_pickup_show": _minutes(pickup.get("show"), 30)}
				if frappe.get_meta("Branch").has_field("xpos_pickup_prep")
				else {}
			),
		},
	)
	for till in branch_profiles(branch):
		doc = frappe.get_doc("POS Profile", till)
		send = 1 if cint(data.get("send")) else 0
		doc.xpos_enable_kitchen = send
		if send and not cint(doc.get("xpos_kot_on_payment")) and not cint(doc.get("xpos_kot_on_hold")):
			doc.xpos_kot_on_payment = 1  # tickets go out when the order is paid
		doc.xpos_kitchen_screen = 1 if cint(data.get("screen")) else 0
		if doc.meta.has_field("xpos_packing_copy"):
			doc.xpos_packing_copy = copy
			doc.xpos_packing_printer_ip = printer["ip"]
			doc.xpos_packing_printer_port = printer["port"]
			doc.xpos_packing_paper_width = printer["paper_width"]
		if doc.meta.has_field("xpos_bill_on_kitchen"):
			doc.xpos_packing_at_cashier = 1 if cint(packing.get("at_cashier")) else 0
			doc.xpos_bill_on_kitchen = 1 if cint(data.get("bill_on_kitchen")) else 0
		if doc.meta.has_field("xpos_pickup_remind"):
			doc.xpos_pickup_remind = _minutes(pickup.get("remind"), 10)
		if doc.meta.has_field("xpos_pickup_show"):
			doc.xpos_pickup_show = _minutes(pickup.get("show"), 30)
		doc.flags.ignore_permissions = True
		doc.save()
	return get_branch_kitchen(branch)


@frappe.whitelist(methods=["POST"])
def save_section(branch: str, data) -> dict:
	"""Owner: add or change one of the branch's sections."""
	_owner()
	branch = _branch(branch)
	ensure_branch_sections(branch)
	data = frappe._dict(frappe.parse_json(data) if isinstance(data, str) else (data or {}))
	label = (data.get("label") or "").strip()
	if not label:
		frappe.throw(_("Write the section's name."))
	same = frappe.get_all("Kitchen Station", filters={"branch": branch, "label": label, "name": ["!=", data.get("name") or ""]}, pluck="name")
	if same:
		frappe.throw(_("This branch already has a section called {0}.").format(label))
	printer = _printer(data)
	if data.get("name"):
		doc = frappe.get_doc("Kitchen Station", data.name)
		if doc.get("branch") != branch:
			frappe.throw(_("This section is not in {0}.").format(branch))
	else:
		doc = frappe.get_doc("Kitchen Station", _new_section(branch, label))
	doc.label = label
	doc.print_mode = "Cashier Device"
	doc.printer_ip = printer["ip"]
	doc.printer_port = printer["port"]
	doc.paper_width = printer["paper_width"]
	doc.copies = max(1, cint(data.get("copies") or 1))
	doc.disabled = 1 if cint(data.get("disabled")) and not cint(data.get("is_default")) else 0
	doc.is_default = 1 if cint(data.get("is_default")) else 0
	valid = set(frappe.get_all("Item Group", pluck="name"))
	doc.set("item_groups", [{"item_group": g} for g in dict.fromkeys(data.get("groups") or []) if g in valid])
	valid_users = {u["user"] for u in _screen_users()}
	users = [u for u in dict.fromkeys(data.get("users") or []) if u in valid_users]
	doc.screen_users = "\n".join(users)
	doc.flags.ignore_permissions = True
	doc.save()

	others = frappe.get_all("Kitchen Station", filters={"branch": branch, "name": ["!=", doc.name]}, pluck="name")
	if others:
		# A menu group goes to one section of the branch: taken off the others.
		mine = [r.item_group for r in doc.item_groups]
		if mine:
			frappe.db.delete("Kitchen Station Item Group", {"parenttype": "Kitchen Station", "parent": ["in", others], "item_group": ["in", mine]})
		# One main section per branch.
		if doc.is_default:
			frappe.db.set_value("Kitchen Station", {"name": ["in", others]}, "is_default", 0)
	if not frappe.db.exists("Kitchen Station", {"branch": branch, "is_default": 1}):
		frappe.db.set_value("Kitchen Station", doc.name, {"is_default": 1, "disabled": 0})
	# A person's kitchen screen opens on one section.
	if users:
		for name, text in frappe.get_all("Kitchen Station", filters={"name": ["!=", doc.name], "screen_users": ["is", "set"]}, fields=["name", "screen_users"], as_list=True):
			left = [u for u in users_of(text) if u not in users]
			if len(left) != len(users_of(text)):
				frappe.db.set_value("Kitchen Station", name, "screen_users", "\n".join(left))
	return get_branch_kitchen(branch)


@frappe.whitelist(methods=["POST"])
def delete_section(name: str) -> dict:
	"""Owner: remove a section (one that already has tickets is turned off instead)."""
	_owner()
	doc = frappe.get_doc("Kitchen Station", name)
	branch = _branch(doc.get("branch"))
	if cint(doc.is_default):
		frappe.throw(_("The main section can't be removed: make another one the main first."))
	if frappe.db.exists("Kitchen Order", {"kitchen_station": name}):
		doc.db_set("disabled", 1)
	else:
		frappe.delete_doc("Kitchen Station", name, ignore_permissions=True)
	return get_branch_kitchen(branch)


# ---------------------------------------------------------------------- printers per device


def device_kind(device_id: str | None, hardware_id: str | None) -> str:
	if (device_id or "").startswith("desk-"):
		return "desktop"
	return "app" if hardware_id else "browser"


@frappe.whitelist()
def get_branch_printers(branch: str | None = None) -> dict:
	"""The branch's tills (their printer) and every device that sells for it (its own printer)."""
	_manager()
	from xpos.xpos_restaurant.branches import branch_profiles, visible_branches
	from xpos.xpos_restaurant.devices import device_code
	from xpos.xpos_restaurant.owner import is_owner

	branches = visible_branches()
	branch = branch if branch in branches else (branches[0] if branches else None)
	if not branch:
		return {"branches": [], "branch": None, "tills": [], "devices": []}
	tills = []
	cashiers: dict[str, str] = {}
	for t in branch_profiles(branch):
		v = frappe.db.get_value("POS Profile", t, ["xpos_receipt_printer_ip", "xpos_receipt_printer_port", "xpos_receipt_paper_width"], as_dict=True) or {}
		tills.append({"name": t, "ip": (v.get("xpos_receipt_printer_ip") or "").strip(), "port": cint(v.get("xpos_receipt_printer_port")) or 9100, "paper_width": v.get("xpos_receipt_paper_width") or "80mm"})
		for u in frappe.get_all("POS Profile User", filters={"parent": t}, pluck="user"):
			cashiers.setdefault(u, t)

	meta = frappe.get_meta("POS Device")
	fields = ["name", "device_name", "device_id", "hardware_id", "status", "last_user", "last_seen", "xpos_printer_ip", "xpos_printer_port", "xpos_paper_width"]
	fields += [f for f in ("xpos_branch", "xpos_device_kind", "xpos_screen_kind", "xpos_screen_station", "xpos_screen_ip", "xpos_screen_port") if meta.has_field(f)]
	filters = {"status": ["!=", "Blocked"]}
	if meta.has_field("xpos_archived"):
		filters["xpos_archived"] = 0
	devices = []
	for d in frappe.get_all("POS Device", filters=filters, fields=fields, order_by="last_seen desc"):
		if d.get("xpos_device_kind") == "Attendance":
			continue
		if d.get("xpos_branch") != branch and not (not d.get("xpos_branch") and d.last_user in cashiers):
			continue
		devices.append(
			{
				"name": d.name,
				"title": d.device_name or d.name,
				"code": device_code(d.name) if d.get("xpos_branch") else "",
				"kind": device_kind(d.device_id, d.hardware_id),
				"status": d.status,
				"last_user": d.last_user,
				"last_user_name": frappe.db.get_value("User", d.last_user, "full_name") if d.last_user else "",
				"last_seen": str(d.last_seen or "")[:16],
				"till": cashiers.get(d.last_user or "", ""),
				"ip": (d.xpos_printer_ip or "").strip(),
				"port": cint(d.xpos_printer_port) or 9100,
				"paper_width": d.xpos_paper_width or "80mm",
				"screen_kind": d.get("xpos_screen_kind") or "",
				"screen_station": d.get("xpos_screen_station") or "",
				"screen_ip": (d.get("xpos_screen_ip") or "").strip(),
				"screen_port": cint(d.get("xpos_screen_port")) or 9310,
				# Where the screen said it is on the shop network (it finds itself; nobody types it).
				"screen_found": found_addresses(d.name) if d.get("xpos_screen_kind") else [],
			}
		)
	sections = (
		[{"name": s.name, "label": s.label or s.name} for s in frappe.get_all("Kitchen Station", filters={"branch": branch, "disabled": 0}, fields=["name", "label"], order_by="is_default desc, creation asc")]
		if has_branch_sections()
		else []
	)
	flags = [cint(frappe.db.get_value("POS Profile", t["name"], "xpos_kitchen_screen")) for t in tills]
	return {
		"branches": branches,
		"branch": branch,
		"can_edit": is_owner(),
		"tills": tills,
		"devices": devices,
		"sections": sections,
		"kitchen_screen": 1 if flags and all(flags) else 0,
		"packing_screen": cint(frappe.db.get_value("Branch", branch, "xpos_packing_screen")) if frappe.get_meta("Branch").has_field("xpos_packing_screen") else 0,
		"lan_tables": _lan_tables_on(branch),
	}


# ---------------------------------------------------------------------------------------------
# Tables shared between the branch's cashiers over the shop network (an option, off by default):
# without internet each cashier tells the others which tables it opened / closed.
# ---------------------------------------------------------------------------------------------

TABLES_PORT = 9311


def _lan_tables_on(branch: str | None) -> int:
	if not branch or not frappe.get_meta("Branch").has_field("xpos_lan_tables"):
		return 0
	return cint(frappe.db.get_value("Branch", branch, "xpos_lan_tables"))


@frappe.whitelist(methods=["POST"])
def save_lan_tables(branch: str, on) -> dict:
	"""Owner: turn the shop-network table sharing of a branch on or off."""
	_owner()
	branch = _branch(branch)
	frappe.db.set_value("Branch", branch, "xpos_lan_tables", 1 if cint(on) else 0)
	return get_branch_printers(branch)


@frappe.whitelist()
def lan_tills(pos_profile: str) -> dict:
	"""For a cashier computer: whether its branch shares tables over the shop network, the key,
	and the other cashier computers of the branch (their shop-network address)."""
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
	if not branch:
		return {"enabled": 0}
	from xpos.xpos_restaurant.devices import device_code

	me = _this_device() or {}
	# The branch's cashiers always find each other (returns made without internet are told to
	# the others); tables are shared only when the owner turned it on.
	if not _lan_tables_on(branch):
		return {
			"enabled": 0,
			"key": branch_key(branch),
			"branch": branch,
			"port": TABLES_PORT,
			"device": device_code(me.get("name")) if me.get("name") else "",
			"peers": [],
		}
	meta = frappe.get_meta("POS Device")
	filters = {"xpos_branch": branch, "status": "Approved"}
	if meta.has_field("xpos_archived"):
		filters["xpos_archived"] = 0
	peers = []
	for d in frappe.get_all("POS Device", filters=filters, fields=["name", "xpos_screen_kind", "xpos_screen_ip"]):
		ip = (d.xpos_screen_ip or "").strip()
		if d.name == me.get("name") or d.xpos_screen_kind or not ip:
			continue
		peers.append({"ip": ip, "port": TABLES_PORT, "device": device_code(d.name) or d.name})
	return {
		"enabled": 1,
		"key": branch_key(branch),
		"branch": branch,
		"port": TABLES_PORT,
		"device": device_code(me.get("name")) if me.get("name") else "",
		"peers": peers,
	}


@frappe.whitelist(methods=["POST"])
def save_printer(kind: str, name: str, data) -> dict:
	"""Owner: a device's own printer (kind=device; empty = its till's) or a till's (kind=till)."""
	_owner()
	data = frappe.parse_json(data) if isinstance(data, str) else (data or {})
	p = _printer(data)
	if kind == "device":
		if not frappe.db.exists("POS Device", name):
			frappe.throw(_("Device not found"))
		frappe.db.set_value("POS Device", name, {"xpos_printer_ip": p["ip"], "xpos_printer_port": p["port"], "xpos_paper_width": p["paper_width"]})
	elif kind == "till":
		if not frappe.db.exists("POS Profile", name):
			frappe.throw(_("Till not found"))
		_branch(frappe.db.get_value("POS Profile", name, "xpos_branch"))
		doc = frappe.get_doc("POS Profile", name)
		doc.xpos_receipt_printer_ip = p["ip"]
		doc.xpos_receipt_printer_port = p["port"]
		doc.xpos_receipt_paper_width = p["paper_width"]
		doc.flags.ignore_permissions = True
		doc.save()
	else:
		frappe.throw(_("Invalid"))
	return p


def this_device_printer() -> dict | None:
	"""The printer set for the device making this request (desktop app or approved phone/browser)."""
	from xpos.xpos_restaurant.devices import DESKTOP_ID_HEADER, _clean_id, _cookie_id, _header

	if not frappe.get_meta("POS Device").has_field("xpos_printer_ip"):
		return None
	raw = _header(DESKTOP_ID_HEADER)
	try:
		device_id = _clean_id("desk-" + "".join(c for c in raw if c.isalnum())[:64]) if raw else _cookie_id()
	except frappe.ValidationError:
		return None
	if not device_id:
		return None
	v = frappe.db.get_value("POS Device", {"device_id": device_id}, ["xpos_printer_ip", "xpos_printer_port", "xpos_paper_width"], as_dict=True)
	if not v or not (v.xpos_printer_ip or "").strip():
		return None
	return {"ip": v.xpos_printer_ip.strip(), "port": cint(v.xpos_printer_port) or 9100, "paper_width": v.xpos_paper_width or "80mm", "device": 1}


# ---------------------------------------------------------------------- screens on the shop network

SCREEN_KINDS = ("", "Kitchen", "Packing")
SCREEN_PORT = 9310


def branch_key(branch: str) -> str:
	"""The secret the branch's cashiers and screens show each other on the shop network."""
	import secrets

	key = frappe.db.get_value("Branch", branch, "xpos_lan_key") if frappe.get_meta("Branch").has_field("xpos_lan_key") else None
	if not key:
		key = secrets.token_urlsafe(24)
		frappe.db.set_value("Branch", branch, "xpos_lan_key", key, update_modified=False)
	return key


def _screens(branch: str) -> dict:
	"""Where the branch's screens listen: {"sections": {section: [targets]}, "packing": [targets]}."""
	meta = frappe.get_meta("POS Device")
	out = {"sections": {}, "packing": []}
	if not meta.has_field("xpos_screen_kind"):
		return out
	filters = {"xpos_branch": branch, "status": "Approved", "xpos_screen_kind": ["in", ["Kitchen", "Packing"]]}
	if meta.has_field("xpos_archived"):
		filters["xpos_archived"] = 0
	for d in frappe.get_all("POS Device", filters=filters, fields=["name", "xpos_screen_kind", "xpos_screen_station", "xpos_screen_ip", "xpos_screen_port"]):
		# No typed address: the cashier finds the screen on the shop network by itself.
		ip = (d.xpos_screen_ip or "").strip()
		target = {"ip": ip, "port": cint(d.xpos_screen_port) or SCREEN_PORT, "device": d.name, "found": found_addresses(d.name)}
		if d.xpos_screen_kind == "Packing":
			out["packing"].append(target)
		elif d.xpos_screen_station:
			out["sections"].setdefault(d.xpos_screen_station, []).append(target)
	return out


def _this_device() -> dict | None:
	from xpos.xpos_restaurant.devices import DESKTOP_ID_HEADER, _clean_id, _header

	raw = _header(DESKTOP_ID_HEADER)
	if not raw:
		return None
	device_id = _clean_id("desk-" + "".join(c for c in raw if c.isalnum())[:64])
	fields = ["name", "status", "xpos_branch"]
	if frappe.get_meta("POS Device").has_field("xpos_screen_kind"):
		fields += ["xpos_screen_kind", "xpos_screen_station", "xpos_screen_ip", "xpos_screen_port"]
	return frappe.db.get_value("POS Device", {"device_id": device_id}, fields, as_dict=True)


@frappe.whitelist()
def my_device() -> dict:
	"""For the desktop program: is this computer a kitchen / packing screen, and what it needs to
	work on the shop network (its section, the branch key, the other screens)."""
	d = _this_device()
	if not d or not d.get("xpos_screen_kind") or not d.get("xpos_branch"):
		return {"kind": ""}
	from xpos.api.kitchen import station_label

	return {
		"kind": d.xpos_screen_kind,
		"device": d.name,
		"branch": d.xpos_branch,
		"station": d.xpos_screen_station or "",
		"label": station_label(d.xpos_screen_station) if d.xpos_screen_station else "",
		"port": cint(d.xpos_screen_port) or SCREEN_PORT,
		"key": branch_key(d.xpos_branch),
		**_screens(d.xpos_branch),
	}


@frappe.whitelist()
def lan_screens(pos_profile: str) -> dict:
	"""For a cashier: the branch's screens to send tickets to, and the key they expect."""
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
	if not branch:
		return {"key": "", "branch": "", "sections": {}, "packing": []}
	screens = _screens(branch)
	if not screens["sections"] and not screens["packing"]:
		return {"key": "", "branch": branch, **screens}
	return {"key": branch_key(branch), "branch": branch, **screens}


FOUND_KEY = "xpos_screen_found:"


def found_addresses(device: str) -> list:
	"""The shop-network addresses a screen last reported (kept a week)."""
	return (frappe.cache().get_value(FOUND_KEY + device) or {}).get("ips") or []


@frappe.whitelist(methods=["POST"])
def screen_here(addresses=None) -> dict:
	"""A kitchen / packing screen tells where it is on the shop network (every few minutes), so the
	cashiers can reach it without anybody typing its address."""
	import ipaddress

	d = _this_device()
	if not d or d.status != "Approved" or not d.get("xpos_screen_kind"):
		return {"ok": False}
	ips = []
	for a in frappe.parse_json(addresses) if isinstance(addresses, str) else (addresses or []):
		try:
			ip = ipaddress.ip_address(str(a).strip())
		except ValueError:
			continue
		if ip.version == 4 and ip.is_private and not ip.is_loopback and not ip.is_link_local:
			ips.append(str(ip))
	frappe.cache().set_value(FOUND_KEY + d.name, {"ips": ips[:4], "at": frappe.utils.now()}, expires_in_sec=7 * 24 * 3600)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def save_device_screen(name: str, branch: str, data) -> dict:
	"""Owner: make a device of the branch a kitchen screen (of one section), a packing screen, or a
	normal till again."""
	_owner()
	branch = _branch(branch)
	data = frappe._dict(frappe.parse_json(data) if isinstance(data, str) else (data or {}))
	if not frappe.db.exists("POS Device", name):
		frappe.throw(_("Device not found"))
	kind = data.get("screen_kind") if data.get("screen_kind") in SCREEN_KINDS else ""
	station = data.get("screen_station") or ""
	if kind == "Kitchen":
		if not station or frappe.db.get_value("Kitchen Station", station, "branch") != branch:
			frappe.throw(_("Choose the kitchen section of this screen."))
	else:
		station = ""
	ip = (data.get("screen_ip") or "").strip()
	if ip:
		from xpos.api.restaurant import _clean_printer

		ip = _clean_printer({"ip": ip})["ip"]
	values = {
		"xpos_screen_kind": kind,
		"xpos_screen_station": station or None,
		# A cashier keeps its address too: the branch's cashiers share tables over the shop network.
		"xpos_screen_ip": ip if (kind or _lan_tables_on(branch)) else "",
		"xpos_screen_port": cint(data.get("screen_port")) or SCREEN_PORT,
	}
	if not frappe.db.get_value("POS Device", name, "xpos_branch"):
		values["xpos_branch"] = branch
	frappe.db.set_value("POS Device", name, values)
	frappe.cache.delete_value(f"xpos_screen_kind:{frappe.db.get_value('POS Device', name, 'device_id')}")
	return get_branch_printers(branch)


@frappe.whitelist(methods=["POST"])
def screen_events(events) -> dict:
	"""A screen on the shop network sends what happened (start, ready, handed over) with the time it
	happened; a ticket the server doesn't have yet (its cashier still offline) waits for next time."""
	events = frappe.parse_json(events) if isinstance(events, str) else (events or [])
	d = _this_device()
	if not (d and d.get("xpos_screen_kind")) and not frappe.has_permission("Kitchen Order", "write"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	from frappe.utils import get_datetime

	from xpos.xpos_restaurant.doctype.kitchen_order.kitchen_order import STATUS_TIMESTAMPS

	order = {"New": 0, "Preparing": 1, "Ready": 2, "Served": 3}
	done, waiting = [], []
	for e in events[:500]:
		eid, tid, status = e.get("eid"), (e.get("ticket") or "")[:140], e.get("status")
		if status not in order or not tid:
			done.append(eid)
			continue
		name = tid if frappe.db.exists("Kitchen Order", tid) else frappe.db.get_value("Kitchen Order", {"client_uuid": tid}, "name")
		if not name:
			waiting.append(eid)
			continue
		cur = frappe.db.get_value("Kitchen Order", name, ["status", "pos_profile"], as_dict=True)
		if d and d.get("xpos_branch") and frappe.db.get_value("POS Profile", cur.pos_profile, "xpos_branch") != d.xpos_branch:
			done.append(eid)  # another branch's ticket: not this screen's to change
			continue
		try:
			at = get_datetime(e.get("at"))
		except Exception:
			at = None
		values = {}
		field = STATUS_TIMESTAMPS.get(status)
		if field and at and not frappe.db.get_value("Kitchen Order", name, field):
			values[field] = at
		if cur.status != "Cancelled" and (order.get(cur.status, 0) < order[status] or e.get("undo")):
			values["status"] = status
		if values:
			frappe.db.set_value("Kitchen Order", name, values, update_modified=False)
		done.append(eid)
	return {"done": done, "waiting": waiting}
