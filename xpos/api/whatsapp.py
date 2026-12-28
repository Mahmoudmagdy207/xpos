# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""WhatsApp ordering.

A customer writes to the restaurant's WhatsApp number. The webhook answers with a personal,
signed link to the menu page (/xpos-order). The order placed there becomes an open tab (draft
invoice) of the configured POS Profile and a kitchen ticket; the customer gets a confirmation and,
when the kitchen marks the order ready, a second message.
"""

import base64
import binascii
import hashlib
import hmac
import json
import re
import time

import frappe
import requests
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, flt, fmt_money, get_url
from werkzeug.wrappers import Response

SETTINGS = "XPOS WhatsApp Settings"
MAX_LINES = 60
MAX_QTY = 50


# ------------------------------------------------------------------ settings & helpers


def get_settings():
	return frappe.get_cached_doc(SETTINGS)


def _secret() -> bytes:
	from frappe.utils.password import get_encryption_key

	return (get_encryption_key() + ":xpos-order-link").encode()


def normalize_phone(phone: str | None) -> str:
	"""Digits only, in international form without '+', as WhatsApp sends it. A local Egyptian
	number (01xxxxxxxxx) is assumed to be +20."""
	digits = re.sub(r"\D", "", phone or "")
	digits = digits.removeprefix("00")
	if len(digits) == 11 and digits.startswith("01"):
		digits = "2" + digits
	return digits


def make_order_token(phone: str, hours: int | None = None) -> str:
	hours = hours or cint(get_settings().link_expiry_hours) or 12
	payload = f"{normalize_phone(phone)}|{int(time.time()) + hours * 3600}"
	body = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
	sig = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()[:32]
	return f"{body}.{sig}"


def read_order_token(token: str | None) -> str | None:
	"""The customer's phone if the token is genuine and not expired, else None."""
	if not token or "." not in token:
		return None
	body, sig = token.rsplit(".", 1)
	expected = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()[:32]
	if not hmac.compare_digest(sig, expected):
		return None
	try:
		phone, expires = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode().split("|")
	except (ValueError, UnicodeDecodeError, binascii.Error):
		return None
	if int(expires) < time.time():
		return None
	return phone


def order_link(phone: str) -> str:
	return get_url(f"/xpos-order?t={make_order_token(phone)}")


def _log(direction: str, phone: str, status: str, message: str = "", reference: str = "", error: str = ""):
	try:
		frappe.get_doc(
			{
				"doctype": "XPOS WhatsApp Log",
				"direction": direction,
				"phone": phone,
				"status": status,
				"message": (message or "")[:2000],
				"reference": (reference or "")[:140],
				"error": (error or "")[:2000],
			}
		).insert(ignore_permissions=True)
	except Exception:  # noqa: BLE001 - an audit log must never break a sale or a webhook
		frappe.log_error("XPOS WhatsApp log failed")


def send_text(phone: str, body: str, reference: str = "", branch: str | None = None, tpl=None) -> bool:
	"""Send a text message: through a number of the branch linked by QR when there is one, else
	the WhatsApp Cloud API. Never raises: failures are logged."""
	try:
		from xpos.api import wa_web

		if not branch and reference and frappe.db.exists("Sales Invoice", reference):
			from xpos.xpos_restaurant.branches import profile_branch

			branch = profile_branch(frappe.db.get_value("Sales Invoice", reference, "pos_profile"))
		if wa_web.whatsapp_off(branch):
			return False
		if wa_web.qr_connected(branch):
			ok = wa_web.send(branch, normalize_phone(phone), body)
			_log("Out", phone, "Sent" if ok else "Failed", body, reference, "" if ok else "WhatsApp send failed")
			return ok
	except Exception:
		frappe.log_error("XPOS WhatsApp (QR) send failed")
	return meta_send(phone, body, reference, tpl=tpl)


# ------------------------------------------------------------------ official API templates
# Meta lets a business write freely only to a customer who wrote in the last 24 hours. Anyone
# else gets an approved template (the owner makes them once in Meta, names them here).

TEMPLATE_KINDS = ("receipt", "cancelled", "accepted", "ready", "alert")


def templates() -> dict:
	try:
		data = json.loads(frappe.db.get_default("xpos_wa_templates") or "{}")
	except Exception:
		data = {}
	out = {"lang": str(data.get("lang") or "ar")[:10]}
	for k in TEMPLATE_KINDS:
		out[k] = str(data.get(k) or "").strip()[:100]
	return out


