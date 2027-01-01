# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Clocking in and out.

* The attendance phone (a separate Android app, /xpos-attendance) is linked once to a branch by a
  manager; it gets its own key that can only clock people in that branch. An employee types their
  PIN, the phone takes a photo.
* Fingerprint punches exported from iVMS are uploaded by the desktop till (import_punches).
* On the first clock-in of a shift, the employee's daily meal waits for the cashier (Staff Meal).
"""

import base64
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime, nowdate

from xpos.xpos_restaurant import staff as S

ATT_ROLE = "XPOS Attendance"
MANAGER_ROLES = {"System Manager", "Restaurant Manager", "HR Manager"}
KIOSK_METHODS = {
	"xpos.api.attendance.kiosk_info",
	"xpos.api.attendance.clock",
	"xpos.api.attendance.clock_face",
	"xpos.api.attendance.kiosk_manager",
	"xpos.api.attendance.kiosk_save_face",
	"xpos.api.attendance.kiosk_action",
	"xpos.api.attendance.kiosk_upload",
}
FACE_MATCH = 0.55  # face-api.js descriptor distance: lower is closer
REPEAT_MINUTES = 3


# ------------------------------------------------------------------ the kiosk key


def _is_kiosk(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user in (None, "", "Guest", "Administrator"):
		return False
	roles = set(frappe.get_roles(user))
	return ATT_ROLE in roles and not (roles & MANAGER_ROLES)


def guard():
	"""auth hook: the attendance key can clock people in, nothing else."""
	if not _is_kiosk():
		return
	frappe.local.lang = "ar"  # the attendance phone speaks Arabic
	path = (getattr(frappe.request, "path", "") or "").rstrip("/")
	if path.startswith("/api/method/") and path[len("/api/method/") :] in KIOSK_METHODS:
		return
	raise frappe.PermissionError(_("This key only clocks staff in and out."))


def _setup_role():
	if not frappe.db.exists("Role", ATT_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": ATT_ROLE, "desk_access": 0}).insert(ignore_permissions=True)


@frappe.whitelist(methods=["GET"])
def get_branches() -> list[str]:
	if not set(frappe.get_roles()) & MANAGER_ROLES:
		frappe.throw(_("Sign in with a manager account."), frappe.PermissionError)
	return frappe.get_all("Branch", pluck="name", order_by="name asc")


@frappe.whitelist(methods=["GET"])
def link_kiosk(branch: str, lat=None, lng=None, device_id: str | None = None, device_name: str | None = None) -> dict:
	"""A manager signs in once on the attendance phone; the phone gets a key for its branch.
	GET on purpose: the page holds a fresh session but no CSRF token."""
	if not set(frappe.get_roles()) & MANAGER_ROLES:
		frappe.throw(_("Sign in with a manager account."), frappe.PermissionError)
	branch = (branch or "").strip()
	if not branch:
		frappe.throw(_("Choose the branch."))
	if not frappe.db.exists("Branch", branch):
		# Branches are made on the web (Branches screen); a typo on a phone made stray ones.
		frappe.throw(_("Choose one of the branches."))
	_setup_role()
	import hashlib

	# One key per phone (a stolen phone is stopped alone); older phones shared one per branch.
	dev = "".join(c for c in (device_id or "") if c.isalnum())[:24]
	tag = hashlib.sha1((branch + "|" + dev).encode()).hexdigest()[:10] if dev else hashlib.sha1(branch.encode()).hexdigest()[:10]
	email = f"attendance-{tag}@kak.local"
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
	else:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": f"Attendance {branch}",
				"user_type": "System User",
				"send_welcome_email": 0,
				"enabled": 1,
				"roles": [{"role": ATT_ROLE}],
			}
		)
		user.insert(ignore_permissions=True)
	secret = frappe.generate_hash(length=15)
	if not user.api_key:
		user.api_key = frappe.generate_hash(length=15)
	user.api_secret = secret
	user.location = branch
	user.enabled = 1
	user.save(ignore_permissions=True)
	if dev:
		_record_phone("att-" + dev, (device_name or "").strip()[:60] or _("Attendance phone"), branch, user.name)
	# The branch place is set only on the web map (Attendance place), never from the phone.
	frappe.db.commit()
	return {"api_key": user.api_key, "api_secret": secret, "branch": branch}


def _record_phone(device_id: str, name: str, branch: str, key_user: str) -> None:
	fields = {
		"device_name": f"{name} · {branch}",
		"status": "Approved",
		"xpos_branch": branch,
		"last_user": key_user,
		"approved_by": frappe.session.user,
		"approved_at": now_datetime(),
		"requested_at": now_datetime(),
	}
	if frappe.get_meta("POS Device").has_field("xpos_device_kind"):
		fields["xpos_device_kind"] = "Attendance"
	existing = frappe.db.get_value("POS Device", {"device_id": device_id}, "name")
	if existing:
		frappe.db.set_value("POS Device", existing, fields)
	else:
		frappe.get_doc({"doctype": "POS Device", "device_id": device_id, **fields}).insert(ignore_permissions=True)


def _seen() -> None:
	"""Last time this attendance phone was used (shown on the owner's Devices list)."""
	name = frappe.db.get_value("POS Device", {"last_user": frappe.session.user}, "name")
	if name:
		frappe.db.set_value("POS Device", name, "last_seen", now_datetime(), update_modified=False)


def _kiosk_branch() -> str:
	branch = frappe.db.get_value("User", frappe.session.user, "location")
	if not branch:
		frappe.throw(_("Link this phone to a branch again."))
	return branch


@frappe.whitelist()
def kiosk_info() -> dict:
	branch = _kiosk_branch()
	b = frappe.db.get_value("Branch", branch, ["xpos_lat", "xpos_lng", "xpos_radius", "xpos_area"], as_dict=True) or {}
	_seen()
	out = {
		"branch": branch,
		"now": str(now_datetime()),
		"has_location": bool(b.get("xpos_lat")) and _place_checked(),
		"radius": b.get("xpos_radius"),
	}
	# For clocking while the internet is down: where the branch is and who works here (their saved
	# faces), so the phone can recognise staff and keep the punches until it is back online.
	if out["has_location"]:
		out.update(lat=flt(b.xpos_lat), lng=flt(b.xpos_lng), area=_area(b.get("xpos_area")))
	out["staff"] = [
		{"e": r.name, "n": r.employee_name, "f": _faces(r.xpos_face)}
		for r in frappe.get_all("Employee", filters={"status": "Active", "xpos_face": ["is", "set"]}, fields=["name", "employee_name", "branch", "xpos_face"])
		if r.branch == branch or S.works_at(r.name, branch)
	]
	return out


def _distance_m(lat1, lng1, lat2, lng2) -> float:
	from math import asin, cos, radians, sin, sqrt

	dlat, dlng = radians(lat2 - lat1), radians(lng2 - lng1)
	a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlng / 2) ** 2
	return 2 * 6371000 * asin(sqrt(a))


