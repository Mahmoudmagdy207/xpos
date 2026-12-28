# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""WhatsApp numbers linked by QR (WhatsApp Web), per branch.

The numbers run in a small service next to the bench (whatsapp-web/service.mjs, on 127.0.0.1).
This module is the system's side: the owner links numbers from the settings page, a customer's
message is answered here (menu, order link, complaints, closed), and the system sends receipts
and alerts through a connected number of the branch.

Per-branch settings live on the branch as JSON (``xpos_wa``):

	{"auto_reply": 1, "menu_text": "...", "order_text": "...", "complaints_text": "...",
	 "complaints_phone": "...", "receipt_takeaway": 0, "receipt_dine_in": 0,
	 "late_minutes": 15, "alert_number": "<number doc>", "alert_group": "<jid>", "alert_group_name": "..."}
"""

import hmac
import json
import os

import frappe
import requests
from frappe import _
from frappe.utils import cint, now_datetime

PORT = 47392
DOCTYPE = "XPOS WhatsApp Number"
MENU_EVERY_HOURS = 6

DEFAULTS = {
	"enabled": 1,  # the branch's WhatsApp (replies, receipts, alerts)
	"auto_reply": 1,
	"menu_auto": 1,  # the menu to any message (off: only 1 / 2 are answered)
	"menu_hours": 6,  # at most once every N hours per customer
	"menu_text": "أهلاً بيك 👋\nاكتب 1 للطلب 🍔\nاكتب 2 للشكاوى والاقتراحات",
	"order_text": "اطلب من هنا 👇\n{link}",
	"complaints_text": "آسفين لو حصل أي حاجة 🙏\nكلّمنا على الرقم ده وهنحلها فوراً:\n{phone}",
	"complaints_phone": "",
	"receipt_takeaway": 0,
	"receipt_dine_in": 0,
	"late_minutes": 15,
	"alert_number": "",
	"alert_group": "",
	"alert_group_name": "",
	"alert_phones": "",  # staff numbers: the alert when there is no group (official API)
}


# ------------------------------------------------------------------ the service


def _dir() -> str:
	return frappe.get_site_path("private", "xpos-whatsapp")


def _config() -> dict:
	"""This site's key for the service (made once); the service reads the same file."""
	path = os.path.join(_dir(), "config.json")
	try:
		with open(path) as f:
			cfg = json.load(f)
		if cfg.get("key"):
			return cfg
	except Exception:
		pass
	os.makedirs(_dir(), mode=0o700, exist_ok=True)
	port = cint(frappe.conf.get("webserver_port")) or 8000
	cfg = {"key": frappe.generate_hash(length=40), "callback": f"http://127.0.0.1:{port}", "host": frappe.local.site}
	with open(path, "w") as f:
		json.dump(cfg, f)
	os.chmod(path, 0o600)
	return cfg


def _service(path: str, data: dict | None = None, timeout: int = 10):
	"""Ask the service; None when it isn't running."""
	cfg = _config()
	headers = {"x-site": frappe.local.site, "x-key": cfg["key"]}
	url = f"http://127.0.0.1:{PORT}{path}"
	try:
		if data is None:
			r = requests.get(url, headers=headers, timeout=timeout)
		else:
			r = requests.post(url, headers=headers, json=data, timeout=timeout)
		return r.json() if r.ok else None
	except Exception:
		return None


def _check_key():
	"""Calls from the service carry this site's key."""
	sent = frappe.get_request_header("X-XPOS-WA-Key") or ""
	if not sent or not hmac.compare_digest(sent, _config()["key"]):
		frappe.throw(_("Not allowed"), frappe.PermissionError)


def _payload() -> dict:
	try:
		return json.loads(frappe.request.get_data(as_text=True) or "{}")
	except Exception:
		return dict(frappe.form_dict)


# ------------------------------------------------------------------ settings


def settings_of(branch: str | None) -> dict:
	out = dict(DEFAULTS)
	if branch and frappe.get_meta("Branch").has_field("xpos_wa"):
		try:
			out.update(json.loads(frappe.db.get_value("Branch", branch, "xpos_wa") or "{}"))
		except Exception:
			pass
	return out


