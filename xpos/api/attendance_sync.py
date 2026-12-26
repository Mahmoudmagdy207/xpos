"""Fingerprint devices (Hikvision / ZKTeco) → attendance.

A small program on a computer in the branch ("attendance sync", the agent) pulls the punches and the
people from the devices on its network and sends them here. Each punch is kept as it came (XPOS Raw
Punch); a device code linked to an employee (XPOS Device Person) turns its punches into check-ins:
the first punch of a shift is the clock-in, the next ones the clock-out (the shift runs from its
first punch to its last), a repeat within two minutes is not counted. Codes not linked yet keep
their punches until the owner links them (then they count). The same works from an exported file
(Hikvision iVMS "Original Records" CSV) to try it out.
"""

import csv
import hashlib
import io
import json
import secrets
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, now_datetime

REPEAT_MINUTES = 2
AGENT_HEADER = "X-XPOS-Agent"


# ---------------------------------------------------------------- guards


def _manager(write: bool = False) -> None:
	from xpos.api.staff import _guard

	_guard(write, "fingerprint")


def _hash(token: str) -> str:
	return hashlib.sha256(token.encode()).hexdigest()


def _agent() -> str:
	"""The agent calling (by its token), or stop."""
	token = frappe.get_request_header(AGENT_HEADER) or ""
	name = frappe.db.get_value("XPOS Attendance Agent", {"token_hash": _hash(token), "enabled": 1}, "name") if token else None
	if not name:
		frappe.throw(_("This computer is not paired. Pair it again from the attendance sync program."), frappe.AuthenticationError)
	frappe.db.set_value("XPOS Attendance Agent", name, "last_seen", now_datetime(), update_modified=False)
	frappe.set_user("Administrator")  # the agent writes punches only through the functions below
	return name


def _local_time(value):
	"""A device time (with or without its zone) as the server's local time."""
	from zoneinfo import ZoneInfo

	from dateutil import parser
	from frappe.utils import get_system_timezone

	dt = parser.parse(str(value).strip())
	if dt.tzinfo:
		dt = dt.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)
	return dt


# ---------------------------------------------------------------- the agent


@frappe.whitelist(methods=["POST"])
def pair(agent_name: str) -> dict:
	"""Called by the agent right after the owner / a manager signed in on it: gives its token."""
	_manager(True)
	token = secrets.token_urlsafe(32)
	label = (agent_name or "Computer")[:100]
	# The same computer paired again: it keeps its record (and its devices), with a new key.
	same = frappe.get_all("XPOS Attendance Agent", filters={"agent_name": label}, pluck="name", order_by="creation asc")
	if same:
		name = same[0]
		frappe.db.set_value("XPOS Attendance Agent", name, {"token_hash": _hash(token), "enabled": 1, "paired_by": frappe.session.user, "last_seen": now_datetime()})
		_merge_agents(name, same[1:])
		return {"token": token, "agent": name}
	doc = frappe.get_doc(
		{"doctype": "XPOS Attendance Agent", "agent_name": label, "token_hash": _hash(token), "enabled": 1, "paired_by": frappe.session.user, "last_seen": now_datetime()}
	).insert(ignore_permissions=True)
	return {"token": token, "agent": doc.name}


def _merge_agents(keep: str, others: list[str]) -> None:
	"""Older records of the same computer (paired more than once): one stays."""
	for old in others:
		frappe.db.set_value("XPOS Attendance Device", {"agent": old}, "agent", keep, update_modified=False)
		frappe.delete_doc("XPOS Attendance Agent", old, force=1, ignore_permissions=True)


def tidy_agents() -> None:
	"""One record per computer name (the one seen last keeps its key)."""
	by_name: dict = {}
	for a in frappe.get_all("XPOS Attendance Agent", fields=["name", "agent_name"], order_by="last_seen desc"):
		by_name.setdefault(a.agent_name, []).append(a.name)
	for names in by_name.values():
		if len(names) > 1:
			_merge_agents(names[0], names[1:])


