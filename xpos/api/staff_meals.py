# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Staff meals at the till: who clocked in and what the manager set as their meal. The cashier
hands it over and the meal (or its recipe) leaves stock as a Material Issue."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_datetime, now_datetime, nowdate

MEAL_ACCOUNT = "وجبات الموظفين"


def _require_pos_user():
	if frappe.session.user in (None, "Guest"):
		frappe.throw(_("Not allowed."), frappe.PermissionError)


@frappe.whitelist()
def get_waiting(pos_profile: str | None = None) -> list[dict]:
	"""Meals waiting at this till's branch (all branches when no till is given)."""
	_require_pos_user()
	# Meals not handed over by the time the manager set are removed (Staff Settings).
	frappe.db.sql(
		"""update `tabStaff Meal` set status='Expired'
		where status='Waiting' and expires_at < %(now)s""",
		{"now": now_datetime()},
	)
	# Waiting at the till, and sent to the kitchen (an active order until it is handed over).
	rows = frappe.get_all(
		"Staff Meal",
		filters={"status": ["in", ["Waiting", "Sent"]]},
		fields=["name", "employee", "employee_name", "item", "qty", "meal_date", "creation", "branch", "status", "sent_by", "sent_at", "pos_profile", "pos_opening_shift"],
		order_by="creation asc",
		ignore_permissions=True,
	)
	from xpos.xpos_restaurant.branches import profile_branch

	from xpos.xpos_restaurant.devices import desktop_branch

	branch = profile_branch(pos_profile) or desktop_branch()
	rows = [r for r in rows if not branch or not r.branch or r.branch == branch]
	for r in rows:
		r.item_name, r.item_group, r.uom = frappe.db.get_value("Item", r.item, ["item_name", "item_group", "stock_uom"]) or (r.item, "", "")
		r.item_name = r.item_name or r.item
		# Bought from outside: handed over as it is (nothing for the kitchen to make).
		r.source = frappe.db.get_value("Item", r.item, "xpos_staff_meal") or "Menu"
	return rows


def _when(at):
	try:
		return get_datetime(at) if at else now_datetime()
	except Exception:
		return now_datetime()


def _lock_meal(name: str):
	"""Two tills pressing at the same second: the second waits here and then sees the first's work."""
	from xpos.utils import read_latest_on_lock

	read_latest_on_lock()
	frappe.db.get_value("Staff Meal", name, "name", for_update=True)
	return frappe.get_doc("Staff Meal", name)


def _who(user: str | None) -> str:
	return (frappe.db.get_value("User", user, "full_name") if user else "") or user or ""


@frappe.whitelist(methods=["POST"])
def send(name: str, pos_profile: str, pos_opening_shift: str = "", at: str = "") -> dict:
	"""The cashier sent the meal to the kitchen: it is an active order of this cashier until it is
	handed over (the shift does not close before). Safe to send twice."""
	from xpos.xpos_restaurant.cashier_rules import actor

	_require_pos_user()
	meal = _lock_meal(name)
	if meal.status != "Waiting":
		mine = meal.status == "Sent" and meal.get("sent_by") == actor()
		return {"status": meal.status, "mine": 1 if mine else 0, "by": _who(meal.get("sent_by") or meal.get("given_by"))}
	meal.db_set(
		{"status": "Sent", "sent_by": actor(), "sent_at": _when(at), "pos_profile": pos_profile, "pos_opening_shift": pos_opening_shift or ""}
	)
	return {"status": "Sent", "mine": 1}