def _clean_settings(data: dict) -> dict:
	out = {}
	for k, default in DEFAULTS.items():
		v = data.get(k, default)
		if isinstance(default, int):
			if k == "late_minutes":
				out[k] = max(0, min(cint(v), 600))
			elif k == "menu_hours":
				out[k] = max(1, min(cint(v) or 6, 168))
			else:
				out[k] = 1 if cint(v) else 0
		else:
			out[k] = str(v or "")[:1000]
	return out


def _owner():
	from xpos.api.kitchen_setup import _owner as owner

	owner()


def _branch(branch):
	from xpos.api.kitchen_setup import _branch as check

	return check(branch)


def _numbers(branch: str | None = None, connected_only: bool = False) -> list[dict]:
	filters = {"enabled": 1}
	if branch:
		filters["branch"] = branch
	if connected_only:
		filters["status"] = "open"
	return frappe.get_all(DOCTYPE, filters=filters, fields=["name", "label", "branch", "status", "phone", "session", "enabled"], order_by="creation asc", ignore_permissions=True)


@frappe.whitelist()
def get_setup(branch: str) -> dict:
	"""The settings page: the branch's numbers (live status) and its WhatsApp settings."""
	_owner()
	branch = _branch(branch)
	numbers = frappe.get_all(DOCTYPE, filters={"branch": branch}, fields=["name", "label", "status", "phone", "session", "enabled"], order_by="creation asc")
	running = _service("/health", timeout=3) is not None
	for n in numbers:
		live = _service(f"/status?id={n.session}", timeout=3) if running else None
		if live and live.get("status") != (n.status or "") and live.get("status") in ("open", "logged_out"):
			_set_status(n.name, live["status"], live.get("phone"))
		n["live"] = (live or {}).get("status") or ("stopped" if running else "no_service")
		n["today"] = sent_today(n.name)
		n.pop("session", None)
	from xpos.api.whatsapp import meta_configured

	return {
		"branch": branch,
		"numbers": numbers,
		"settings": settings_of(branch),
		"service": running,
		"official": meta_configured(),
		"switches": get_switches(),
	}


def whatsapp_off(branch: str | None = None) -> bool:
	"""WhatsApp turned off for every branch, or for this one."""
	if cint(frappe.db.get_default("xpos_wa_off")):
		return True
	return bool(branch) and not cint(settings_of(branch).get("enabled"))


@frappe.whitelist()
def get_switches() -> dict:
	"""The owner's switches for every branch at once."""
	return {"online_off": cint(frappe.db.get_default("xpos_online_off")), "whatsapp_off": cint(frappe.db.get_default("xpos_wa_off"))}


@frappe.whitelist(methods=["POST"])
def save_switches(online_off=None, whatsapp_off=None) -> dict:
	_owner()
	if online_off is not None:
		frappe.db.set_default("xpos_online_off", "1" if cint(online_off) else "0")
	if whatsapp_off is not None:
		frappe.db.set_default("xpos_wa_off", "1" if cint(whatsapp_off) else "0")
	return get_switches()


@frappe.whitelist(methods=["POST"])
def save_settings(branch: str, data) -> dict:
	_owner()
	branch = _branch(branch)
	data = frappe.parse_json(data) if isinstance(data, str) else (data or {})
	frappe.db.set_value("Branch", branch, "xpos_wa", json.dumps(_clean_settings(data), ensure_ascii=False))
	return get_setup(branch)


@frappe.whitelist(methods=["POST"])
def add_number(branch: str, label: str) -> dict:
	_owner()
	branch = _branch(branch)
	doc = frappe.get_doc({"doctype": DOCTYPE, "label": (label or "").strip()[:60] or _("WhatsApp"), "branch": branch, "enabled": 1, "status": "", "session": frappe.generate_hash(length=16)})
	doc.insert(ignore_permissions=True)
	return get_setup(branch)


def _doc(number: str):
	_owner()
	if not frappe.db.exists(DOCTYPE, number):
		frappe.throw(_("This number was removed."))
	return frappe.get_doc(DOCTYPE, number)


@frappe.whitelist(methods=["POST"])
def link(number: str) -> dict:
	"""Start linking: the QR to scan from the phone (WhatsApp > Linked devices)."""
	doc = _doc(number)
	got = _service("/start", {"id": doc.session}, timeout=20)
	if got is None:
		frappe.throw(_("The WhatsApp service isn't running on the server yet. It starts with the next update (within 10 minutes)."))
	return got


