"""The simple staff set-up screen: shift times (each branch's or everyone's, and special days),
the staff meals of a day, and the staff settings - without ERPNext's forms."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from xpos.xpos_restaurant.branches import check_branch, user_branches, visible_branches
from xpos.xpos_restaurant.owner import is_owner

ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner", "HR Manager"}
SETTINGS_FIELDS = {
	"min_overtime_minutes": "int",
	"overtime_multiplier": "float",
	"shift_window_hours": "float",
	"meal_expiry_enabled": "int",
	"meal_expiry_time": "time",
	"meal_on_manual_punch": "int",
	"skip_phone_location": "int",
	"salary_cost_split": "select",
	"leave_days_per_year": "int",
	"leave_day_hours": "float",
}


def _guard(write: bool = False, part=None):
	from xpos.xpos_restaurant.access import require

	def legacy():
		if not ROLES & set(frappe.get_roles()):
			frappe.throw(_("Only a manager can open this screen."), frappe.PermissionError)
		return True

	require(part or 'staff', write, legacy)


def _t(v) -> str:
	parts = str(v or "00:00").split(":")
	return f"{int(parts[0]):02d}:{parts[1][:2]}" if len(parts) > 1 else "00:00"


# ------------------------------------------------------------------ shifts


@frappe.whitelist()
def get_shifts() -> dict:
	_guard(False, 'shifts')
	mine = user_branches()
	meta = frappe.get_meta("Shift Type")
	fields = ["name", "start_time", "end_time"] + [f for f in ("xpos_branch", "xpos_from_date", "xpos_to_date") if meta.has_field(f)]
	rows = []
	for s in frappe.get_all("Shift Type", fields=fields, order_by="start_time asc"):
		b = s.get("xpos_branch") or ""
		if mine is not None and b and b not in mine:
			continue
		rows.append(
			{
				"name": s.name,
				"start": _t(s.start_time),
				"end": _t(s.end_time),
				"branch": b,
				"from_date": str(s.get("xpos_from_date") or ""),
				"to_date": str(s.get("xpos_to_date") or ""),
				"used": frappe.db.count("Employee Checkin", {"shift": s.name}),
			}
		)
	return {"rows": rows, "branches": visible_branches(), "can_edit_all": is_owner()}


@frappe.whitelist(methods=["POST"])
def save_shift(data) -> dict:
	"""A shift: name, start and end time, branch (empty = every branch), special days (optional)."""
	_guard(True, 'shifts')
	data = frappe.parse_json(data) if isinstance(data, str) else frappe._dict(data or {})
	title = (data.get("name") or "").strip()
	if not title:
		frappe.throw(_("Write the shift's name."))
	branch = data.get("branch") or None
	if branch:
		check_branch(branch)
	elif not is_owner():
		frappe.throw(_("A shift for every branch is set by the owner."), frappe.PermissionError)
	if not data.get("start") or not data.get("end"):
		frappe.throw(_("Write the start and end time."))
	old = data.get("old_name")
	if old and frappe.db.exists("Shift Type", old):
		doc = frappe.get_doc("Shift Type", old)
		if doc.get("xpos_branch") and not is_owner():
			check_branch(doc.xpos_branch)
	else:
		if frappe.db.exists("Shift Type", title):
			frappe.throw(_("There is already a shift called {0}.").format(title))
		doc = frappe.new_doc("Shift Type")
		doc.__newname = title
	doc.start_time = f"{data.get('start')}:00" if len(str(data.get("start"))) == 5 else data.get("start")
	doc.end_time = f"{data.get('end')}:00" if len(str(data.get("end"))) == 5 else data.get("end")
	if doc.meta.has_field("xpos_branch"):
		doc.xpos_branch = branch
	if doc.meta.has_field("xpos_from_date"):
		doc.xpos_from_date = getdate(data.get("from_date")) if data.get("from_date") else None
		doc.xpos_to_date = getdate(data.get("to_date")) if data.get("to_date") else None
	doc.flags.ignore_permissions = True
	if doc.is_new():
		doc.insert(set_name=title)
	else:
		doc.save()
	if old and title and old != title:
		frappe.rename_doc("Shift Type", old, title, force=True)
	return {"name": title}


@frappe.whitelist(methods=["POST"])
def delete_shift(name: str) -> dict:
	"""Only the owner. The punches stay: each day is counted on the shift nearest to its time;
	months whose salaries are approved stay as approved (kept at approval)."""
	_guard(True, 'shifts')
	if not is_owner():
		frappe.throw(_("Only the owner deletes a shift."), frappe.PermissionError)
	if not frappe.db.exists("Shift Type", name):
		return {"ok": True}
	moved = frappe.db.count("Employee Checkin", {"shift": name})
	frappe.db.sql("UPDATE `tabEmployee Checkin` SET shift = NULL WHERE shift = %s", name)
	for sa in frappe.get_all("Shift Assignment", filters={"shift_type": name}, fields=["name", "docstatus"]):
		doc = frappe.get_doc("Shift Assignment", sa.name)
		if doc.docstatus == 1:
			doc.flags.ignore_permissions = True
			doc.cancel()
		frappe.delete_doc("Shift Assignment", sa.name, ignore_permissions=True, force=True)
	frappe.db.delete("Staff Overtime", {"shift_type": name, "status": "Pending"})
	for doctype, field in (("Staff Overtime", "shift_type"), ("Attendance", "shift"), ("Shift Request", "shift_type"), ("Employee", "default_shift")):
		if frappe.db.has_column(doctype, field):
			frappe.db.sql(f"UPDATE `tab{doctype}` SET `{field}` = NULL WHERE `{field}` = %s", name)
	frappe.delete_doc("Shift Type", name, ignore_permissions=True, force=True)
	return {"ok": True, "moved": moved}


# ------------------------------------------------------------------ staff meals


@frappe.whitelist()
def get_meals(date: str | None = None, branch: str | None = None) -> dict:
	_guard(False, 'shifts')
	day = getdate(date or nowdate())
	filters = {"meal_date": day}
	if branch:
		check_branch(branch)
		filters["branch"] = branch
	elif user_branches() is not None:
		filters["branch"] = ["in", user_branches() or [""]]
	rows = frappe.get_all(
		"Staff Meal",
		filters=filters,
		fields=["name", "employee_name", "branch", "item", "qty", "status", "given_by", "given_at", "expires_at"]
		+ (["stock_missing"] if frappe.get_meta("Staff Meal").has_field("stock_missing") else []),
		order_by="creation desc",
	)
	names = dict(frappe.get_all("Item", filters={"name": ["in", list({r.item for r in rows}) or [""]]}, fields=["name", "item_name"], as_list=True))
	counts = {}
	for r in rows:
		counts[r.status] = counts.get(r.status, 0) + 1
	return {
		"rows": [
			{
				"name": r.name,
				"employee": r.employee_name,
				"branch": r.branch or "",
				"item": names.get(r.item, r.item),
				"qty": flt(r.qty),
				"status": r.status,
				"given_by": frappe.utils.get_fullname(r.given_by) if r.given_by else "",
				"given_at": str(r.given_at or "")[11:16],
				"stock_missing": cint(r.get("stock_missing")),
			}
			for r in rows
		],
		"counts": counts,
		"branches": visible_branches(),
	}


# ------------------------------------------------------------------ staff settings


@frappe.whitelist()
def get_staff_settings() -> dict:
	_guard(False, ['staff'])
	s = frappe.get_single("Staff Settings")
	out = {}
	for f, kind in SETTINGS_FIELDS.items():
		if not s.meta.has_field(f):
			continue
		v = s.get(f)
		out[f] = _t(v) if kind == "time" else cint(v) if kind == "int" else flt(v) if kind == "float" else (v or "")
	out["can_edit"] = is_owner()
	return out


@frappe.whitelist(methods=["POST"])
def save_staff_settings(data) -> dict:
	"""The rules for every branch (overtime, clock-in window, meals, location, salaries, leave): owner."""
	_guard(True, 'staff_info')
	if not is_owner():
		frappe.throw(_("Only the owner changes the staff rules."), frappe.PermissionError)
	data = frappe.parse_json(data) if isinstance(data, str) else (data or {})
	s = frappe.get_single("Staff Settings")
	for f, kind in SETTINGS_FIELDS.items():
		if f not in data or not s.meta.has_field(f):
			continue
		v = data[f]
		if kind == "int":
			v = cint(v)
		elif kind == "float":
			v = flt(v)
		elif kind == "time":
			v = f"{v}:00" if v and len(str(v)) == 5 else v
		elif kind == "select" and v not in ("Home branch", "By hours"):
			continue
		s.set(f, v)
	s.flags.ignore_permissions = True
	s.save()
	return get_staff_settings()