def save_templates(data: dict) -> dict:
	clean = {"lang": str((data or {}).get("lang") or "ar").strip()[:10] or "ar"}
	for k in TEMPLATE_KINDS:
		clean[k] = re.sub(r"[^a-z0-9_]", "", str((data or {}).get(k) or "").strip().lower())[:100]
	frappe.db.set_default("xpos_wa_templates", json.dumps(clean))
	return templates()


def _window_open(phone: str) -> bool:
	"""Did this customer write to us in the last 24 hours (free-form messages allowed)?"""
	from frappe.utils import add_to_date, now_datetime

	return bool(
		frappe.db.exists(
			"XPOS WhatsApp Log",
			{"direction": "In", "phone": ["in", [phone, "+" + phone]], "creation": [">", add_to_date(now_datetime(), hours=-23, minutes=-30)]},
		)
	)


def _param(value) -> str:
	"""A template blank: Meta refuses new lines, tabs and long runs of spaces in it."""
	text = re.sub(r"[\r\n\t]+", " · ", str(value if value is not None else ""))
	text = re.sub(r" {4,}", "   ", text).strip()
	return (text or "-")[:900]


def _meta_post(payload: dict, phone: str, body: str, reference: str) -> tuple[bool, str]:
	settings = get_settings()
	token = settings.get_password("access_token", raise_exception=False) if settings.access_token else None
	if not (settings.enabled and settings.phone_number_id and token):
		return False, "WhatsApp is not configured"
	url = f"https://graph.facebook.com/{settings.graph_api_version or 'v21.0'}/{settings.phone_number_id}/messages"
	try:
		response = requests.post(url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, json={"messaging_product": "whatsapp", "to": normalize_phone(phone), **payload}, timeout=15)
	except requests.RequestException as e:
		return False, str(e)
	if response.status_code >= 400:
		return False, response.text
	return True, ""


def meta_configured() -> bool:
	settings = get_settings()
	return bool(settings.enabled and settings.phone_number_id and settings.access_token)


def meta_send(phone: str, body: str, reference: str = "", tpl=None) -> bool:
	"""Through the official WhatsApp Cloud API (Meta): the full text to a customer who wrote in the
	last 24 hours; else the approved template of this kind (``tpl`` = (kind, [blanks])), if the
	owner named one. Never raises."""
	phone = normalize_phone(phone)
	tpls = templates()
	name = tpls.get(tpl[0]) if tpl else ""
	use_template = bool(name) and not _window_open(phone)
	if not use_template:
		ok, err = _meta_post({"type": "text", "text": {"body": body, "preview_url": True}}, phone, body, reference)
		# Outside the 24 hours Meta refuses free text (re-engagement): the template then.
		if ok or not name or "131047" not in err:
			_log("Out", phone, "Sent" if ok else "Failed", body, reference, err)
			return ok
	components = [{"type": "body", "parameters": [{"type": "text", "text": _param(v)} for v in (tpl[1] or [])]}] if tpl and tpl[1] else []
	ok, err = _meta_post({"type": "template", "template": {"name": name, "language": {"code": tpls["lang"]}, "components": components}}, phone, body, reference)
	_log("Out", phone, "Sent" if ok else "Failed", f"[{name}] {body}", reference, err)
	return ok


def _fill(template: str | None, **values) -> str:
	text = template or ""
	for key, value in values.items():
		text = text.replace("{" + key + "}", str(value))
	return text


# ------------------------------------------------------------------ webhook


def _valid_signature(raw: bytes, header: str | None) -> bool:
	settings = get_settings()
	secret = settings.get_password("app_secret", raise_exception=False) if settings.app_secret else None
	if not secret:
		# Without an app secret the webhook cannot tell Meta from anyone else: refuse.
		return False
	if not header or not header.startswith("sha256="):
		return False
	expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
	return hmac.compare_digest(header[7:], expected)


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def webhook():
	settings = get_settings()
	request = frappe.request

	if request.method == "GET":
		args = request.args
		if (
			args.get("hub.mode") == "subscribe"
			and settings.verify_token
			and hmac.compare_digest(args.get("hub.verify_token") or "", settings.verify_token)
		):
			return Response(args.get("hub.challenge") or "", mimetype="text/plain")
		return Response("forbidden", status=403, mimetype="text/plain")

	raw = request.get_data() or b""
	if not _valid_signature(raw, request.headers.get("X-Hub-Signature-256")):
		return Response("invalid signature", status=401, mimetype="text/plain")
	if not settings.enabled:
		return Response("disabled", status=200, mimetype="text/plain")

	try:
		payload = json.loads(raw or b"{}")
	except ValueError:
		return Response("bad request", status=400, mimetype="text/plain")

	for entry in payload.get("entry") or []:
		for change in entry.get("changes") or []:
			value = change.get("value") or {}
			for message in value.get("messages") or []:
				phone = normalize_phone(message.get("from"))
				if not phone:
					continue
				text = (message.get("text") or {}).get("body") or message.get("type") or ""
				_log("In", phone, "Received", text, message.get("id") or "")
				frappe.enqueue(
					"xpos.api.whatsapp.reply_to",
					phone=phone,
					text=text,
					enqueue_after_commit=True,
					queue="short",
				)
	return Response("ok", status=200, mimetype="text/plain")