def _area(raw) -> list[list[float]]:
	"""The attendance area drawn on the map (corners), or [] for the circle."""
	try:
		pts = frappe.parse_json(raw) if raw else []
		pts = [[flt(p[0]), flt(p[1])] for p in pts if isinstance(p, list) and len(p) >= 2]
		return pts if len(pts) >= 3 else []
	except Exception:
		return []


def _area_gap(lat: float, lng: float, area: list[list[float]]) -> float:
	"""0 inside the drawn area, else the metres to its nearest edge."""
	from math import cos, radians

	inside = False
	j = len(area) - 1
	for i in range(len(area)):
		yi, xi = area[i]
		yj, xj = area[j]
		if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
			inside = not inside
		j = i
	if inside:
		return 0.0
	# Flat metres around the point (fine for a few hundred metres).
	kx = 111320 * cos(radians(lat))
	ky = 110540
	best = float("inf")
	for i in range(len(area)):
		ax, ay = (area[i][1] - lng) * kx, (area[i][0] - lat) * ky
		bx, by = (area[i - 1][1] - lng) * kx, (area[i - 1][0] - lat) * ky
		dx, dy = bx - ax, by - ay
		t = max(0.0, min(1.0, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1e-12)))
		px, py = ax + t * dx, ay + t * dy
		best = min(best, (px * px + py * py) ** 0.5)
	return best


def _place_checked() -> bool:
	return not cint(frappe.db.get_single_value("Staff Settings", "skip_phone_location") or 0)