@frappe.whitelist(allow_guest=True)
def agent_config(version: str = "") -> dict:
	"""The devices to pull (with their passwords, which the owner typed on the web)."""
	agent = _agent()
	if version:
		frappe.db.set_value("XPOS Attendance Agent", agent, "version", version[:40], update_modified=False)
	from frappe.utils.password import get_decrypted_password

	devices = []
	# Devices typed on the web (with their password there); the ones added on a computer keep
	# their password on that computer only, and that computer pulls them itself.
	for d in frappe.get_all(
		"XPOS Attendance Device",
		filters={"enabled": 1, "agent": ["is", "not set"]},
		fields=["name", "device_name", "branch", "brand", "ip", "port", "username"],
	):
		devices.append({**d, "password": get_decrypted_password("XPOS Attendance Device", d.name, "password", raise_exception=False) or ""})
	enabled = {
		d.agent_key: d.enabled
		for d in frappe.get_all("XPOS Attendance Device", filters={"agent_key": ["is", "set"]}, fields=["agent_key", "enabled"])
	}
	frappe.db.commit()
	import time

	# server_epoch: the right time (this server keeps its clock right), for setting device clocks.
	return {"devices": devices, "mine": enabled, "server_time": str(now_datetime()), "server_epoch": time.time(), "interval_minutes": 5}


@frappe.whitelist(allow_guest=True)
def agent_branches() -> list[str]:
	_agent()
	return frappe.get_all("Branch", pluck="name", order_by="name")


@frappe.whitelist(allow_guest=True, methods=["POST"])
def register_device(key: str, device_name: str, branch: str, brand: str = "Hikvision", ip: str = "", port: int = 80, username: str = "", serial: str = "", model: str = "") -> dict:
	"""A device added on the agent computer (its password stays there): shown on the web to link
	its people to the employees."""
	agent = _agent()
	if not frappe.db.exists("Branch", branch):
		frappe.throw(_("Choose the branch."))
	# The key is made on the computer (unique): found even if the computer was paired again.
	name = frappe.db.get_value("XPOS Attendance Device", {"agent_key": key}, "name") if key else None
	doc = frappe.get_doc("XPOS Attendance Device", name) if name else frappe.new_doc("XPOS Attendance Device")
	doc.update(
		{
			"device_name": (device_name or "Device")[:100],
			"branch": branch,
			"brand": brand if brand in ("Hikvision", "ZKTeco") else "Hikvision",
			"ip": (ip or "")[:100],
			"port": cint(port) or 80,
			"username": (username or "")[:100],
			"agent": agent,
			"agent_key": key[:100],
		}
	)
	if serial:
		doc.serial = serial[:80]
	if model:
		doc.model = model[:80]
	doc.enabled = 1  # added / changed on the computer: pulled again
	doc.save(ignore_permissions=True)
	frappe.db.commit()
	return {"name": doc.name, "enabled": doc.enabled}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def remove_device(key: str) -> dict:
	"""Removed on the agent computer: it stops being pulled (its punches stay)."""
	_agent()
	name = frappe.db.get_value("XPOS Attendance Device", {"agent_key": key}, "name") if key else None
	if name:
		frappe.db.set_value("XPOS Attendance Device", name, "enabled", 0)
		frappe.db.commit()
	return {"ok": True}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def report(device: str, ok: int = 1, error: str = "", serial: str = "", model: str = "", clock_drift: int = 0) -> dict:
	_agent()
	if not frappe.db.exists("XPOS Attendance Device", device):
		return {"ok": False}
	values = {"last_error": "" if cint(ok) else (error or "")[:500], "clock_drift": cint(clock_drift)}
	if cint(ok):
		values["last_sync"] = now_datetime()
	if serial:
		values["serial"] = serial[:80]
	if model:
		values["model"] = model[:80]
	frappe.db.set_value("XPOS Attendance Device", device, values, update_modified=False)
	frappe.db.commit()
	return {"ok": True}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def push_people(device: str, people: str | list) -> dict:
	"""The people on the device (code + name): new ones show up to be linked."""
	_agent()
	rows = json.loads(people) if isinstance(people, str) else people
	added = _save_people(device, rows)
	frappe.db.commit()
	return {"added": added}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def push_punches(device: str, punches: str | list) -> dict:
	"""Punches pulled from the device. Safe to send again (each one is kept once)."""
	_agent()
	rows = json.loads(punches) if isinstance(punches, str) else punches
	res = _save_punches(device, rows, source="agent")
	frappe.db.commit()
	return res


