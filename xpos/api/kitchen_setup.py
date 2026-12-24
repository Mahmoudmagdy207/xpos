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
		["xpos_packing_screen", "xpos_packing_copy", "xpos_packing_printer_ip", "xpos_packing_printer_port", "xpos_packing_paper_width", "xpos_packing_users", "xpos_late_minutes"],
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


@frappe.whitelist(methods=["POST"])
def save_branch_kitchen(branch: str, data) -> dict:
	"""Owner: the branch's kitchen switches and packing station (copied to its tills, so the
	cashier knows offline what to print)."""
	_owner()
	branch = _branch(branch)
	from xpos.xpos_restaurant.branches import branch_profiles

	data = frappe._dict(frappe.parse_json(data) if isinstance(data, str) else (data or {}))
	packing = frappe._dict(data.get("packing") or {})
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
	fields += [f for f in ("xpos_branch", "xpos_device_kind") if meta.has_field(f)]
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
			}
		)
	return {"branches": branches, "branch": branch, "can_edit": is_owner(), "tills": tills, "devices": devices}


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