def reply_to(phone: str, text: str = ""):
	"""A message on the official number: the same automatic answers as the numbers linked by QR
	(menu / 1 / 2 / closed), for the branch of the online till."""
	from xpos.api import wa_web
	from xpos.xpos_restaurant.branches import profile_branch

	branch = profile_branch(get_settings().pos_profile)
	reply = wa_web.answer(branch, phone, text, chat=phone)
	if reply:
		meta_send(phone, reply, reference="auto reply")


def reply_with_menu(phone: str):
	settings = get_settings()
	send_text(phone, _fill(settings.welcome_message, link=order_link(phone)), reference="menu")


# ------------------------------------------------------------------ menu & ordering (public page)


def _resolve_customer_phone(token: str | None, phone: str | None) -> str:
	settings = get_settings()
	if not settings.enabled:
		frappe.throw(_("Online ordering is not available right now"))
	from_token = read_order_token(token)
	if from_token:
		return from_token
	if settings.allow_web_orders and normalize_phone(phone) and len(normalize_phone(phone)) >= 10:
		return normalize_phone(phone)
	frappe.throw(_("This order link has expired. Send us a message on WhatsApp to get a new one."))


def _price_map(price_list: str) -> dict[str, float]:
	rows = frappe.get_all(
		"Item Price",
		filters={"price_list": price_list, "customer": ["in", ["", None]]},
		fields=["item_code", "price_list_rate"],
	)
	return {r.item_code: flt(r.price_list_rate) for r in rows}


def _menu_items(profile) -> list[dict]:
	from xpos.xpos_restaurant.doctype.item_modifier_group.item_modifier_group import MODIFIER_ITEM_GROUP

	prices = _price_map(profile.selling_price_list)
	filters = {
		"disabled": 0,
		"is_sales_item": 1,
		"has_variants": 0,
		"item_group": ["!=", MODIFIER_ITEM_GROUP],
	}
	if frappe.get_meta("Item").has_field("xpos_hide_in_pos"):
		filters["xpos_hide_in_pos"] = 0  # option items (e.g. 6/9 wings) are picked inside the dish
	groups = [row.item_group for row in (profile.get("item_groups") or [])]
	if groups:
		allowed = set()
		for group in groups:
			lft, rgt = frappe.db.get_value("Item Group", group, ["lft", "rgt"])
			allowed.update(
				frappe.get_all("Item Group", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name")
			)
		filters["item_group"] = ["in", list(allowed - {MODIFIER_ITEM_GROUP})]
	items = frappe.get_all(
		"Item",
		filters=filters,
		fields=["name", "item_name", "item_group", "image", "description"],
		order_by="item_group asc, item_name asc",
		limit=1000,
	)
	return [
		{
			"item_code": i.name,
			"item_name": i.item_name,
			"item_group": i.item_group,
			"image": i.image,
			"price": prices[i.name],
		}
		for i in items
		if i.name in prices
	]


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=60, seconds=60)
def get_menu(token: str | None = None) -> dict:
	settings = get_settings()
	from xpos.api import online_hours

	if not settings.enabled or not settings.pos_profile or online_hours.all_off():
		frappe.throw(_("Online ordering is not available right now"))
	phone = read_order_token(token)
	if not phone and not settings.allow_web_orders:
		frappe.throw(_("This order link has expired. Send us a message on WhatsApp to get a new one."))

	from xpos.api.restaurant import get_modifier_config

	profile = frappe.get_cached_doc("POS Profile", settings.pos_profile)
	company = frappe.get_cached_doc("Company", profile.company)
	return {
		"store": company.company_name,
		"currency": profile.currency or company.default_currency,
		"phone": phone,
		"store_phone": company.phone_no or "",
		"needs_phone": not phone,
		"order_type": settings.default_order_type or "Delivery",
		"items": _menu_items(profile),
		"modifiers": get_modifier_config(settings.pos_profile),
		"branches": _open_branches(),
	}


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=120, seconds=60)
def get_branch_status(branch: str | None = None) -> dict:
	"""For the order page: is this branch taking orders now, and its pickup times."""
	from xpos.api import online_hours

	if branch and not frappe.db.exists("Branch", branch):
		branch = None
	if not branch:
		from xpos.xpos_restaurant.branches import profile_branch

		branch = profile_branch(get_settings().pos_profile)
	state = online_hours.status(branch)
	return {"branch": branch, **state, "pickup_slots": online_hours.pickup_slots(branch) if state["open"] else []}