# ---------------------------------------------------------------- saving


def _clean_code(code) -> str:
	return str(code or "").strip().lstrip("'").strip()


def _save_people(device: str, rows: list) -> int:
	if not frappe.db.exists("XPOS Attendance Device", device):
		frappe.throw(_("Device not found."))
	added = 0
	for r in rows or []:
		code = _clean_code(r.get("code"))
		if not code:
			continue
		name = frappe.db.get_value("XPOS Device Person", {"device": device, "code": code}, "name")
		label = str(r.get("name") or "").strip()[:140]
		if name:
			if label:
				frappe.db.set_value("XPOS Device Person", name, "device_name", label, update_modified=False)
			continue
		frappe.get_doc({"doctype": "XPOS Device Person", "device": device, "code": code, "device_name": label}).insert(ignore_permissions=True)
		added += 1
	return added


def _save_punches(device: str, rows: list, source: str) -> dict:
	if not frappe.db.exists("XPOS Attendance Device", device):
		frappe.throw(_("Device not found."))
	new, codes, people = 0, set(), []
	for r in rows or []:
		code = _clean_code(r.get("code"))
		if not code or not r.get("time"):
			continue
		try:
			at = _local_time(r["time"])
		except Exception:
			continue
		key = f"{device}|{code}|{at:%Y-%m-%d %H:%M:%S}"
		if frappe.db.exists("XPOS Raw Punch", {"punch_key": key}):
			continue
		frappe.get_doc(
			{"doctype": "XPOS Raw Punch", "device": device, "code": code, "time": at, "device_status": str(r.get("status") or "")[:60], "punch_key": key, "state": "Waiting", "source": source}
		).insert(ignore_permissions=True)
		new += 1
		codes.add(code)
		if r.get("name"):
			people.append({"code": code, "name": r.get("name")})
	_save_people(device, people)
	recorded = sum(_process(device, code) for code in codes)
	return {"new": new, "recorded": recorded}


def _process(device: str, code: str) -> int:
	"""Turn the waiting punches of a linked code into check-ins (oldest first)."""
	from xpos.xpos_restaurant import staff as S

	employee = frappe.db.get_value("XPOS Device Person", {"device": device, "code": code}, "employee")
	if not employee:
		return 0
	brand = frappe.db.get_value("XPOS Attendance Device", device, "brand") or "Device"
	done = 0
	for p in frappe.get_all("XPOS Raw Punch", filters={"device": device, "code": code, "state": ["in", ["Waiting", "Problem"]]}, fields=["name", "time"], order_by="time asc"):
		ts = get_datetime(p.time)
		near = frappe.get_all(
			"Employee Checkin",
			filters={"employee": employee, "time": ["between", [ts - timedelta(minutes=REPEAT_MINUTES), ts + timedelta(minutes=REPEAT_MINUTES)]]},
			pluck="name",
			limit=1,
		)
		if near:
			frappe.db.set_value("XPOS Raw Punch", p.name, {"state": "Repeated", "employee": employee, "checkin": near[0], "note": ""}, update_modified=False)
			continue
		try:
			state, _last, _first = S.state_of(employee, ts)
			action = "in" if state == "off" else "out"
			res = S.record(employee, ts, source=f"Fingerprint ({brand})", action=action)
			# Clocked in today: the daily meal waits on the cashier (as with the phone / the till);
			# not for old punches pulled later.
			if action == "in" and now_datetime() - ts < timedelta(hours=12):
				try:
					from xpos.api.attendance import queue_meal

					branch = frappe.db.get_value("XPOS Attendance Device", device, "branch")
					queue_meal(employee, ts, branch, (res or {}).get("shift") if isinstance(res, dict) else None)
				except Exception:
					frappe.log_error(title="XPOS: staff meal from fingerprint")
			checkin = frappe.db.get_value("Employee Checkin", {"employee": employee, "time": ts}, "name")
			frappe.db.set_value("XPOS Raw Punch", p.name, {"state": "Recorded", "employee": employee, "checkin": checkin, "note": ""}, update_modified=False)
			done += 1
		except Exception as e:
			frappe.db.set_value("XPOS Raw Punch", p.name, {"state": "Problem", "employee": employee, "note": str(getattr(e, "message", "") or e)[:300]}, update_modified=False)
	return done