@frappe.whitelist()
def link_status(number: str) -> dict:
	doc = _doc(number)
	got = _service(f"/status?id={doc.session}", timeout=5) or {"status": "no_service", "qr": ""}
	if got.get("status") in ("open", "logged_out") and got.get("status") != doc.status:
		_set_status(doc.name, got["status"], got.get("phone"))
	return got


@frappe.whitelist(methods=["POST"])
def unlink(number: str) -> dict:
	doc = _doc(number)
	_service("/logout", {"id": doc.session}, timeout=15)
	_set_status(doc.name, "logged_out", doc.phone)
	return get_setup(doc.branch)


@frappe.whitelist(methods=["POST"])
def remove_number(number: str) -> dict:
	doc = _doc(number)
	_service("/logout", {"id": doc.session}, timeout=15)
	branch = doc.branch
	# Its customers move to the other numbers on their next message.
	frappe.db.delete(CHAT, {"number": doc.name})
	frappe.delete_doc(DOCTYPE, doc.name, ignore_permissions=True)
	return get_setup(branch)


@frappe.whitelist()
def groups(number: str) -> list[dict]:
	"""The WhatsApp groups of a linked number (to choose the work group for alerts)."""
	doc = _doc(number)
	return _service(f"/groups?id={doc.session}", timeout=15) or []


@frappe.whitelist(methods=["POST"])
def send_test(number: str, phone: str) -> dict:
	doc = _doc(number)
	from xpos.api.whatsapp import normalize_phone

	got = _service("/send", {"id": doc.session, "to": normalize_phone(phone), "text": _("✅ Test message from the restaurant system.")}, timeout=20) or {"ok": False, "error": "no_service"}
	return got


def _set_status(name: str, status: str, phone: str | None = None):
	values = {"status": status, "last_change": now_datetime()}
	if phone:
		values["phone"] = "+" + str(phone).lstrip("+")
	frappe.db.set_value(DOCTYPE, name, values, update_modified=False)


# ------------------------------------------------------------------ from the service


@frappe.whitelist(allow_guest=True, methods=["POST"])
def status_changed():
	_check_key()
	data = _payload()
	name = frappe.db.get_value(DOCTYPE, {"session": data.get("session")}, "name")
	if name and data.get("status") in ("open", "connecting", "logged_out"):
		_set_status(name, data["status"], data.get("phone"))
		frappe.db.commit()
	return {"ok": True}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def incoming():
	"""A customer wrote to one of the numbers: what to answer (nothing = no answer)."""
	_check_key()
	data = _payload()
	number = frappe.db.get_value(DOCTYPE, {"session": data.get("session")}, ["name", "branch", "enabled"], as_dict=True)
	if not number or not number.enabled:
		return {}
	phone = "".join(c for c in str(data.get("phone") or "") if c.isdigit())
	text = (data.get("text") or "").strip()
	from xpos.api.whatsapp import _log

	_log("In", phone or str(data.get("jid") or ""), "Received", text, number.name)
	if phone:
		_stick(phone, number.name)  # this customer hears from this number from now on
	reply = answer(number.branch, phone, text, chat=str(data.get("jid") or phone))
	if reply:
		_log("Out", phone or str(data.get("jid") or ""), "Sent", reply, number.name)
	frappe.db.commit()
	return {"reply": reply} if reply else {}


ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def answer(branch: str | None, phone: str, text: str, chat: str = "") -> str:
	"""The automatic answer (empty = say nothing: staff may be talking to this customer)."""
	s = settings_of(branch)
	if whatsapp_off(branch) or not cint(s.get("auto_reply")):
		return ""
	choice = text.translate(ARABIC_DIGITS).strip()
	key = f"xpos_wa_menu:{branch}:{chat or phone}"
	if choice in ("1", "2"):
		from xpos.api import online_hours

		state = online_hours.status(branch)
		if choice == "1":
			if not state["open"]:
				return state["message"]
			if not phone:
				return _("Open the menu from our page to order.")
			from xpos.api.whatsapp import order_link

			from urllib.parse import quote

			link = order_link(phone) + (f"&b={quote(branch)}" if branch else "")
			return (s.get("order_text") or DEFAULTS["order_text"]).replace("{link}", link)
		return (s.get("complaints_text") or DEFAULTS["complaints_text"]).replace("{phone}", s.get("complaints_phone") or "")
	# Anything else: the menu (if the owner wants it), at most once every few hours per chat.
	if not cint(s.get("menu_auto")) or frappe.cache.get_value(key):
		return ""
	frappe.cache.set_value(key, 1, expires_in_sec=(cint(s.get("menu_hours")) or MENU_EVERY_HOURS) * 3600)
	from xpos.api import online_hours

	state = online_hours.status(branch)
	menu = s.get("menu_text") or DEFAULTS["menu_text"]
	return menu if state["open"] else f"{state['message']}\n\n{menu}"