def _check_place(branch: str, lat, lng, accuracy=None) -> None:
	if not _place_checked():
		return  # the phone stays in the branch (Staff Settings)
	b = frappe.db.get_value("Branch", branch, ["xpos_lat", "xpos_lng", "xpos_radius", "xpos_area"], as_dict=True) or {}
	if not b.get("xpos_lat"):
		return  # no location saved for the branch yet
	if lat in (None, "") or lng in (None, ""):
		frappe.throw(_("Turn on the location on this phone."))
	area = _area(b.get("xpos_area"))
	if area:
		# Drawn by hand: inside it, or out by no more than the phone's own accuracy (max 100 m).
		gap = _area_gap(flt(lat), flt(lng), area)
		if gap > min(flt(accuracy or 0), 100):
			frappe.throw(_("You are {0} m away from the branch. Clock in at the branch.").format(int(gap)))
		return
	gap = _distance_m(flt(b.xpos_lat), flt(b.xpos_lng), flt(lat), flt(lng))
	allowed = cint(b.xpos_radius or 200) + min(flt(accuracy or 0), 100)
	if gap > allowed:
		frappe.throw(_("You are {0} m away from the branch. Clock in at the branch.").format(int(gap)))


def _descriptor(value) -> list[float]:
	d = frappe.parse_json(value) if isinstance(value, str) else value
	if not isinstance(d, list) or len(d) != 128:
		frappe.throw(_("No face found. Look at the camera."))
	return [flt(x) for x in d]


def _faces(employee_faces: str | None) -> list[list[float]]:
	try:
		data = frappe.parse_json(employee_faces) if employee_faces else []
		return [d for d in data if isinstance(d, list) and len(d) == 128]
	except Exception:
		return []


def _match(desc: list[float], branch: str | None) -> tuple[str | None, float]:
	from math import sqrt

	best, best_gap = None, 9.0
	filters = {"status": "Active", "xpos_face": ["is", "set"]}
	for emp in frappe.get_all("Employee", filters=filters, fields=["name", "branch", "xpos_face"]):
		if branch and emp.branch != branch and not S.works_at(emp.name, branch):
			continue
		for f in _faces(emp.xpos_face):
			gap = sqrt(sum((a - b) ** 2 for a, b in zip(desc, f)))
			if gap < best_gap:
				best, best_gap = emp.name, gap
	return (best if best_gap <= FACE_MATCH else None), best_gap


# ------------------------------------------------------------------ clocking


def _find_by_pin(pin: str, branch: str) -> str | None:
	from frappe.utils.password import get_decrypted_password

	for emp in frappe.get_all("Employee", filters={"status": "Active"}, fields=["name", "branch"]):
		if branch and emp.branch != branch and not S.works_at(emp.name, branch):
			continue
		if get_decrypted_password("Employee", emp.name, "xpos_pin", raise_exception=False) == pin:
			return emp.name
	return None


def _recent(employee: str, ts) -> bool:
	return bool(
		frappe.db.exists(
			"Employee Checkin",
			{"employee": employee, "time": ["between", [ts - timedelta(minutes=REPEAT_MINUTES), ts + timedelta(minutes=REPEAT_MINUTES)]]},
		)
	)


def _save_photo(photo: str | None, employee: str) -> str | None:
	if not photo or "," not in photo:
		return None
	try:
		content = base64.b64decode(photo.split(",", 1)[1])
	except Exception:
		return None
	if len(content) > 2_000_000:
		return None
	f = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"clock-{frappe.scrub(employee)}-{now_datetime():%Y%m%d%H%M%S}.jpg",
			"content": content,
			"is_private": 1,
		}
	)
	f.flags.ignore_permissions = True
	f.insert()
	return f.file_url


def _meal_expiry(ts):
	"""When a meal not handed over is removed: the next time set by the manager (Staff Settings),
	or never when that option is off."""
	settings = frappe.get_cached_doc("Staff Settings")
	if not cint(settings.get("meal_expiry_enabled")):
		return None
	at = get_datetime(f"{ts.date()} {settings.get('meal_expiry_time') or '07:00:00'}")
	return at if at > ts else at + timedelta(days=1)


def meal_day(ts):
	"""The work day a clock-in belongs to: it starts at the meal time of Staff Settings (07:00).
	Leaving a night shift at 05:30 belongs to the day before; coming in at 17:00 is today's meal
	(the 05:30 punch was taking today's meal and it was gone by 07:00)."""
	ts = get_datetime(ts)
	settings = frappe.get_cached_doc("Staff Settings")
	start = get_datetime(f"{ts.date()} {settings.get('meal_expiry_time') or '07:00:00'}")
	return getdate(ts) if ts >= start else getdate(ts) - timedelta(days=1)


