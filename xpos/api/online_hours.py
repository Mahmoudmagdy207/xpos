# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""When each branch takes online orders.

Kept on the branch as JSON (``xpos_online_hours``):

	{
		"week": {"0": [["12:00", "02:00"]], ...},   # Monday = 0; a period may run past midnight
		"special": [{"date": "2027-03-10", "closed": 1}, {"date": "2027-03-11", "periods": [["14:00", "03:00"]]}],
		"last_order": 30,      # online stops this many minutes before closing
		"paused": 0,           # "close online now"
		"closed_message": "",  # the owner's own words when closed
	}

No week set at all = always open (as before). The cashier is never limited by any of this.
"""

import json
from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, getdate, now_datetime

SLOT_MINUTES = 15
DAY_NAMES = ["الاتنين", "التلات", "الأربع", "الخميس", "الجمعة", "السبت", "الحد"]


def _hm(value: str) -> tuple[int, int] | None:
	try:
		h, m = str(value).strip().split(":")[:2]
		h, m = int(h), int(m)
		return (h, m) if 0 <= h < 24 and 0 <= m < 60 else None
	except Exception:
		return None


def clean(data) -> dict:
	"""The settings as the owner saved them, made safe."""
	if isinstance(data, str):
		try:
			data = json.loads(data or "{}")
		except Exception:
			data = {}
	data = data if isinstance(data, dict) else {}

	def periods(rows) -> list[list[str]]:
		out = []
		for row in rows or []:
			if isinstance(row, (list, tuple)) and len(row) == 2 and _hm(row[0]) and _hm(row[1]):
				a, b = _hm(row[0]), _hm(row[1])
				out.append([f"{a[0]:02d}:{a[1]:02d}", f"{b[0]:02d}:{b[1]:02d}"])
		return out[:4]

	week = {str(d): periods((data.get("week") or {}).get(str(d))) for d in range(7)}
	special = []
	for row in data.get("special") or []:
		try:
			day = str(getdate(row.get("date")))
		except Exception:
			continue
		special.append({"date": day, "closed": 1 if cint(row.get("closed")) else 0, "periods": periods(row.get("periods")), "note": str(row.get("note") or "")[:60]})
	special.sort(key=lambda r: r["date"])
	return {
		"week": week,
		"special": special[:100],
		"last_order": max(0, min(cint(data.get("last_order")), 240)),
		"paused": 1 if cint(data.get("paused")) else 0,
		"closed_message": str(data.get("closed_message") or "")[:500],
		# The branch doesn't work online at all (hidden from the order page).
		"disabled": 1 if cint(data.get("disabled")) else 0,
	}


def all_off() -> bool:
	"""The owner closed online ordering for every branch."""
	return bool(cint(frappe.db.get_default("xpos_online_off")))


def branch_online(branch: str | None) -> bool:
	return not all_off() and not get_hours(branch)["disabled"]


def get_hours(branch: str | None) -> dict:
	if not branch or not frappe.get_meta("Branch").has_field("xpos_online_hours"):
		return clean({})
	return clean(frappe.db.get_value("Branch", branch, "xpos_online_hours") or "{}")


def _has_week(h: dict) -> bool:
	return any(h["week"].values()) or any(s["periods"] or s["closed"] for s in h["special"])


def _periods_of(h: dict, day) -> list[tuple[datetime, datetime]]:
	"""The open periods that start on this date (a special date replaces the week)."""
	key = str(day)
	rows = None
	for s in h["special"]:
		if s["date"] == key:
			rows = [] if s["closed"] else s["periods"]
			break
	if rows is None:
		rows = h["week"].get(str(day.weekday())) or []
	out = []
	for a, b in rows:
		(ah, am), (bh, bm) = _hm(a), _hm(b)
		start = datetime(day.year, day.month, day.day, ah, am)
		end = datetime(day.year, day.month, day.day, bh, bm)
		if end <= start:
			end += timedelta(days=1)  # runs past midnight
		out.append((start, end))
	return out


def open_period(branch: str | None, at=None, h: dict | None = None) -> tuple[datetime, datetime] | None:
	"""The open period the moment falls in (None = closed). No week set = always open."""
	h = h or get_hours(branch)
	at = get_datetime(at) if at else now_datetime()
	if not _has_week(h):
		return (at - timedelta(days=1), at + timedelta(days=1))
	for day in (at.date() - timedelta(days=1), at.date()):
		for start, end in _periods_of(h, day):
			if start <= at < end:
				return (start, end)
	return None


def next_open(branch: str | None, at=None, h: dict | None = None) -> datetime | None:
	h = h or get_hours(branch)
	at = get_datetime(at) if at else now_datetime()
	starts = [s for i in range(0, 15) for s, _e in _periods_of(h, at.date() + timedelta(days=i)) if s > at]
	return min(starts) if starts else None


def status(branch: str | None, at=None) -> dict:
	"""Is the branch taking online orders now, and if not, what the customer is told."""
	h = get_hours(branch)
	at = get_datetime(at) if at else now_datetime()
	if all_off() or h["disabled"]:
		return {"open": False, "closes_at": "", "message": h["closed_message"] or _("Online ordering is not available right now"), "off": 1}
	period = open_period(branch, at, h)
	accepting = bool(period) and not h["paused"] and at < period[1] - timedelta(minutes=h["last_order"])
	out = {"open": accepting, "closes_at": str(period[1]) if period and _has_week(h) else "", "message": ""}
	if not accepting:
		nxt = next_open(branch, at, h) if not h["paused"] else None
		words = h["closed_message"] or _("We're closed now.")
		if nxt:
			when = nxt.strftime("%I:%M").lstrip("0") + (" ص" if nxt.hour < 12 else " م")
			day = "" if nxt.date() == at.date() else (" بكرة" if nxt.date() == at.date() + timedelta(days=1) else f" يوم {DAY_NAMES[nxt.weekday()]}")
			words += f"\nبنفتح{day} الساعة {when}"
			out["opens_at"] = str(nxt)
		out["message"] = words
	return out


def pickup_slots(branch: str | None, at=None) -> list[str]:
	"""Times the customer may pick up at: from the preparation time on, every 15 minutes, until
	the branch closes (no orders for later: closed now = none)."""
	h = get_hours(branch)
	at = get_datetime(at) if at else now_datetime()
	if not status(branch, at)["open"]:
		return []
	period = open_period(branch, at, h)
	prep = 20
	if branch and frappe.get_meta("Branch").has_field("xpos_pickup_prep"):
		prep = max(0, cint(frappe.db.get_value("Branch", branch, "xpos_pickup_prep") or 0)) or 0
	first = at + timedelta(minutes=prep)
	minute = (first.minute // SLOT_MINUTES + (1 if first.minute % SLOT_MINUTES or first.second else 0)) * SLOT_MINUTES
	first = first.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=minute)
	end = min(period[1], at + timedelta(hours=12))
	out = []
	t = first
	while t <= end and len(out) < 60:
		out.append(t.strftime("%Y-%m-%d %H:%M:00"))
		t += timedelta(minutes=SLOT_MINUTES)
	return out


def show_before(branch: str | None) -> int:
	"""Minutes before its time a pickup shows to the cashier (to send it to the kitchen)."""
	if branch and frappe.get_meta("Branch").has_field("xpos_pickup_show"):
		v = frappe.db.get_value("Branch", branch, "xpos_pickup_show")
		return 30 if v is None else max(0, cint(v))
	return 30


def due_at(branch: str | None, pickup_at) -> datetime | None:
	"""When a pickup shows to the cashier (its time minus the branch's minutes)."""
	if not pickup_at:
		return None
	return get_datetime(pickup_at) - timedelta(minutes=show_before(branch))


def cashier_slots(branch: str | None, at=None) -> list[str]:
	"""Pickup times the cashier may give (an order by phone): from now on, every 15 minutes, until
	the branch closes; the cashier is not limited by the online switches or the last order."""
	h = get_hours(branch)
	at = get_datetime(at) if at else now_datetime()
	period = open_period(branch, at, h) if _has_week(h) else (at, at + timedelta(hours=12))
	if not period:
		nxt = next_open(branch, at, h)
		period = None if not nxt else next(((s, e) for s, e in _periods_of(h, nxt.date()) if s == nxt), None)
		if not period:
			return []
	start = max(at, period[0])
	if start == period[0] and start > at:
		t = start  # closed now: from the opening time
	else:
		minute = (start.minute // SLOT_MINUTES + 1) * SLOT_MINUTES
		t = start.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=minute)
	end = min(period[1], at + timedelta(hours=14))
	out = []
	while t <= end and len(out) < 64:
		out.append(t.strftime("%Y-%m-%d %H:%M:00"))
		t += timedelta(minutes=SLOT_MINUTES)
	return out


@frappe.whitelist()
def get_cashier_pickup(pos_profile: str) -> dict:
	"""For the cashier's pickup picker (kept on the computer for offline)."""
	from xpos.api.profiles import user_may_use_profile
	from xpos.xpos_restaurant.branches import profile_branch

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	branch = profile_branch(pos_profile)
	return {"slots": cashier_slots(branch), "show_before": show_before(branch), "at": str(now_datetime())}


def check_pickup_time(branch: str | None, value) -> datetime:
	"""The pickup time the customer chose, refused when it is not one of the allowed times."""
	if not value:
		frappe.throw(_("Choose when you'll pick up the order."))
	try:
		chosen = get_datetime(value).replace(second=0, microsecond=0)
	except Exception:
		frappe.throw(_("Choose when you'll pick up the order."))
	slots = pickup_slots(branch)
	if not slots:
		frappe.throw(status(branch)["message"] or _("We're closed now."))
	if chosen.strftime("%Y-%m-%d %H:%M:00") not in slots:
		frappe.throw(_("This pickup time isn't available any more. Choose another one."))
	return chosen


# ------------------------------------------------------------------ settings page (owner)


@frappe.whitelist()
def get_online_hours(branch: str) -> dict:
	from xpos.api.kitchen_setup import _branch

	branch = _branch(branch)
	return {"branch": branch, "hours": get_hours(branch), "status": status(branch)}


@frappe.whitelist(methods=["POST"])
def save_online_hours(branch: str, hours) -> dict:
	"""Owner: the branch's online hours, special dates, last order, pause and closed message."""
	from xpos.api.kitchen_setup import _branch, _owner

	_owner()
	branch = _branch(branch)
	frappe.db.set_value("Branch", branch, "xpos_online_hours", json.dumps(clean(hours), ensure_ascii=False))
	return get_online_hours(branch)
