# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""The WhatsApp menu: numbered choices the owner adds (1 order, 2 hours, 3 location...).

One menu for every branch (frappe default ``xpos_wa_menu``); a branch may keep its own
(``menu_own`` + ``menu`` in the branch's WhatsApp settings). Each choice:

	{"key": "1", "label": "المنيو والطلب", "action": "order", "text": "اطلب من هنا 👇\\n{link}", "enabled": 1}

Actions: order (the order link), text (the owner's words), hours (the branch's hours, open or
closed now), location (a map link), complaints (the owner's words), staff (stop the automatic
answers for this customer for some hours and tell the work group), status (where their order is).
"""

import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

ACTIONS = ("order", "text", "hours", "location", "complaints", "staff", "status")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
KEYCAP = "\ufe0f\u20e3"

DEFAULT_MENU = {
	"greeting": "أهلاً بيك 👋 اختار رقم:",
	"staff_hours": 2,
	"options": [
		{"key": "1", "label": "المنيو والطلب 🍔", "action": "order", "text": "اطلب من هنا 👇\n{link}", "enabled": 1},
		{"key": "2", "label": "الشكاوى والاقتراحات", "action": "complaints", "text": "آسفين لو حصل أي حاجة 🙏\nكلّمنا على الرقم ده وهنحلها فوراً:\n{phone}", "enabled": 1},
		{"key": "3", "label": "مواعيد الفرع 🕒", "action": "hours", "text": "", "enabled": 0},
		{"key": "4", "label": "لوكيشن الفرع 📍", "action": "location", "text": "", "enabled": 0},
		{"key": "5", "label": "حالة طلبي 🛵", "action": "status", "text": "", "enabled": 0},
		{"key": "6", "label": "كلّم موظف 👤", "action": "staff", "text": "تمام، حد من فريقنا هيكلّمك حالاً 🙏", "enabled": 0},
	],
}


def clean(menu) -> dict:
	if isinstance(menu, str):
		try:
			menu = json.loads(menu or "{}")
		except Exception:
			menu = {}
	menu = menu if isinstance(menu, dict) else {}
	seen, options = set(), []
	for o in menu.get("options") or []:
		key = str(o.get("key") or "").translate(DIGITS).strip()[:2]
		action = o.get("action") if o.get("action") in ACTIONS else "text"
		if not key.isdigit() or key in seen:
			continue
		seen.add(key)
		options.append({"key": key, "label": str(o.get("label") or "")[:80], "action": action, "text": str(o.get("text") or "")[:1000], "enabled": 1 if cint(o.get("enabled", 1)) else 0})
	options.sort(key=lambda o: int(o["key"]))
	return {"greeting": str(menu.get("greeting") or DEFAULT_MENU["greeting"])[:500], "staff_hours": max(1, min(cint(menu.get("staff_hours")) or 2, 48)), "options": options[:9]}


def shared_menu() -> dict:
	raw = frappe.db.get_default("xpos_wa_menu")
	return clean(raw) if raw else clean(DEFAULT_MENU)


def menu_of(branch: str | None, settings: dict | None = None) -> dict:
	from xpos.api.wa_web import settings_of

	s = settings if settings is not None else settings_of(branch)
	if branch and cint(s.get("menu_own")) and s.get("menu"):
		return clean(s["menu"])
	return shared_menu()


def menu_text(menu: dict) -> str:
	lines = [menu["greeting"]]
	for o in menu["options"]:
		if o["enabled"]:
			lines.append(f"{o['key']}{KEYCAP} {o['label']}")
	return "\n".join(lines)


# ------------------------------------------------------------------ the answers


def _hours_text(branch: str | None) -> str:
	from xpos.api import online_hours

	h = online_hours.get_hours(branch)
	names = online_hours.DAY_NAMES
	state = online_hours.status(branch)
	head = "✅ مفتوحين دلوقتي" if state["open"] else state["message"]
	if not any(h["week"].values()):
		return head
	rows = []
	for d in [5, 6, 0, 1, 2, 3, 4]:  # Saturday first
		periods = h["week"].get(str(d)) or []
		rows.append(f"{names[d]}: " + ("، ".join(f"{_ampm(a)} لـ {_ampm(b)}" for a, b in periods) if periods else "إجازة"))
	return f"🕒 مواعيد فرع {branch}:\n" + "\n".join(rows) + f"\n\n{head}"


def _ampm(hm: str) -> str:
	h, m = (int(x) for x in hm.split(":"))
	return f"{(h % 12) or 12}{f':{m:02d}' if m else ''} {'ص' if h < 12 else 'م'}"


def _location_text(option: dict, branch: str | None) -> str:
	text = (option.get("text") or "").strip()
	if not text:
		return _("The branch's location isn't set yet.")
	from xpos.api.zones import parse_location

	loc = parse_location(text) if "maps" not in text and "http" not in text else None
	link = f"https://maps.google.com/?q={loc}" if loc else text
	return f"📍 فرع {branch or ''}:\n{link}".strip()


def _phones(phone: str) -> list[str]:
	"""The ways a customer's number may be written on an order."""
	d = "".join(c for c in phone if c.isdigit())
	out = {d, "+" + d}
	if d.startswith("20") and len(d) == 12:
		out |= {"0" + d[2:], "+20" + d[2:]}
	return list(out)


def _status_text(phone: str, branch: str | None) -> str:
	"""Where the customer's latest order of today is."""
	if not phone:
		return _("We couldn't find an order on this number today.")
	meta = frappe.get_meta("Sales Invoice")
	fields = ["name", "docstatus", "creation", "xpos_order_type", "xpos_placed", "xpos_delivery_status", "xpos_driver", "customer"]
	fields += [f for f in ("xpos_pickup", "xpos_pickup_at") if meta.has_field(f)]
	since = add_to_date(now_datetime(), hours=-14)
	rows = frappe.get_all(
		"Sales Invoice",
		filters={"xpos_contact_phone": ["in", _phones(phone)], "creation": [">", since], "docstatus": ["<", 2], "is_return": 0},
		fields=fields,
		order_by="creation desc",
		limit=1,
	)
	if not rows:
		custs = frappe.get_all("Customer", filters={"mobile_no": ["in", _phones(phone)]}, pluck="name", limit=5)
		if custs:
			rows = frappe.get_all("Sales Invoice", filters={"customer": ["in", custs], "creation": [">", since], "docstatus": ["<", 2], "is_return": 0}, fields=fields, order_by="creation desc", limit=1)
	if not rows:
		return _("We couldn't find an order on this number today.")
	r = rows[0]
	no = str(r.name).rsplit("-", 1)[-1].lstrip("0")
	if r.xpos_delivery_status == "Out":
		driver = frappe.db.get_value("Delivery Driver", r.xpos_driver, "driver_name") if r.xpos_driver else ""
		return f"🛵 طلبك رقم #{no} خرج مع الطيار{f' {driver}' if driver else ''} وفي الطريق ليك."
	if r.xpos_delivery_status == "Settled" or (r.docstatus == 1 and r.xpos_order_type == "Delivery"):
		return f"✅ طلبك رقم #{no} اتسلّم. بالهنا والشفا 🙏"
	if r.docstatus == 1:
		return f"✅ طلبك رقم #{no} اتسلّم. بالهنا والشفا 🙏"
	if not cint(r.xpos_placed):
		if cint(r.get("xpos_pickup")) and r.get("xpos_pickup_at"):
			at = get_datetime(r.xpos_pickup_at)
			return f"🕒 طلبك رقم #{no} متسجّل للاستلام الساعة {_ampm(at.strftime('%H:%M'))}، وهيدخل المطبخ قبل ميعاده."
		return f"📥 استلمنا طلبك رقم #{no} وهيدخل المطبخ حالاً."
	kitchen = frappe.get_all("Kitchen Order", filters={"order_ref": r.name, "is_cancellation": 0}, pluck="status")
	if kitchen and all(s in ("Ready", "Served") for s in kitchen):
		return f"✅ طلبك رقم #{no} جاهز" + (" وتقدر تيجي تستلمه." if r.xpos_order_type == "Takeaway" else " وهيخرج مع الطيار حالاً.")
	return f"👨‍🍳 طلبك رقم #{no} في المطبخ بيتحضّر دلوقتي."


def _staff(branch: str | None, phone: str, chat: str, menu: dict, number: str | None, name: str = "") -> None:
	"""Stop the automatic answers for this customer and tell the work group."""
	frappe.cache.set_value(human_key(branch, chat or phone), 1, expires_in_sec=menu["staff_hours"] * 3600)
	from xpos.api import wa_web

	s = wa_web.settings_of(branch)
	label = frappe.db.get_value(wa_web.DOCTYPE, number, "label") if number else ""
	text = f"👤 عميل عايز يكلّم حد{f' على رقم {label}' if label else ''}:\n{name} +{phone}".strip()
	frappe.enqueue("xpos.api.wa_menu.tell_staff", branch=branch, text=text, group=s.get("alert_group") or "", number=s.get("alert_number") or "", phones=s.get("alert_phones") or "", queue="short", enqueue_after_commit=True)


def tell_staff(branch, text, group="", number="", phones=""):
	from xpos.api import wa_web
	from xpos.api.whatsapp import normalize_phone

	ok = bool(group) and wa_web.send(branch, group, text, number=number or None)
	if not ok:
		for p in "".join(c if c.isdigit() else " " for c in phones).split():
			if len(p) >= 10:
				wa_web.send(branch, normalize_phone(p), text)


def human_key(branch, chat) -> str:
	return f"xpos_wa_human:{branch}:{chat}"


def answer(branch: str | None, phone: str, text: str, chat: str = "", number: str | None = None, name: str = "") -> str:
	"""The automatic answer to a customer's message (empty = say nothing)."""
	from xpos.api import online_hours, wa_web

	s = wa_web.settings_of(branch)
	if wa_web.whatsapp_off(branch) or not cint(s.get("auto_reply")):
		return ""
	who = chat or phone
	if frappe.cache.get_value(human_key(branch, who)):
		return ""  # a member of staff is talking to this customer
	menu = menu_of(branch, s)
	choice = text.translate(DIGITS).strip()
	option = next((o for o in menu["options"] if o["enabled"] and o["key"] == choice), None)
	if option:
		action = option["action"]
		state = online_hours.status(branch)
		if action == "order":
			if not state["open"]:
				return state["message"]
			if not phone:
				return _("Open the menu from our page to order.")
			from urllib.parse import quote

			from xpos.api.whatsapp import order_link

			link = order_link(phone) + (f"&b={quote(branch)}" if branch else "")
			return (option["text"] or "{link}").replace("{link}", link)
		if action == "complaints":
			return (option["text"] or "").replace("{phone}", s.get("complaints_phone") or "")
		if action == "hours":
			return _hours_text(branch)
		if action == "location":
			return _location_text(option, branch)
		if action == "status":
			return _status_text(phone, branch)
		if action == "staff":
			_staff(branch, phone, who, menu, number, name)
			return option["text"] or _("Someone from our team will talk to you shortly 🙏")
		return option["text"]
	# Anything else: the menu (if the owner wants it), at most once every few hours per chat.
	key = f"xpos_wa_menu:{branch}:{who}"
	if not cint(s.get("menu_auto")) or frappe.cache.get_value(key):
		return ""
	frappe.cache.set_value(key, 1, expires_in_sec=(cint(s.get("menu_hours")) or 6) * 3600)
	state = online_hours.status(branch)
	body = menu_text(menu)
	return body if state["open"] else f"{state['message']}\n\n{body}"


# ------------------------------------------------------------------ settings page


@frappe.whitelist()
def get_menu(branch: str | None = None) -> dict:
	from xpos.api.wa_web import _owner, settings_of

	_owner()
	s = settings_of(branch) if branch else {}
	return {"shared": shared_menu(), "own": cint(s.get("menu_own")), "branch_menu": clean(s.get("menu")) if s.get("menu") else shared_menu(), "actions": list(ACTIONS)}


@frappe.whitelist(methods=["POST"])
def save_menu(menu, branch: str | None = None, own=0) -> dict:
	"""The shared menu (no branch), or a branch's own menu (own=1) / back to the shared (own=0)."""
	from xpos.api.wa_web import _branch, _owner, settings_of

	_owner()
	menu = clean(menu)
	if not branch:
		frappe.db.set_default("xpos_wa_menu", json.dumps(menu, ensure_ascii=False))
		return get_menu()
	branch = _branch(branch)
	s = settings_of(branch)
	s["menu_own"] = 1 if cint(own) else 0
	if cint(own):
		s["menu"] = menu
	frappe.db.set_value("Branch", branch, "xpos_wa", json.dumps(s, ensure_ascii=False))
	return get_menu(branch)