# ---------------------------------------------------------------- the web screens


@frappe.whitelist()
def overview() -> dict:
	_manager()
	tidy_agents()
	devices = frappe.get_all(
		"XPOS Attendance Device",
		fields=["name", "device_name", "branch", "brand", "ip", "port", "username", "enabled", "serial", "model", "last_sync", "clock_drift", "last_error", "agent"],
		order_by="device_name",
	)
	agents = {a.name: a.agent_name for a in frappe.get_all("XPOS Attendance Agent", fields=["name", "agent_name"])}
	for d in devices:
		d["people"] = frappe.db.count("XPOS Device Person", {"device": d.name})
		d["unlinked"] = frappe.db.count("XPOS Device Person", {"device": d.name, "employee": ["is", "not set"]})
		d["waiting"] = frappe.db.count("XPOS Raw Punch", {"device": d.name, "state": ["in", ["Waiting", "Problem"]]})
		d["agent_name"] = agents.get(d.agent, "")
	agents = frappe.get_all("XPOS Attendance Agent", fields=["name", "agent_name", "enabled", "last_seen", "version"], order_by="last_seen desc")
	return {"devices": devices, "agents": agents, "server_time": str(now_datetime())[:16], "can_edit": _can_edit()}


def _can_edit() -> bool:
	try:
		_manager(True)
		return True
	except frappe.PermissionError:
		return False


@frappe.whitelist()
def new_codes() -> int:
	"""Codes on the devices not linked to an employee yet (for the alert on the staff page)."""
	_manager()
	return frappe.db.count("XPOS Device Person", {"employee": ["is", "not set"]})


@frappe.whitelist(methods=["POST"])
def save_device(data: str | dict) -> str:
	_manager(True)
	d = json.loads(data) if isinstance(data, str) else dict(data)
	doc = frappe.get_doc("XPOS Attendance Device", d["name"]) if d.get("name") else frappe.new_doc("XPOS Attendance Device")
	for f in ("device_name", "branch", "brand", "ip", "username"):
		if f in d:
			doc.set(f, (d.get(f) or "").strip() if isinstance(d.get(f), str) else d.get(f))
	doc.port = cint(d.get("port")) or 80
	doc.enabled = 1 if cint(d.get("enabled", 1)) else 0
	if d.get("password"):  # typed by the owner; kept encrypted
		doc.password = d["password"]
	doc.save(ignore_permissions=True)
	return doc.name