def queue_meal(employee: str, ts, branch: str | None = None, shift: str | None = None) -> str | None:
	"""The employee's daily meal waits for the cashier (once per day): the branch's meal of the day,
	or the employee's own fixed meal, or (no meal planned that day) the employee's own meal."""
	from xpos.api.meal_plan import meal_for

	emp_branch = frappe.db.get_value("Employee", employee, "branch")
	day = meal_day(ts)
	item, qty = meal_for(employee, day, branch or emp_branch)
	if not item:
		return None
	if frappe.db.exists("Staff Meal", {"employee": employee, "meal_date": day}):
		return None
	frappe.get_doc(
		{
			"doctype": "Staff Meal",
			"employee": employee,
			"branch": branch or emp_branch,
			"meal_date": day,
			"item": item,
			"qty": flt(qty) or 1,
			"status": "Waiting",
			"expires_at": _meal_expiry(ts),
			"source": frappe.db.get_value("Item", item, "xpos_staff_meal") or "Menu",
		}
	).insert(ignore_permissions=True)
	return frappe.db.get_value("Item", item, "item_name") or item


def catch_up_meal(doc, method=None) -> None:
	"""Employee saved with a meal (new or changed): if they already clocked in for today's shift
	and got no meal for it, the meal waits for the cashier now instead of from their next clock-in."""
	if not doc.is_new() and not (doc.has_value_changed("xpos_meal_item") or doc.has_value_changed("xpos_meal_qty") or doc.has_value_changed("xpos_meal_fixed")):
		return
	from xpos.api.meal_plan import meal_for
	if not meal_for(doc.name, getdate(now_datetime()), doc.get("branch"))[0]:
		# The meal was taken off the employee: one still waiting at the till goes (one already sent
		# to the kitchen stays an active order: the cashier hands it over or deletes it).
		for name in frappe.get_all("Staff Meal", filters={"employee": doc.name, "status": "Waiting"}, pluck="name"):
			frappe.db.set_value("Staff Meal", name, "status", "Skipped")
		return
	now = now_datetime()
	# A meal still waiting at the till (not sent to the kitchen yet) takes the new item / qty.
	for m in frappe.get_all("Staff Meal", filters={"employee": doc.name, "status": "Waiting"}, fields=["name", "meal_date", "branch"]):
		item, qty = meal_for(doc.name, m.meal_date, m.branch)
		if item:
			frappe.db.set_value("Staff Meal", m.name, {"item": item, "qty": qty, "source": frappe.db.get_value("Item", item, "xpos_staff_meal") or "Menu"})
	first_in = frappe.get_all(
		"Employee Checkin",
		filters={"employee": doc.name, "log_type": "IN", "time": [">=", now - timedelta(hours=16)]},
		fields=["time"],
		order_by="time asc",
		limit=1,
	)
	if not first_in:
		return
	ts = get_datetime(first_in[0].time)
	expiry = _meal_expiry(ts)
	if expiry and expiry <= now:
		return
	# Taken off the employee earlier today and given back: that same meal waits again.
	removed = frappe.db.get_value(
		"Staff Meal", {"employee": doc.name, "meal_date": meal_day(ts), "status": "Skipped", "given_by": ["is", "not set"]}, "name"
	)
	if removed:
		frappe.db.set_value(
			"Staff Meal", removed, dict(zip(("item", "qty"), meal_for(doc.name, meal_day(ts), doc.get("branch")))) | {"status": "Waiting", "expires_at": expiry}
		)
		return
	try:
		queue_meal(doc.name, ts, doc.get("branch"))
	except Exception:
		frappe.log_error(title="Staff meal after the employee was saved")