@frappe.whitelist(methods=["POST"])
def return_meal(name: str, pos_profile: str, token: str = "", approver: str = "", reason: str = "", at: str = "") -> dict:
	"""A meal sent to the kitchen by mistake, taken off the active orders with an approval (like
	deleting an active order): it waits at the till again. The kitchen cancellation is sent by the
	cashier (printed / on the screens). Safe to send twice."""
	from xpos.api.active_orders import _log, _take_token, may_approve

	_require_pos_user()
	offline = 0
	if token:
		data = _take_token(token, "delete")
		approver, reason = data["user"], data.get("reason") or reason
	else:
		offline = 1
		if not may_approve(approver):
			frappe.throw(_("Not permitted"), frappe.PermissionError)
	meal = frappe.get_doc("Staff Meal", name)
	if meal.status != "Sent":
		return {"status": meal.status, "duplicate": True}
	meal.db_set({"status": "Waiting", "sent_by": None, "sent_at": None, "pos_opening_shift": None})
	item_name = frappe.db.get_value("Item", meal.item, "item_name") or meal.item
	_log(
		"Active order delete",
		pos_profile,
		name,
		approver,
		f"{_('Staff meal: {0}').format(meal.employee_name)} — {item_name} × {flt(meal.qty):g} — {reason or ''}",
		offline=offline,
		at=_when(at),
	)
	return {"status": "Waiting"}


def assert_no_sent_meals(user: str | None, pos_profile: str | None = None) -> None:
	"""Before a shift closes: the staff meals this cashier sent to the kitchen are handed over (or
	taken off) first, like the active orders."""
	if not user:
		return
	rows = frappe.get_all("Staff Meal", filters={"status": "Sent", "sent_by": user}, fields=["employee_name"])
	if rows:
		frappe.throw(
			_("{0} staff meal(s) sent to the kitchen are still open: hand them over (Active orders) before closing the shift.").format(len(rows))
			+ "<br>"
			+ "، ".join(r.employee_name for r in rows[:20]),
			title=_("Finish the active orders first"),
		)


def shift_meals(opening_shift: str) -> list[dict]:
	"""The staff meals handed over in a shift (the closing report lists them; no money)."""
	rows = frappe.get_all(
		"Staff Meal",
		filters={"status": "Given", "pos_opening_shift": opening_shift},
		fields=["employee_name", "item", "qty"],
		order_by="given_at asc",
	)
	return [
		{"employee": r.employee_name, "item": frappe.db.get_value("Item", r.item, "item_name") or r.item, "qty": flt(r.qty) or 1}
		for r in rows
	]


def _meal_account(company: str) -> str:
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{MEAL_ACCOUNT} - {abbr}"
	if frappe.db.exists("Account", name):
		return name
	parent = frappe.db.get_value(
		"Account", {"company": company, "root_type": "Expense", "is_group": 1, "account_name": ["like", "%Indirect%"]}, "name"
	) or frappe.db.get_value("Account", {"company": company, "root_type": "Expense", "is_group": 1}, "name")
	frappe.get_doc(
		{"doctype": "Account", "account_name": MEAL_ACCOUNT, "company": company, "parent_account": parent, "is_group": 0, "root_type": "Expense"}
	).insert(ignore_permissions=True)
	return name


def _meal_note_users(branch: str | None) -> list[str]:
	"""Who hears of a staff meal handed over with nothing in stock: by permissions. The owner, and
	whoever may manage staff meals (their job, or a manager role without a job) in that branch."""
	from xpos.api.staff_setup import ROLES
	from xpos.xpos_restaurant.access import level
	from xpos.xpos_restaurant.branches import user_branches

	out = []
	for user in frappe.get_all("User", filters={"enabled": 1, "user_type": "System User", "name": ["not in", ["Administrator", "Guest"]]}, pluck="name"):
		roles = set(frappe.get_roles(user))
		if "System Manager" in roles:
			out.append(user)
			continue
		lvl = level("shifts", user)
		if not (bool(ROLES & roles) if lvl is None else lvl != "none"):
			continue
		allowed = user_branches(user)
		if branch and allowed is not None and branch not in allowed:
			continue
		out.append(user)
	return out