@frappe.whitelist(methods=["POST"])
def remove_agent(agent: str) -> None:
	"""A computer that doesn't pull anymore: its key stops working (its devices and punches stay)."""
	_manager(True)
	frappe.db.set_value("XPOS Attendance Device", {"agent": agent}, "agent", None, update_modified=False)
	frappe.delete_doc("XPOS Attendance Agent", agent, force=1, ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def set_agent(agent: str, enabled: int) -> None:
	_manager(True)
	frappe.db.set_value("XPOS Attendance Agent", agent, "enabled", 1 if cint(enabled) else 0)


@frappe.whitelist()
def people(device: str) -> list[dict]:
	_manager()
	rows = frappe.get_all("XPOS Device Person", filters={"device": device}, fields=["name", "code", "device_name", "employee", "employee_name"])
	for r in rows:
		r["punches"] = frappe.db.count("XPOS Raw Punch", {"device": device, "code": r.code})
		r["waiting"] = frappe.db.count("XPOS Raw Punch", {"device": device, "code": r.code, "state": ["in", ["Waiting", "Problem"]]})
		last = frappe.get_all("XPOS Raw Punch", filters={"device": device, "code": r.code}, fields=["time"], order_by="time desc", limit=1)
		r["last"] = str(last[0].time)[:16] if last else ""
	rows.sort(key=lambda r: (bool(r.employee), int(r.code) if r.code.isdigit() else 10**9, r.code))
	return rows


@frappe.whitelist(methods=["POST"])
def link(person: str, employee: str | None = None) -> dict:
	"""Link a device code to an employee (or unlink it): its waiting punches count now."""
	_manager(True)
	doc = frappe.get_doc("XPOS Device Person", person)
	if employee:
		taken = frappe.db.get_value("XPOS Device Person", {"device": doc.device, "employee": employee, "name": ["!=", doc.name]}, "code")
		if taken:
			frappe.throw(_("This employee is already linked to code {0} on this device.").format(taken))
	doc.employee = employee or None
	doc.save(ignore_permissions=True)
	recorded = _process(doc.device, doc.code) if employee else 0
	return {"recorded": recorded}


@frappe.whitelist()
def punches(device: str, state: str | None = None, code: str | None = None, limit: int = 300) -> list[dict]:
	_manager()
	filters = {"device": device}
	if state:
		filters["state"] = state
	if code:
		filters["code"] = code
	rows = frappe.get_all(
		"XPOS Raw Punch", filters=filters, fields=["code", "time", "device_status", "state", "note", "employee"], order_by="time desc", limit_page_length=min(cint(limit) or 300, 2000)
	)
	names = {p.code: p.device_name for p in frappe.get_all("XPOS Device Person", filters={"device": device}, fields=["code", "device_name"])}
	for r in rows:
		r["time"] = str(r.time)[:19]
		r["device_name"] = names.get(r.code, "")
	return rows


@frappe.whitelist(methods=["POST"])
def retry(device: str) -> dict:
	"""Try the punches that had a problem again (after adding a shift, linking a branch…)."""
	_manager(True)
	codes = set(frappe.get_all("XPOS Raw Punch", filters={"device": device, "state": ["in", ["Waiting", "Problem"]]}, pluck="code"))
	return {"recorded": sum(_process(device, c) for c in codes)}


@frappe.whitelist(methods=["POST"])
def upload_file(device: str, content: str) -> dict:
	"""An exported punches file (iVMS-4200 "Original Records" CSV, or any CSV with a person id and
	a time column)."""
	_manager(True)
	text = content.lstrip("\ufeff")
	reader = csv.DictReader(io.StringIO(text))
	cols = {c.lower().strip(): c for c in (reader.fieldnames or [])}

	def col(*names):
		for n in names:
			for k, v in cols.items():
				if k == n or n in k:
					return v
		return None

	c_code = col("person id", "employee id", "user id", "ac-no", "no.", "id")
	c_time = col("time", "date time", "datetime")
	c_name = col("name")
	c_status = col("attendance status", "status", "state")
	if not c_code or not c_time:
		frappe.throw(_("The file needs a person id column and a time column."))
	rows = [
		{"code": r.get(c_code), "time": r.get(c_time), "name": r.get(c_name) if c_name else "", "status": r.get(c_status) if c_status else ""}
		for r in reader
		if r.get(c_code) and r.get(c_time)
	]
	res = _save_punches(device, rows, source="file")
	res["rows"] = len(rows)
	return res