@frappe.whitelist(methods=["POST"])
def clock(pin: str, photo: str | None = None) -> dict:
	"""The employee types their PIN on the attendance phone."""
	if not _is_kiosk() and not set(frappe.get_roles()) & MANAGER_ROLES:
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	branch = _kiosk_branch() if _is_kiosk() else None
	tries_key = f"xpos_att_tries:{frappe.session.user}"
	tries = cint(frappe.cache.get_value(tries_key))
	if tries >= 5:
		frappe.throw(_("Too many wrong PINs. Wait 5 minutes."))
	pin = "".join(c for c in str(pin or "") if c.isdigit())
	employee = _find_by_pin(pin, branch) if pin else None
	if not employee:
		frappe.cache.set_value(tries_key, tries + 1, expires_in_sec=300)
		frappe.throw(_("Wrong PIN."))
	frappe.cache.delete_value(tries_key)
	return _clock_employee(employee, branch, photo)


def _clock_employee(employee: str, branch: str | None, photo: str | None, action: str | None = None) -> dict:
	_seen()
	ts = now_datetime()
	name = frappe.db.get_value("Employee", employee, "employee_name")
	if _recent(employee, ts):
		return {"employee": name, "repeat": True}
	result = S.record(employee, ts, branch, "Attendance phone", _save_photo(photo, employee), action)
	if result["log_type"] == "IN":
		result["meal"] = queue_meal(employee, ts, branch, result.get("shift"))
	return result


@frappe.whitelist(methods=["POST"])
def clock_face(
	descriptor, descriptor2=None, photo: str | None = None, lat=None, lng=None, accuracy=None, action: str | None = None
) -> dict:
	"""The attendance phone saw a face before and after a head turn (a photo can't turn): both
	must be the same employee of this branch."""
	if not _is_kiosk():
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	branch = _kiosk_branch()
	_check_place(branch, lat, lng, accuracy)
	if not descriptor2:
		frappe.throw(_("Update the attendance app."))
	employee, gap = _match(_descriptor(descriptor), branch)
	if not employee:
		return {"unknown": True, "distance": round(gap, 3)}
	second, _gap2 = _match(_descriptor(descriptor2), branch)
	if second and second != employee:
		frappe.throw(_("Look at the camera yourself and turn your head."))
	# The employee picked what to record before looking at the camera.
	if action in S.ACTIONS:
		return _clock_employee(employee, branch, photo, action)
	# Older phones: choose after the face.
	if _recent(employee, now_datetime()):
		return {"employee": frappe.db.get_value("Employee", employee, "employee_name"), "repeat": True}
	state, _last, _first = S.state_of(employee, now_datetime())
	return {
		"choose": True,
		"employee": frappe.db.get_value("Employee", employee, "employee_name"),
		"ticket": _ticket(employee),
		"state": state,
		"suggest": {"off": "in", "in": "out", "leave": "back", "out": "in"}[state],
	}
	return _clock_employee(employee, branch, photo)


@frappe.whitelist(methods=["POST"])
def kiosk_upload(punches) -> dict:
	"""Punches the phone kept while offline: [{id, employee, action, time, photo}]. Each is recorded
	at the time it happened; one already recorded (same person within a few minutes) is skipped."""
	if not _is_kiosk():
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	branch = _kiosk_branch()
	rows = frappe.parse_json(punches) if isinstance(punches, str) else (punches or [])
	done, skipped = [], []
	now = now_datetime()
	for p in rows[:200]:
		pid = str(p.get("id") or "")
		try:
			employee = p.get("employee")
			ts = get_datetime(p.get("time"))
			if not employee or not frappe.db.exists("Employee", employee) or not S.works_at(employee, branch):
				skipped.append(pid)
				continue
			if ts > now + timedelta(minutes=5) or ts < now - timedelta(days=3):
				skipped.append(pid)
				continue
			if not _recent(employee, ts):
				action = p.get("action") if p.get("action") in S.ACTIONS else None
				result = S.record(employee, ts, branch, "Attendance phone (offline)", _save_photo(p.get("photo"), employee), action)
				if result["log_type"] == "IN":
					queue_meal(employee, ts, branch, result.get("shift"))
			done.append(pid)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "Attendance offline punch")
			skipped.append(pid)
	_seen()
	return {"done": done, "skipped": skipped}


def _ticket(employee: str) -> str:
	"""The face was just matched: good for 60 seconds on this phone to pick out / permission."""
	import time

	body = f"{frappe.session.user}|{employee}|{int(time.time()) + 60}"
	return base64.urlsafe_b64encode(body.encode()).decode() + "." + _sign(body)