def _open_branches() -> list[dict]:
	"""Branches that take online orders (each has a till), for the customer to see or pick."""
	from xpos.api import online_hours

	out = []
	for b in frappe.get_all("Branch", pluck="name", order_by="name asc"):
		if not online_hours.branch_online(b):
			continue  # this branch doesn't work online
		if frappe.db.exists("POS Profile", {"xpos_branch": b, "disabled": 0}):
			state = online_hours.status(b)
			out.append({"name": b, "open": state["open"], "message": state["message"]})
	return out


def _build_lines(cart: list, profile) -> tuple[list[dict], list[dict]]:
	"""Invoice lines and kitchen lines from the customer's cart, priced on the server only."""
	from xpos.api.restaurant import get_modifier_config

	if not isinstance(cart, list) or not cart:
		frappe.throw(_("Your cart is empty"))
	if len(cart) > MAX_LINES:
		frappe.throw(_("Too many lines in one order"))

	menu = {i["item_code"]: i for i in _menu_items(profile)}
	config = get_modifier_config(profile.name)
	invoice_lines, kitchen_lines = [], []
	for index, line in enumerate(cart):
		item = menu.get((line or {}).get("item_code"))
		if not item:
			frappe.throw(_("An item in your cart is no longer available"))
		qty = cint(line.get("qty"))
		if qty < 1 or qty > MAX_QTY:
			frappe.throw(_("Invalid quantity"))

		group_names = (
			config["items"].get(item["item_code"]) or config["item_groups"].get(item["item_group"]) or []
		)
		chosen = set(line.get("options") or [])
		labels, priced = [], []
		for group_name in group_names:
			group = config["groups"].get(group_name)
			if not group:
				continue
			picked = [o for o in group["options"] if o["id"] in chosen]
			if group["min"] and len(picked) < group["min"]:
				frappe.throw(_("Please choose {0} for {1}").format(group["label"], item["item_name"]))
			if group["max"] and len(picked) > group["max"]:
				frappe.throw(_("Too many choices of {0} for {1}").format(group["label"], item["item_name"]))
			for option in picked:
				labels.append(option["label"])
				if option["item"]:
					priced.append(option)
		note = "، ".join(labels)
		extra_note = (line.get("note") or "").strip()[:140]
		if extra_note:
			note = f"{note} — {extra_note}" if note else extra_note

		uid = f"web-{index}-{frappe.generate_hash(length=6)}"
		invoice_lines.append(
			{
				"item_code": item["item_code"],
				"item_name": item["item_name"],
				"qty": qty,
				"rate": item["price"],
				"additional_notes": note,
				"xpos_line_uid": uid,
			}
		)
		for option in priced:
			invoice_lines.append(
				{
					"item_code": option["item"],
					"item_name": f"+ {option['label']}",
					"qty": qty,
					"rate": flt(option["price"]),
					"xpos_modifier_of": uid,
					"xpos_line_uid": f"{uid}-{option['id']}",
				}
			)
		kitchen_lines.append(
			{
				"item_code": item["item_code"],
				"item_name": item["item_name"],
				"item_group": item["item_group"],
				"qty": qty,
				"notes": note or None,
			}
		)
	return invoice_lines, kitchen_lines