def _tell_managers(meal, profile) -> None:
	"""A meal handed over with nothing in stock: a note to the owner / branch managers."""
	try:
		item_name = frappe.db.get_value("Item", meal.item, "item_name") or meal.item
		for user in _meal_note_users(meal.branch):
			frappe.get_doc(
				{
					"doctype": "Notification Log",
					"for_user": user,
					"type": "Alert",
					"document_type": "Staff Meal",
					"document_name": meal.name,
					"subject": _("Staff meal handed over with nothing in stock: {0} ({1}) in {2}. Record its purchase.").format(
						item_name, meal.employee_name, meal.branch or profile.name
					),
				}
			).insert(ignore_permissions=True)
	except Exception:
		frappe.log_error(title="Staff meal stock note")


def _components(item: str, qty: float) -> list[tuple[str, float]]:
	"""A meal with a recipe (Product Bundle) uses its ingredients."""
	if frappe.db.exists("Product Bundle", {"new_item_code": item, "disabled": 0}):
		bundle = frappe.get_doc("Product Bundle", {"new_item_code": item})
		return [(r.item_code, flt(r.qty) * qty) for r in bundle.items]
	if frappe.db.get_value("Item", item, "is_stock_item"):
		return [(item, qty)]
	return []


@frappe.whitelist(methods=["POST"])
def give(name: str, pos_profile: str, skip: int = 0, pos_opening_shift: str = "", at: str = "") -> dict:
	"""The cashier handed the meal over (or it was skipped). Safe to send twice."""
	_require_pos_user()
	meal = _lock_meal(name)
	if meal.status not in ("Waiting", "Sent"):
		return {"status": meal.status, "by": _who(meal.get("given_by") or meal.get("sent_by"))}
	if pos_opening_shift and not meal.get("pos_opening_shift"):
		meal.db_set("pos_opening_shift", pos_opening_shift)
	if meal.status == "Waiting" and meal.expires_at and meal.expires_at < now_datetime() and not at:
		meal.db_set("status", "Expired")
		frappe.throw(_("This meal was removed (not handed over in time)."))
	if int(skip or 0):
		meal.db_set({"status": "Skipped", "given_by": frappe.session.user, "given_at": now_datetime()})
		return {"status": "Skipped"}
	profile = frappe.get_cached_doc("POS Profile", pos_profile)
	lines = _components(meal.item, flt(meal.qty) or 1)
	entry = None
	cost = 0.0
	missing = 0
	if lines:
		account = _meal_account(profile.company)
		# Not enough in stock (an outside meal not bought in Purchases, or materials short): the meal
		# is handed over anyway (the cashier is never stopped) and the manager sees it as missing.
		frappe.db.savepoint("staff_meal_stock")
		try:
			se = frappe.get_doc(
				{
					"doctype": "Stock Entry",
					"stock_entry_type": "Material Issue",
					"purpose": "Material Issue",
					"company": profile.company,
					"remarks": _("Staff meal: {0}").format(meal.employee_name),
					"items": [
						{
							"item_code": code,
							"qty": qty,
							"s_warehouse": profile.warehouse,
							"expense_account": account,
							"cost_center": profile.cost_center,
						}
						for code, qty in lines
					],
				}
			)
			se.flags.ignore_permissions = True
			se.insert()
			se.submit()
			entry = se.name
			cost = flt(se.total_outgoing_value)
		except Exception:
			frappe.db.rollback(save_point="staff_meal_stock")
			frappe.clear_messages()
			missing = 1
			cost = sum(flt(frappe.db.get_value("Item", code, "valuation_rate")) * flt(qty) for code, qty in lines)
			_tell_managers(meal, profile)
	extra = {}
	if meal.meta.has_field("cost"):
		extra = {"cost": round(cost, 2), "stock_missing": missing}
	meal.db_set({"status": "Given", "given_by": frappe.session.user, "given_at": _when(at), "stock_entry": entry, **extra})
	return {"status": "Given", "stock_entry": entry}