@frappe.whitelist(methods=["POST"])
def kiosk_action(ticket: str, action: str, photo: str | None = None) -> dict:
	"""After clock_face asked: "out" (end of shift) or "leave" (step out with permission)."""
	import hmac
	import time

	if not _is_kiosk():
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	if action not in S.ACTIONS:
		frappe.throw(_("Choose clock in, clock out or permission."))
	try:
		raw, sig = (ticket or "").rsplit(".", 1)
		body = base64.urlsafe_b64decode(raw.encode()).decode()
		kiosk, employee, expires = body.split("|")
		valid = hmac.compare_digest(sig, _sign(body)) and kiosk == frappe.session.user and int(expires) > time.time()
	except Exception:
		valid = False
	if not valid:
		frappe.throw(_("Took too long. Look at the camera again."))
	return _clock_employee(employee, _kiosk_branch(), photo, action)


# ------------------------------------------------------------------ adding staff from the phone


def _sign(text: str) -> str:
	import hashlib
	import hmac

	from frappe.utils.password import get_encryption_key

	return hmac.new(get_encryption_key().encode(), text.encode(), hashlib.sha256).hexdigest()


def _manager_token(manager: str) -> str:
	"""Signed, good for 10 minutes on this phone only (no server state to lose)."""
	import time

	body = f"{frappe.session.user}|{manager}|{int(time.time()) + 600}"
	return base64.urlsafe_b64encode(body.encode()).decode() + "." + _sign(body)


@frappe.whitelist(methods=["POST"])
def kiosk_manager(usr: str, pwd: str) -> dict:
	"""The ⋮ menu on the attendance phone: a manager signs in to add staff faces. Returns a token
	good for 10 minutes on this phone, and the branch staff."""
	if not _is_kiosk():
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	tries_key = f"xpos_att_mgr_tries:{frappe.session.user}"
	if cint(frappe.cache.get_value(tries_key)) >= 5:
		frappe.throw(_("Too many tries. Wait 10 minutes."))
	from frappe.utils.password import check_password

	user = frappe.db.get_value("User", {"name": (usr or "").strip()}, "name") or frappe.db.get_value(
		"User", {"username": (usr or "").strip()}, "name"
	)
	ok = False
	if user and frappe.db.get_value("User", user, "enabled"):
		try:
			check_password(user, pwd)
			ok = bool(set(frappe.get_roles(user)) & MANAGER_ROLES)
		except Exception:
			ok = False
	if not ok:
		frappe.cache.set_value(tries_key, cint(frappe.cache.get_value(tries_key)) + 1, expires_in_sec=600)
		frappe.clear_messages()
		frappe.throw(_("Wrong manager email or password."))
	frappe.cache.delete_value(tries_key)
	return {"token": _manager_token(user), "staff": _branch_staff(_kiosk_branch())}


def _branch_staff(branch: str) -> list[dict]:
	rows = frappe.get_all(
		"Employee",
		filters={"status": "Active"},
		fields=["name", "employee_name", "branch", "xpos_face"],
		order_by="employee_name asc",
	)
	return [
		{"name": r.name, "employee_name": r.employee_name, "faces": len(_faces(r.xpos_face))}
		for r in rows
		if not r.branch or r.branch == branch or S.works_at(r.name, branch)
	]


def _manager_from(token: str) -> str:
	import hmac
	import time

	try:
		raw, sig = (token or "").rsplit(".", 1)
		body = base64.urlsafe_b64decode(raw.encode()).decode()
		kiosk, manager, expires = body.split("|")
		valid = hmac.compare_digest(sig, _sign(body)) and kiosk == frappe.session.user and int(expires) > time.time()
	except Exception:
		valid = False
	if not valid:
		frappe.throw(_("Sign in as the manager again."))
	return manager