def _get_or_create_customer(phone: str, name: str) -> str:
	mobile = "+" + phone
	existing = frappe.db.get_value("Customer", {"mobile_no": ["in", [mobile, phone]]}, "name")
	if existing:
		return existing
	customer = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": (name or mobile)[:140],
			"customer_type": "Individual",
			"customer_group": frappe.db.get_single_value("Selling Settings", "customer_group")
			or frappe.db.get_value("Customer Group", {"is_group": 0}),
			"territory": frappe.db.get_single_value("Selling Settings", "territory")
			or frappe.db.get_value("Territory", {"is_group": 0}),
			"mobile_no": mobile,
		}
	)
	customer.insert(ignore_permissions=True)
	return customer.name


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 10)
def place_order(
	cart: str | list,
	customer_name: str = "",
	address: str = "",
	notes: str = "",
	token: str | None = None,
	phone: str | None = None,
	order_type: str | None = None,
	lat=None,
	lng=None,
	branch: str | None = None,
	pickup_at: str | None = None,
) -> dict:
	settings = get_settings()
	customer_phone = _resolve_customer_phone(token, phone)
	if isinstance(cart, str):
		cart = json.loads(cart or "[]")
	order_type = (
		order_type if order_type in ("Delivery", "Takeaway") else (settings.default_order_type or "Delivery")
	)
	address = (address or "").strip()[:500]
	if branch and not frappe.db.exists("Branch", branch):
		branch = None
	if order_type == "Delivery" and not address:
		frappe.throw(_("Please enter the delivery address"))

	# Branch: a delivery goes to the branch of its zone; a takeaway to the branch the customer picked.
	from xpos.xpos_restaurant.branches import online_profile

	where_first = None
	if order_type == "Delivery" and lat not in (None, "") and lng not in (None, ""):
		from xpos.api.zones import locate as _locate

		where_first = _locate(lat, lng, branch or None)
		if where_first.get("other_branch"):
			frappe.throw(_("This address is delivered by the {0} branch. Choose it, or choose \"I don't know\".").format(where_first["other_branch"]))
	pick = ((where_first or {}).get("branch") or branch or None) if order_type == "Delivery" else (branch or None)
	if pick and not frappe.db.exists("Branch", pick):
		pick = None
	profile = frappe.get_cached_doc("POS Profile", online_profile(pick, settings.pos_profile))
	invoice_lines, kitchen_lines = _build_lines(cart, profile)

	# The branch's online hours: closed = no order (and none for later); a pickup at a time the
	# branch is open, after its preparation time.
	from xpos.api import online_hours
	from xpos.xpos_restaurant.branches import profile_branch

	order_branch = pick or profile_branch(profile.name)
	state = online_hours.status(order_branch)
	if not state["open"]:
		frappe.throw(state["message"])
	pickup_time = online_hours.check_pickup_time(order_branch, pickup_at) if order_type == "Takeaway" else None

	# Delivery zone: the pin must be inside a zone; the zone sets the fee and the minimum order.
	zone_fields = {}
	if order_type == "Delivery":
		from xpos.api.zones import locate

		where = where_first if lat not in (None, "") and lng not in (None, "") else None
		if where is None:
			from xpos.api.zones import _zones

			if any(len(z["polygon"]) >= 3 for z in _zones()):
				frappe.throw(_("Set your location on the map so we can check the delivery area."))
		elif not where.get("in_zone"):
			frappe.throw(_("Sorry, your address is outside our delivery area."))
		if where and where.get("zone"):
			subtotal = sum(flt(line.get("rate")) * flt(line.get("qty")) for line in invoice_lines)
			if flt(where.get("min_order")) and subtotal < flt(where["min_order"]):
				frappe.throw(
					_("The minimum order for delivery to {0} is {1}.").format(
						where["label"], fmt_money(where["min_order"], currency=profile.currency)
					)
				)
			zone_fields = {"pos_delivery_charges": where["zone"], "pos_delivery_charges_rate": flt(where["fee"])}
		if where is not None:
			zone_fields["xpos_delivery_location"] = f"{float(lat):.6f},{float(lng):.6f}"

	from xpos.api.invoices import save_draft_invoice

	previous_user = frappe.session.user
	frappe.set_user(settings.order_user or "Administrator")
	try:
		customer = _get_or_create_customer(customer_phone, (customer_name or "").strip())
		shift = frappe.db.get_value(
			"POS Opening Shift",
			{"pos_profile": profile.name, "status": "Open", "docstatus": 1},
			"name",
			order_by="creation desc",
		)
		order_notes = " / ".join(
			x
			for x in [(notes or "").strip()[:500], f"📞 +{customer_phone}", address and f"📍 {address}"]
			if x
		)
		draft = save_draft_invoice(
			{
				"pos_profile": profile.name,
				"customer": customer,
				"items": invoice_lines,
				"pos_opening_shift": shift,
				"pos_notes": order_notes,
				"xpos_order_type": order_type,
				"xpos_source": "WhatsApp",
				"xpos_contact_phone": "+" + customer_phone,
				"xpos_delivery_address": address,
				**({"xpos_pickup": 1, "xpos_pickup_at": str(pickup_time)} if pickup_time else {}),
				**zone_fields,
			}
		)
		if zone_fields.get("xpos_delivery_location"):
			frappe.db.set_value(
				"Sales Invoice", draft["name"], "xpos_delivery_location", zone_fields["xpos_delivery_location"]
			)
		# The kitchen gets it when a cashier presses "Send to kitchen" on the order (two cashiers
		# must not both start the same order), so nothing goes to the kitchen here.
		tickets = []
	finally:
		frappe.set_user(previous_user)

	ticket_no = tickets[0]["ticket_no"] if tickets else draft["name"].rsplit("-", 1)[-1].lstrip("0")
	total = fmt_money(draft.get("grand_total"), currency=profile.currency)
	# What they ordered, line by line (with the delivery fee), in the "order received" message.
	lines = []
	try:
		from xpos.api.utilities import get_invoice_type

		doc = frappe.get_doc(get_invoice_type(), draft["name"])
		for row in doc.items:
			lines.append(f"{flt(row.qty):g}× {row.item_name} — {fmt_money(row.amount, currency=profile.currency)}")
		for tax in doc.get("taxes") or []:
			if flt(tax.tax_amount):
				lines.append(f"{tax.description or tax.account_head}: {fmt_money(tax.tax_amount, currency=profile.currency)}")
		if pickup_time:
			lines.append(f"🕒 ميعاد الاستلام: {pickup_time.strftime('%I:%M').lstrip('0')} {'ص' if pickup_time.hour < 12 else 'م'}")
	except Exception:
		lines = []
	items_text = "\n".join(lines)
	body = _fill(settings.accepted_message, ticket=ticket_no, total=total, items=items_text)
	if items_text and "{items}" not in (settings.accepted_message or ""):
		head, _sep, rest = body.partition("\n")
		body = f"{head}\n\n{items_text}\n\n{rest}".rstrip()
	frappe.enqueue(
		"xpos.api.whatsapp.send_text",
		phone=customer_phone,
		body=body,
		reference=draft["name"],
		tpl=("accepted", [ticket_no, total]),
		enqueue_after_commit=True,
		queue="short",
	)
	frappe.publish_realtime("xpos_web_order", {"invoice": draft["name"], "pos_profile": profile.name})
	return {
		"order": draft["name"],
		"ticket_no": ticket_no,
		"total": draft.get("grand_total"),
		"total_text": total,
	}