# ------------------------------------------------------------------ sending


CHAT = "XPOS WhatsApp Chat"


def _today_key(number: str) -> str:
	return f"xpos_wa_sent:{number}:{now_datetime().date()}"


def sent_today(number: str) -> int:
	return cint(frappe.cache.get_value(_today_key(number)))


def _count(number: str) -> None:
	frappe.cache.set_value(_today_key(number), sent_today(number) + 1, expires_in_sec=2 * 86400)


def _stick(phone: str, number: str) -> None:
	"""Remember which of our numbers this customer talks to."""
	try:
		name = frappe.db.get_value(CHAT, {"phone": phone}, "name")
		if name:
			frappe.db.set_value(CHAT, name, {"number": number, "last_at": now_datetime()}, update_modified=False)
		else:
			frappe.get_doc({"doctype": CHAT, "phone": phone, "number": number, "last_at": now_datetime()}).insert(ignore_permissions=True)
	except Exception:
		frappe.log_error("XPOS WhatsApp chat record failed")


def _order_for(branch: str | None, to: str, number: str | None) -> list:
	"""The numbers to try, best first: the one asked for; the customer's own number (the one they
	talk to); else the branch's connected number that sent the least today (the work is shared,
	no number carries it all); then the others; then any connected number."""
	connected = _numbers(connected_only=True)
	if not connected:
		return []
	by_name = {r.name: r for r in connected}
	first = []
	if number and number in by_name:
		first.append(by_name[number])
	if "@" not in str(to):
		mine = frappe.db.get_value(CHAT, {"phone": to}, "number")
		if mine and mine in by_name and by_name[mine] not in first:
			first.append(by_name[mine])
	branch_rows = sorted([r for r in connected if r.branch == branch], key=lambda r: sent_today(r.name))
	others = sorted([r for r in connected if r.branch != branch], key=lambda r: sent_today(r.name))
	out = []
	for r in first + branch_rows + others:
		if r not in out:
			out.append(r)
	return out


def send(branch: str | None, to: str, text: str, number: str | None = None, tpl=None) -> bool:
	"""Send to one customer (or a group) from ONE of our numbers: always the same number for the
	same customer, the work shared between the branch's numbers, the next one when one is down,
	else the official API (not to groups). Nothing when WhatsApp is off. Never raises."""
	if whatsapp_off(branch):
		return False
	if not qr_connected(branch):
		if "@" in str(to):
			return False  # a group: only a number linked by QR can write there
		from xpos.api.whatsapp import meta_configured, meta_send

		return meta_configured() and meta_send(to, text, tpl=tpl)
	try:
		for row in _order_for(branch, to, number):
			got = _service("/send", {"id": row.session, "to": to, "text": text}, timeout=90)
			if got and got.get("ok"):
				_count(row.name)
				if "@" not in str(to):
					_stick(to, row.name)
				return True
			if got and got.get("error") in ("not_on_whatsapp", "bad_number"):
				return False
	except Exception:
		frappe.log_error("XPOS WhatsApp send failed")
	return False


def qr_connected(branch: str | None = None) -> bool:
	"""A number linked by QR is connected (the branch's, or any)."""
	return bool(_numbers(branch, connected_only=True) or (branch and _numbers(connected_only=True)))


def connected(branch: str | None = None) -> bool:
	"""Something can send for this branch: a number linked by QR, or the official API."""
	if whatsapp_off(branch):
		return False
	from xpos.api.whatsapp import meta_configured

	return qr_connected(branch) or meta_configured()