@frappe.whitelist(methods=["POST"])
def kiosk_save_face(token: str, descriptors, employee: str | None = None, name: str | None = None, photo: str | None = None) -> dict:
	"""Save the face of a new or existing employee (manager token from kiosk_manager)."""
	if not _is_kiosk():
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	manager = _manager_from(token)
	branch = _kiosk_branch()
	faces = [_descriptor(d) for d in (frappe.parse_json(descriptors) if isinstance(descriptors, str) else descriptors or [])][:8]
	if len(faces) < 2:
		frappe.throw(_("No face found. Look at the camera."))
	if employee:
		doc = frappe.get_doc("Employee", employee)
		if doc.branch and not S.works_at(doc.name, branch):
			frappe.throw(_("{0} works at {1}, not here.").format(doc.employee_name, doc.branch))
		doc.branch = doc.branch or branch  # no branch yet: this phone's branch
	else:
		name = (name or "").strip()
		if not name:
			frappe.throw(_("Write the employee's name."))
		from xpos.api.staff import _company

		doc = frappe.new_doc("Employee")
		doc.update(
			{
				"first_name": name,
				"company": _company(),
				"gender": frappe.db.get_value("Gender", {}, "name") or "Male",
				"date_of_birth": "2000-01-01",
				"date_of_joining": nowdate(),
				"status": "Active",
				"branch": branch,
			}
		)
	# Someone else with this face already?
	other, gap = _match(faces[0], branch)
	if other and other != doc.name:
		frappe.throw(_("This face is already saved for {0}.").format(frappe.db.get_value("Employee", other, "employee_name")))
	doc.xpos_face = frappe.as_json(faces)
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save()
	url = _save_photo(photo, doc.name)
	if url:
		frappe.db.set_value("Employee", doc.name, "xpos_face_photo", url)
	frappe.logger("xpos").info(f"Face saved for {doc.name} by {manager}")
	return {"employee": doc.name, "employee_name": doc.employee_name, "staff": _branch_staff(branch)}


# ------------------------------------------------------------------ fingerprint punches (iVMS)


@frappe.whitelist(methods=["POST"])
def import_punches(rows) -> dict:
	"""Punches read from the iVMS export folder by the desktop till: [{id, time}], id = the
	employee's fingerprint ID (Employee "Attendance Device ID")."""
	from xpos.xpos_restaurant.device_key import is_device_key_user

	if not (is_device_key_user() or set(frappe.get_roles()) & MANAGER_ROLES):
		frappe.throw(_("Not allowed."), frappe.PermissionError)
	rows = frappe.parse_json(rows) if isinstance(rows, str) else (rows or [])
	ids = {
		str(e.attendance_device_id).strip(): e.name
		for e in frappe.get_all("Employee", filters={"status": "Active", "attendance_device_id": ["is", "set"]}, fields=["name", "attendance_device_id"])
	}
	punches = []
	for r in rows[:5000]:
		emp = ids.get(str(r.get("id") or "").strip())
		try:
			ts = get_datetime(r.get("time"))
		except Exception:
			ts = None
		if emp and ts:
			punches.append((ts, emp))
	punches.sort()
	unknown = len(rows) - len(punches)
	# The fingerprint keeps every touch: a shift is its first punch (in) and its last (out).
	# Punches less than 16 hours after a shift's first punch belong to that shift.
	groups: dict = {}
	open_first: dict = {}
	for ts, emp in punches:
		start = open_first.get(emp)
		if start is None or ts - start > timedelta(hours=16):
			open_first[emp] = start = ts
		groups.setdefault((emp, start), []).append(ts)
	added = skipped = 0
	errors = []
	today = getdate(nowdate())
	for (emp, _start), times in sorted(groups.items(), key=lambda g: g[1][0]):
		first, last = times[0], times[-1]
		try:
			if _recent(emp, first):
				skipped += 1
			else:
				result = S.record(emp, first, None, "Fingerprint", None, "in")
				if getdate(first) >= today:
					queue_meal(emp, first, None, result.get("shift"))
				added += 1
			if len(times) > 1 and (last - first).total_seconds() > REPEAT_MINUTES * 60:
				out = frappe.get_all(
					"Employee Checkin",
					filters={"employee": emp, "log_type": "OUT", "xpos_kind": ["!=", "Leave"], "time": ["between", [first, first + timedelta(hours=20)]]},
					fields=["name", "time"],
					order_by="time asc",
					limit=1,
				)
				if out and get_datetime(out[0].time) >= last:
					skipped += 1
				elif out:  # a later punch in a newer export: the shift ended later
					frappe.db.set_value("Employee Checkin", out[0].name, "time", last)
					added += 1
				else:
					S.record(emp, last, None, "Fingerprint", None, "out")
					added += 1
		except Exception as e:
			errors.append(f"{emp} {first}: {frappe.utils.strip_html(str(e))[:120]}")
			frappe.clear_last_message()
	return {"added": added, "skipped": skipped, "unknown": unknown, "errors": errors[:20]}