def notify_ready(kitchen_order: str):
	"""Tell the customer the order is ready, once, when every station has finished it."""
	settings = get_settings()
	if not (settings.enabled and settings.notify_on_ready):
		return
	ticket = frappe.db.get_value(
		"Kitchen Order", kitchen_order, ["order_ref", "ticket_no", "contact_phone"], as_dict=True
	)
	if not ticket or not ticket.contact_phone:
		return
	pending = frappe.db.count(
		"Kitchen Order",
		{"order_ref": ticket.order_ref, "status": ["in", ["New", "Preparing"]], "is_cancellation": 0},
	)
	if pending:
		return
	reference = f"ready:{ticket.order_ref}"
	if frappe.db.exists("XPOS WhatsApp Log", {"reference": reference, "status": "Sent"}):
		return
	send_text(
		ticket.contact_phone,
		_fill(settings.ready_message, ticket=ticket.ticket_no),
		reference=reference,
		tpl=("ready", [ticket.ticket_no]),
	)


# ------------------------------------------------------------------ POS side


@frappe.whitelist()
def get_open_web_orders(pos_profile: str) -> list[dict]:
	"""WhatsApp orders still open as tabs, for the cashier's badge."""
	from xpos.api.profiles import user_may_use_profile
	from xpos.api.utilities import get_invoice_type

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	doctype = get_invoice_type()
	if not frappe.get_meta(doctype).has_field("xpos_source"):
		return []
	meta = frappe.get_meta(doctype)
	return frappe.get_all(
		doctype,
		filters={"docstatus": 0, "pos_profile": pos_profile, "xpos_source": "WhatsApp"},
		fields=[
			"name",
			"customer_name",
			"grand_total",
			"creation",
			"xpos_order_type",
			"xpos_contact_phone",
			"xpos_delivery_address",
			"pos_notes",
		]
		+ [f for f in ("xpos_pickup", "xpos_pickup_at", "xpos_placed") if meta.has_field(f)],
		order_by="creation desc",
		limit=50,
	)
