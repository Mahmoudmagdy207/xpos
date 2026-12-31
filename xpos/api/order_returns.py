"""Returning an order, or making it free, from the orders screen (cashier) and the web.

A return never deletes anything: the order stays as it was and a return invoice is made against
it (the items chosen, each one either back to the store or written off as waste, with why).
"Free" is for a customer who had a complaint and was right: the money goes back but the food was
eaten, so nothing comes back to the store.

Who may do it is set in Jobs: "Return an order" (with how many hours back it reaches) and "Make an
order free" (open, or a number / an amount the owner gives each person and tops up). There is no
approval box: without the power the button isn't there.

The money: the person writes how it went back (cash, card, wallet... or no money). Cash paid
from the drawer is taken from the drawer of the shift it was paid in, whatever shift the order
was sold in, so that shift's count closes right; the old shift's closing is never touched.

The desktop program does the same without internet: the return waits on the computer and is
made here when the server answers (its client id makes it happen once).
"""

import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, flt, get_datetime, now_datetime, nowdate, nowtime

from xpos.xpos_restaurant.cashier_rules import actor

PARTS = {"Return": "order_return", "Free": "order_free"}


# ---------------------------------------------------------------- who may do what


def powers_of(user: str) -> dict:
	"""What this person may do: return (and how many hours back), make free (and what is left)."""
	from xpos.xpos_restaurant.access import job_of, level
	from xpos.xpos_restaurant.owner import is_owner

	out = {"return": False, "hours": 0.0, "free": False, "free_mode": "open", "free_left": 0.0, "owner": False}
	if not user or user == "Guest" or not frappe.db.get_value("User", user, "enabled"):
		return out
	if is_owner(user):
		return {**out, "return": True, "free": True, "owner": True}
	job = job_of(user) or {}
	ret = job.get("returns") or {}
	out["return"] = level(PARTS["Return"], user) == "edit"
	out["free"] = level(PARTS["Free"], user) == "edit"
	out["hours"] = flt(ret.get("hours"))
	out["free_mode"] = ret.get("free_mode") or "count"
	if frappe.get_meta("User").has_field("xpos_free_left"):
		out["free_left"] = flt(frappe.db.get_value("User", user, "xpos_free_left"))
	return out


@frappe.whitelist()
def get_my_return_powers(pos_profile: str = "", for_user: str = "") -> dict:
	"""Kept on the cashier computer (each user apart), so it works the same without internet."""
	user = frappe.session.user
	if pos_profile:
		_till(pos_profile)
		user = actor()
	if for_user and for_user not in (user, frappe.session.user):
		return powers_of("")
	return powers_of(user)


def _till(pos_profile: str) -> None:
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)


def _branch_ok(user: str, branch: str | None) -> bool:
	from xpos.xpos_restaurant.branches import user_branches
	from xpos.xpos_restaurant.owner import is_owner

	if is_owner(user):
		return True
	allowed = user_branches(user)
	return allowed is None or not branch or branch in allowed


# ---------------------------------------------------------------- the order


def _find(invoice: str) -> str:
	"""The server's name of the order (it may be given by the cashier computer's own id)."""
	if invoice and frappe.db.exists("Sales Invoice", invoice):
		return invoice
	if invoice and frappe.get_meta("Sales Invoice").has_field("xpos_local_id"):
		name = frappe.db.get_value("Sales Invoice", {"xpos_local_id": invoice, "docstatus": 1, "is_return": 0}, "name")
		if name:
			return name
	return ""


def _returned(invoice: str) -> dict:
	"""Quantity already returned of each line of the order."""
	rows = frappe.db.sql(
		"""SELECT sii.sales_invoice_item AS row, SUM(ABS(sii.qty)) AS qty
		FROM `tabSales Invoice Item` sii INNER JOIN `tabSales Invoice` si ON si.name = sii.parent
		WHERE si.docstatus = 1 AND si.is_return = 1 AND si.return_against = %s
		GROUP BY sii.sales_invoice_item""",
		invoice,
		as_dict=True,
	)
	return {r.row: flt(r.qty) for r in rows if r.row}


def _age_hours(doc) -> float:
	when = get_datetime(f"{doc.posting_date} {doc.posting_time or '00:00:00'}")
	return (now_datetime() - when).total_seconds() / 3600


def recipe_parts(codes=None) -> dict:
	"""Each meal's recipe: {meal: [{item_code, item_name, qty (per meal), uom, stock}]}."""
	filters = {"parent": ["in", list(codes) or [""]]} if codes is not None else {}
	rows = frappe.get_all("Product Bundle Item", filters=filters, fields=["parent", "item_code", "qty", "uom", "idx"], order_by="parent asc, idx asc")
	out = {}
	for r in rows:
		out.setdefault(r.parent, []).append(
			{
				"item_code": r.item_code,
				"item_name": frappe.get_cached_value("Item", r.item_code, "item_name") or r.item_code,
				"qty": flt(r.qty),
				"uom": r.uom or frappe.get_cached_value("Item", r.item_code, "stock_uom") or "",
				"stock": cint(frappe.get_cached_value("Item", r.item_code, "is_stock_item")),
			}
		)
	return out


@frappe.whitelist()
def get_all_recipes() -> dict:
	"""Every meal's recipe, kept on the cashier computer (a return without internet shows them)."""
	if frappe.session.user == "Guest":
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return recipe_parts()


def _order_data(doc) -> dict:
	returned = _returned(doc.name)
	recipes = recipe_parts({r.item_code for r in doc.items})
	bundles = set(recipes)
	contact = {}
	for f in ("xpos_delivery_address", "xpos_contact_phone", "contact_mobile", "xpos_delivery_location"):
		if doc.meta.has_field(f) and doc.get(f):
			contact[f] = doc.get(f)
	if not contact.get("xpos_delivery_address") and doc.get("customer_address"):
		try:
			from xpos.api.customer_addresses import address_text

			contact["xpos_delivery_address"] = address_text(doc.customer_address)
		except Exception:
			pass
	history = frappe.get_all(
		"XPOS Order Return",
		filters={"invoice": doc.name},
		fields=["kind", "user", "refund_amount", "refund_mode", "reason", "at", "items", "return_invoice"],
		order_by="at asc",
	)
	for h in history:
		h["user_name"] = frappe.utils.get_fullname(h.user)
		h["at"] = str(h.at or "")[:16]
		try:
			h["items"] = json.loads(h["items"] or "[]")
		except ValueError:
			h["items"] = []
	items = []
	for r in doc.items:
		items.append(
			{
				"row": r.name,
				"item_code": r.item_code,
				"item_name": r.item_name,
				"qty": flt(r.qty),
				"rate": flt(r.rate),
				"amount": flt(r.amount),
				"returned": flt(returned.get(r.name)),
				"uid": r.get("xpos_line_uid") or "",
				"modifier_of": r.get("xpos_modifier_of") or "",
				"notes": r.get("pos_notes") or "",
				"recipe": r.item_code in bundles,
				"parts": recipes.get(r.item_code, []),
				"stock": cint(frappe.get_cached_value("Item", r.item_code, "is_stock_item")),
			}
		)
	till = doc.pos_profile or ""
	return {
		"name": doc.name,
		"local_id": doc.get("xpos_local_id") or "",
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"order_type": doc.get("xpos_order_type") or "",
		"table": doc.get("xpos_table") or "",
		"till": till,
		"branch": frappe.db.get_value("POS Profile", till, "xpos_branch") if till else "",
		"cashier": frappe.utils.get_fullname(doc.owner),
		"posting_date": str(doc.posting_date),
		"posting_time": str(doc.posting_time or "")[:5],
		"shift": doc.get("pos_opening_shift") or "",
		"items": items,
		"taxes": [{"label": t.description or t.account_head, "amount": flt(t.tax_amount_after_discount_amount or t.tax_amount)} for t in doc.get("taxes") or [] if flt(t.tax_amount)],
		"discount": flt(doc.discount_amount),
		"net_total": flt(doc.net_total),
		"items_total": round(sum(flt(r.amount) for r in doc.items), 2),
		"grand_total": flt(doc.rounded_total or doc.grand_total),
		"payments": [{"mode": p.mode_of_payment, "amount": flt(p.amount)} for p in doc.payments if flt(p.amount)],
		"change": flt(doc.change_amount),
		"driver": doc.get("xpos_driver") or "",
		"contact": contact,
		"history": history,
		"refunded": round(sum(flt(h.refund_amount) for h in history), 2),
		"age_hours": round(_age_hours(doc), 2),
	}


@frappe.whitelist()
def get_order(invoice: str, pos_profile: str = "") -> dict:
	"""The order in full (items, money, customer) and what was returned of it before."""
	name = _find(invoice)
	if not name:
		frappe.throw(_("This order is not on the server yet."))
	doc = frappe.get_doc("Sales Invoice", name)
	user = actor() if pos_profile else frappe.session.user
	if pos_profile:
		_till(pos_profile)
		same = frappe.db.get_value("POS Profile", doc.pos_profile, "xpos_branch") == frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
		if doc.pos_profile != pos_profile and not same:
			frappe.throw(_("Invoice not found"))
	else:
		_web_guard()
		if not _branch_ok(user, frappe.db.get_value("POS Profile", doc.pos_profile, "xpos_branch")):
			frappe.throw(_("Invoice not found"))
	data = _order_data(doc)
	data["powers"] = powers_of(user)
	return data


def _web_guard() -> None:
	from xpos.xpos_restaurant.access import require

	user = frappe.session.user
	p = powers_of(user)
	if p["return"] or p["free"]:
		return
	require(["sales_reports", "shift_reports"], False, lambda: bool({"Restaurant Manager", "Restaurant Owner", "System Manager"} & set(frappe.get_roles())))


# ---------------------------------------------------------------- the returns safe (one per branch)

SAFE = "__safe__"


def safe_title(branch: str | None) -> str:
	return f"خزنة المرتجعات - {branch}" if branch else "خزنة المرتجعات"


def returns_safe(branch: str | None) -> str:
	"""The branch's returns safe: a cash box of its own (shown in the cash book with its balance),
	made the first time it is needed."""
	name = safe_title(branch)
	if frappe.db.exists("Mode of Payment", name):
		return name
	company = frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
	cash = frappe.get_cached_value("Company", company, "default_cash_account") or frappe.db.get_value(
		"Account", {"company": company, "account_type": "Cash", "is_group": 0}, "name"
	)
	parent = frappe.db.get_value("Account", cash, "parent_account") if cash else None
	parent = parent or frappe.db.get_value("Account", {"company": company, "account_type": "Cash", "is_group": 1}, "name") or frappe.db.get_value(
		"Account", {"company": company, "root_type": "Asset", "is_group": 1, "parent_account": ["is", "set"]}, "name"
	)
	account = frappe.db.get_value("Account", {"company": company, "account_name": name}, "name")
	if not account:
		acc = frappe.get_doc({"doctype": "Account", "account_name": name, "parent_account": parent, "company": company, "account_type": "Cash", "is_group": 0})
		acc.flags.ignore_permissions = True
		acc.insert()
		account = acc.name
	mop = frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": name, "type": "Cash", "enabled": 1, "accounts": [{"company": company, "default_account": account}]})
	mop.flags.ignore_permissions = True
	mop.insert()
	return mop.name


def safe_balance(branch: str | None) -> float:
	name = safe_title(branch)
	account = frappe.db.get_value("Mode of Payment Account", {"parent": name}, "default_account")
	if not account:
		return 0.0
	return flt(frappe.db.sql("SELECT SUM(debit - credit) FROM `tabGL Entry` WHERE account = %s AND is_cancelled = 0", account)[0][0])


@frappe.whitelist()
def get_return_sources(invoice: str = "", branch: str = "", pos_profile: str = "") -> dict:
	"""Where the money can come from: the returns safe (its balance), and from the web the open
	shifts of the order's branch (their drawer) and the other payment methods."""
	if pos_profile:
		_till(pos_profile)
		branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch") or ""
	else:
		_web_guard()
		name = _find(invoice)
		if name:
			branch = frappe.db.get_value("POS Profile", frappe.db.get_value("Sales Invoice", name, "pos_profile"), "xpos_branch") or ""
		if not _branch_ok(frappe.session.user, branch):
			frappe.throw(_("This order is from another branch."), frappe.PermissionError)
	out = {"branch": branch, "safe": {"name": safe_title(branch), "balance": round(safe_balance(branch), 2)}}
	if not pos_profile:
		from xpos.api.shifts import resolve_cash_mode_of_payment

		tills = frappe.get_all("POS Profile", filters={"xpos_branch": branch}, pluck="name") if branch else []
		shifts = frappe.get_all(
			"POS Opening Shift",
			filters={"status": "Open", "docstatus": 1, "pos_profile": ["in", tills or [""]]},
			fields=["name", "user", "pos_profile", "period_start_date"],
			order_by="creation desc",
		)
		out["shifts"] = [
			{"name": x.name, "user_name": frappe.utils.get_fullname(x.user), "till": x.pos_profile, "since": str(x.period_start_date or "")[:16], "cash_mode": resolve_cash_mode_of_payment(x.pos_profile)}
			for x in shifts
		]
		out["modes"] = frappe.get_all("Mode of Payment", filters={"enabled": 1, "type": ["!=", "Cash"]}, pluck="name", order_by="name asc")
	return out


# ---------------------------------------------------------------- making the return


def _open_shift(user: str, pos_profile: str) -> str:
	return frappe.db.get_value(
		"POS Opening Shift", {"user": user, "pos_profile": pos_profile, "status": "Open", "docstatus": 1}, "name", order_by="creation desc"
	) or ""


@frappe.whitelist(methods=["POST"])
def create(data, pos_opening_shift: str = "") -> dict:
	"""Make the return (or the free order). data: client_id, kind, invoice, lines [{row, qty,
	action: restock | waste}], refund_mode ("" = no money), reason, pos_profile, at, offline."""
	data = frappe._dict(frappe.parse_json(data) if isinstance(data, str) else (data or {}))
	client_id = str(data.get("client_id") or "")[:140]
	if client_id:
		done = frappe.db.get_value("XPOS Order Return", {"client_id": client_id}, ["name", "return_invoice", "refund_amount"], as_dict=True)
		if done:
			return {"name": done.name, "return_invoice": done.return_invoice, "amount": flt(done.refund_amount), "again": 1}
	kind = "Free" if data.get("kind") == "Free" else "Return"
	pos_profile = data.get("pos_profile") or ""
	user = actor() if pos_profile else frappe.session.user
	cashier = user
	if pos_profile:
		_till(pos_profile)
	offline = cint(data.get("offline"))
	# The branch manager / owner who opened the invoices on the till does it, with their own
	# powers and in their name (the cashier stays signed in).
	manager = str(data.get("manager") or "")
	if pos_profile and manager and manager != user:
		from xpos.api.cashier_invoices import get_invoice_unlockers
		from xpos.xpos_restaurant.cashier_rules import _unlock_key

		opened_by = frappe.cache.get_value(_unlock_key(user, pos_profile))
		if not (opened_by == manager or (offline and manager in {r["user"] for r in get_invoice_unlockers(pos_profile)})):
			frappe.throw(_("Only the branch manager or the owner can open the invoices."), frappe.PermissionError)
		user = manager

	name = _find(data.get("invoice") or "")
	if not name:
		frappe.throw(_("This order is not on the server yet."))
	src = frappe.get_doc("Sales Invoice", name)
	if src.docstatus != 1 or cint(src.is_return):
		frappe.throw(_("This order can't be returned."))
	branch = frappe.db.get_value("POS Profile", src.pos_profile, "xpos_branch") or ""
	if pos_profile and branch != (frappe.db.get_value("POS Profile", pos_profile, "xpos_branch") or ""):
		frappe.throw(_("This order is from another branch."))
	if not pos_profile and not _branch_ok(user, branch):
		frappe.throw(_("This order is from another branch."), frappe.PermissionError)

	p = powers_of(user)
	if kind == "Return" and not p["return"]:
		frappe.throw(_("Your job doesn't include returning orders."), frappe.PermissionError)
	if kind == "Free" and not p["free"]:
		frappe.throw(_("Your job doesn't include making an order free."), frappe.PermissionError)
	reason = str(data.get("reason") or "").strip()[:500]
	if kind == "Free" and not reason:
		frappe.throw(_("Write why the order is free."))

	# What comes back, line by line (never more than what is left of a line).
	returned = _returned(src.name)
	by_row = {r.name: r for r in src.items}
	# The cashier computer without internet knows its own line ids only.
	by_uid = {r.get("xpos_line_uid"): r for r in src.items if r.get("xpos_line_uid")}
	want = {}
	actions = {}
	part_actions = {}
	for line in data.get("lines") or []:
		row = by_row.get(line.get("row")) or by_uid.get(line.get("uid") or "")
		qty = flt(line.get("qty"))
		if not row or qty <= 0:
			continue
		left = flt(row.qty) - flt(returned.get(row.name))
		if qty > left + 1e-9:
			frappe.throw(_("{0}: only {1} left to return.").format(row.item_name, frappe.utils.fmt_money(left, precision=0) if left == int(left) else left))
		want[row.name] = qty
		actions[row.name] = "waste" if kind == "Free" or line.get("action") == "waste" else "restock"
		# A meal: each of its materials back to the store or thrown away.
		chosen = line.get("parts") if isinstance(line.get("parts"), dict) else {}
		part_actions[row.name] = {code: ("restock" if kind != "Free" and a == "restock" else "waste") for code, a in chosen.items()}
		if part_actions[row.name]:
			actions[row.name] = "restock" if "restock" in part_actions[row.name].values() else "waste"
	if not want:
		frappe.throw(_("Choose what comes back."))

	old_value = sum(flt(by_row[r].amount) / flt(by_row[r].qty or 1) * q for r, q in want.items())
	items_total = sum(flt(r.amount) for r in src.items) or 1
	ratio = min(1.0, old_value / items_total)
	if not offline:
		if p["hours"] and _age_hours(src) > p["hours"] + 1e-6:
			frappe.throw(_("This order is older than your job allows ({0} hours).").format(frappe.utils.flt(p["hours"], 1)), frappe.PermissionError)
		if kind == "Free" and not p["owner"] and p["free_mode"] != "open":
			need = 1 if p["free_mode"] == "count" else flt(src.rounded_total or src.grand_total) * ratio
			if p["free_left"] + 1e-6 < need:
				frappe.throw(_("You have no free orders left. Ask the owner."), frappe.PermissionError)

	# The shift whose drawer the money comes out of (the cashier's open one; none from the web).
	shift = ""
	if pos_profile:
		shift = pos_opening_shift or data.get("pos_opening_shift") or _open_shift(user, pos_profile)
		if shift and not frappe.db.exists("POS Opening Shift", shift):
			shift = ""
	mode = str(data.get("refund_mode") or "")
	pos_profile_for_shift = ""
	from_safe = mode == SAFE
	if from_safe:
		# Paid from the branch's returns safe: no drawer changes (the cashier's closing stays as is).
		mode = returns_safe(branch)
	elif not pos_profile and data.get("web_shift"):
		# From the web, out of an open shift's drawer of the order's branch.
		ws = frappe.db.get_value("POS Opening Shift", data.get("web_shift"), ["name", "status", "docstatus", "pos_profile"], as_dict=True)
		if not ws or ws.status != "Open" or ws.docstatus != 1 or (frappe.db.get_value("POS Profile", ws.pos_profile, "xpos_branch") or "") != branch:
			frappe.throw(_("That shift is not open anymore."))
		shift = ws.name
		pos_profile_for_shift = ws.pos_profile
	if mode and not frappe.db.exists("Mode of Payment", mode):
		frappe.throw(_("Unknown payment method {0}.").format(mode))

	# A return made on a cashier computer without internet that arrives after its shift closed
	# stays under that shift (like a late sale); otherwise it can't go on a closed shift.
	invoice_shift = "" if from_safe else shift
	if invoice_shift and frappe.db.get_value("POS Opening Shift", shift, "status") != "Open":
		from xpos.xpos_restaurant.devices import desktop_code

		if not desktop_code():
			invoice_shift = ""
	till = pos_profile or pos_profile_for_shift or src.pos_profile
	ret = _build(src, want, ratio, mode, invoice_shift, till, kind, reason)
	ret.flags.ignore_permissions = True
	# The order's lines and charges keep their own cost centres (e.g. the main one for a delivery
	# charge) even when the cashier may only use the branch's: this copies an order, it picks nothing.
	ret.flags.ignore_user_permissions = True
	ret.insert()
	ret.submit()
	amount = abs(flt(ret.rounded_total or ret.grand_total))

	# What goes back on the shelf comes in by a stock entry (the order's food was taken out when it
	# was sold; waste simply stays out). Never stops the return.
	waste_entry = _restock(src, want, actions, reason, part_actions) if cint(src.update_stock) else ""

	if kind == "Free" and not p["owner"] and p["free_mode"] != "open" and frappe.get_meta("User").has_field("xpos_free_left"):
		used = 1 if p["free_mode"] == "count" else amount
		frappe.db.set_value("User", user, "xpos_free_left", max(0.0, flt(frappe.db.get_value("User", user, "xpos_free_left")) - used), update_modified=False)

	try:
		at = get_datetime(data.get("at")) if data.get("at") else now_datetime()
	except Exception:
		at = now_datetime()
	recipes_of = recipe_parts({by_row[r].item_code for r in want})
	cash_mode = ""
	if invoice_shift:
		from xpos.api.shifts import resolve_cash_mode_of_payment

		cash_mode = resolve_cash_mode_of_payment(till)
	log = frappe.get_doc(
		{
			"doctype": "XPOS Order Return",
			"kind": kind,
			"invoice": src.name,
			"return_invoice": ret.name,
			"user": user,
			"cashier": cashier if cashier != user else None,
			"pos_profile": pos_profile or src.pos_profile,
			"branch": branch or None,
			"pos_opening_shift": invoice_shift or None,
			"original_shift": src.get("pos_opening_shift") or None,
			"old_shift": 1 if invoice_shift and src.get("pos_opening_shift") and src.get("pos_opening_shift") != shift else 0,
			"refund_mode": mode,
			"refund_amount": amount,
			"from_drawer": 1 if invoice_shift and mode and mode == cash_mode else 0,
			"reason": reason,
			"items": json.dumps(
				[
					{
						"row": r,
						"item_code": by_row[r].item_code,
						"name": by_row[r].item_name,
						"qty": q,
						"amount": round(flt(by_row[r].amount) / flt(by_row[r].qty or 1) * q, 2),
						"action": actions[r],
						"parts": [
							{"item_code": pt["item_code"], "name": pt["item_name"], "qty": round(pt["qty"] * q, 3), "uom": pt["uom"], "action": (part_actions.get(r) or {}).get(pt["item_code"], actions[r])}
							for pt in recipes_of.get(by_row[r].item_code, [])
						],
					}
					for r, q in want.items()
				],
				ensure_ascii=False,
			),
			"waste_entry": waste_entry or None,
			"client_id": client_id or frappe.generate_hash(length=16),
			"at": at,
			"offline": offline,
			"source": ("cashier" if pos_profile else "web") + (" safe" if from_safe else ""),
		}
	)
	log.flags.ignore_permissions = True
	log.flags.ignore_user_permissions = True
	log.insert()
	# Sent after its shift was closed (no internet then): the closing shows it now.
	if shift and frappe.db.get_value("POS Opening Shift", shift, "status") == "Closed":
		from xpos.api.shifts import refresh_closing_expected

		refresh_closing_expected(shift)
	return {"name": log.name, "return_invoice": ret.name, "amount": amount}


def _build(src, want: dict, ratio: float, mode: str, shift: str, till: str, kind: str, reason: str):
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	# Who may return was checked above (Jobs and the branch); the cashier may be kept to the
	# branch's cost centre, which the order (or its delivery charge) need not carry.
	import frappe.model.mapper as mapper

	plain = mapper.get_mapped_doc
	mapper.get_mapped_doc = lambda *a, **k: plain(*a, **{**k, "ignore_permissions": True})
	try:
		ret = make_return_doc("Sales Invoice", src.name)
	finally:
		mapper.get_mapped_doc = plain
	keep = []
	for it in ret.items:
		q = want.get(it.get("sales_invoice_item"))
		if q:
			it.qty = -q
			it.stock_qty = -q * flt(it.conversion_factor or 1)
			keep.append(it)
	ret.set("items", keep)
	for i, it in enumerate(ret.items, 1):
		it.idx = i
	ret.set("packed_items", [])
	# A part of the order: its share of the order discount and of the fixed charges (delivery...).
	if ratio < 0.9999:
		if flt(src.discount_amount):
			ret.discount_amount = -flt(src.discount_amount) * ratio
		for t in ret.get("taxes") or []:
			if t.charge_type == "Actual":
				t.tax_amount = -abs(flt(t.tax_amount)) * ratio
	ret.posting_date = nowdate()
	ret.posting_time = nowtime()
	ret.set_posting_time = 1
	ret.due_date = nowdate()
	ret.pos_profile = till
	if src.meta.has_field("pos_opening_shift"):
		ret.pos_opening_shift = shift or None
	if ret.meta.has_field("xpos_local_id"):
		ret.xpos_local_id = None
	# The return itself moves no stock (see _restock): a past negative balance of a material can't
	# get in its way, and waste needs nothing.
	ret.update_stock = 0
	if ret.meta.has_field("xpos_return_kind"):
		ret.xpos_return_kind = kind
		ret.xpos_return_reason = reason
	ret.run_method("calculate_taxes_and_totals")
	total = flt(ret.rounded_total or ret.grand_total)
	ret.set("payments", [])
	if mode and shift:
		ret.is_pos = 1
		ret.append("payments", {"mode_of_payment": mode, "amount": total})
		ret.paid_amount = total
		ret.base_paid_amount = total * flt(ret.conversion_rate or 1)
	elif mode:
		# From the web (no drawer): the money goes back by the method written, outside any shift.
		ret.is_pos = 1
		ret.append("payments", {"mode_of_payment": mode, "amount": total})
		ret.paid_amount = total
		ret.base_paid_amount = total * flt(ret.conversion_rate or 1)
	else:
		# No money went back: a credit note only.
		ret.is_pos = 0
		ret.paid_amount = 0
	ret.change_amount = 0
	ret.base_change_amount = 0
	ret.write_off_amount = 0
	return ret


def _restock(src, want: dict, actions: dict, reason: str, part_actions: dict | None = None) -> str:
	"""Lines back to the store: the item (or the materials of its recipe chosen) comes in again."""
	rows = {}
	part_actions = part_actions or {}
	by_row = {r.name: r for r in src.items}
	for row, q in want.items():
		if actions.get(row) != "restock":
			continue
		it = by_row[row]
		wh = it.warehouse or frappe.db.get_value("POS Profile", src.pos_profile, "warehouse")
		if not wh:
			continue
		parts = frappe.get_all("Product Bundle Item", filters={"parent": it.item_code}, fields=["item_code", "qty"]) if frappe.db.exists("Product Bundle", it.item_code) else []
		chosen = part_actions.get(row) or {}
		if parts and chosen:
			parts = [p for p in parts if chosen.get(p.item_code) == "restock"]
			if not parts:
				continue
		for code, qty in [(p.item_code, flt(p.qty) * q) for p in parts] or [(it.item_code, q * flt(it.conversion_factor or 1))]:
			if not cint(frappe.get_cached_value("Item", code, "is_stock_item")) or qty <= 0:
				continue
			key = (code, wh)
			rows[key] = rows.get(key, 0) + qty
	if not rows:
		return ""
	frappe.db.savepoint("xpos_return_restock")
	try:
		items = []
		for (code, wh), qty in rows.items():
			rate = flt(frappe.db.get_value("Bin", {"item_code": code, "warehouse": wh}, "valuation_rate")) or flt(frappe.get_cached_value("Item", code, "valuation_rate"))
			items.append({"item_code": code, "qty": qty, "t_warehouse": wh, "basic_rate": rate, "allow_zero_valuation_rate": 0 if rate else 1})
		doc = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"purpose": "Material Receipt",
				"company": src.company,
				"remarks": _("Back to the store from returned order {0}").format(src.name) + (f" — {reason}" if reason else ""),
				"items": items,
			}
		)
		doc.flags.ignore_permissions = True
		doc.flags.ignore_user_permissions = True
		doc.insert()
		doc.submit()
		return doc.name
	except Exception:
		frappe.db.rollback(save_point="xpos_return_restock")
		frappe.log_error(title="Return back to the store", message=frappe.get_traceback())
		return ""


# ---------------------------------------------------------------- web page


@frappe.whitelist()
def list_returns(from_date: str | None = None, to_date: str | None = None, branch: str | None = None, kind: str | None = None) -> dict:
	"""Every return and free order (who, when, items, back to the store / waste, why, money)."""
	_web_guard()
	from xpos.xpos_restaurant.branches import visible_branches

	user = frappe.session.user
	branches = visible_branches()
	from_date = from_date or add_to_date(nowdate(), days=-7)
	to_date = to_date or nowdate()
	filters = {"at": ["between", [f"{from_date} 00:00:00", f"{to_date} 23:59:59"]]}
	if kind in ("Return", "Free"):
		filters["kind"] = kind
	if branch:
		filters["branch"] = branch
	rows = frappe.get_all(
		"XPOS Order Return",
		filters=filters,
		fields=["name", "kind", "invoice", "return_invoice", "user", "cashier", "pos_profile", "branch", "pos_opening_shift", "original_shift", "old_shift", "refund_mode", "refund_amount", "from_drawer", "reason", "items", "at", "offline", "source", "waste_entry"],
		order_by="at desc",
		limit_page_length=1000,
	)
	out = []
	for r in rows:
		if r.branch and r.branch not in branches:
			continue
		r["user_name"] = frappe.utils.get_fullname(r.user)
		r["cashier_name"] = frappe.utils.get_fullname(r.cashier) if r.get("cashier") else ""
		r["at"] = str(r.at or "")[:16]
		try:
			r["items"] = json.loads(r["items"] or "[]")
		except ValueError:
			r["items"] = []
		r["customer_name"] = frappe.db.get_value("Sales Invoice", r.invoice, "customer_name") or ""
		out.append(r)
	summary = {
		"returns": sum(1 for r in out if r.kind == "Return"),
		"returns_amount": round(sum(flt(r.refund_amount) for r in out if r.kind == "Return"), 2),
		"free": sum(1 for r in out if r.kind == "Free"),
		"free_amount": round(sum(flt(r.refund_amount) for r in out if r.kind == "Free"), 2),
		"waste_lines": sum(1 for r in out for i in r["items"] if i.get("action") == "waste"),
	}
	return {
		"rows": out,
		"summary": summary,
		"branches": branches,
		"powers": powers_of(user),
		"modes": frappe.get_all("Mode of Payment", filters={"enabled": 1}, pluck="name", order_by="name asc"),
	}


@frappe.whitelist()
def search_orders(search: str = "", day: str | None = None, branch: str | None = None) -> list[dict]:
	"""For the web page: orders to return / make free (by number, customer or day)."""
	_web_guard()
	from xpos.xpos_restaurant.branches import visible_branches

	branches = visible_branches()
	filters = {"docstatus": 1, "is_return": 0, "is_pos": 1}
	if day:
		filters["posting_date"] = day
	if branch:
		filters["pos_profile"] = ["in", frappe.get_all("POS Profile", filters={"xpos_branch": branch}, pluck="name") or [""]]
	else:
		filters["pos_profile"] = ["in", frappe.get_all("POS Profile", filters={"xpos_branch": ["in", branches or [""]]}, pluck="name") or [""]]
	or_filters = None
	if search:
		or_filters = {"name": ["like", f"%{search}%"], "customer_name": ["like", f"%{search}%"]}
	rows = frappe.get_all(
		"Sales Invoice",
		filters=filters,
		or_filters=or_filters,
		fields=["name", "customer_name", "posting_date", "posting_time", "grand_total", "rounded_total", "pos_profile"],
		order_by="creation desc",
		limit_page_length=60,
	)
	for r in rows:
		r["posting_time"] = str(r.posting_time or "")[:5]
		r["posting_date"] = str(r.posting_date)
		r["total"] = flt(r.rounded_total or r.grand_total)
	return rows


@frappe.whitelist(methods=["POST"])
def give_free(user: str, amount: float) -> dict:
	"""The owner tops up what a person may still make free (a number of orders or an amount)."""
	from xpos.xpos_restaurant.owner import is_owner

	if not is_owner():
		frappe.throw(_("Only the owner can do this."), frappe.PermissionError)
	if not frappe.db.exists("User", user):
		frappe.throw(_("User not found"))
	left = max(0.0, flt(frappe.db.get_value("User", user, "xpos_free_left")) + flt(amount))
	frappe.db.set_value("User", user, "xpos_free_left", left, update_modified=False)
	return {"user": user, "free_left": left}


# ---------------------------------------------------------------- the shift report


def shift_returns(name: str, returns: list) -> dict:
	"""The return invoices of a shift sorted out: returns of this shift's own orders, free orders,
	and money paid back here for orders of earlier shifts (taken from this drawer, not counted
	in this shift's sales)."""
	logs = {
		r.return_invoice: r
		for r in frappe.get_all(
			"XPOS Order Return",
			filters={"return_invoice": ["in", [i.name for i in returns] or [""]]},
			fields=["return_invoice", "kind", "invoice", "original_shift", "refund_mode", "refund_amount", "reason", "client_id", "at", "user"],
		)
	}
	own = {"count": 0, "amount": 0.0}
	free = []
	old = []
	ids = []
	for i in returns:
		amount = abs(flt(i.get("rounded_total") or i.grand_total))
		log = logs.get(i.name)
		against = i.get("return_against") or (log.invoice if log else "")
		shift_of = (log.original_shift if log else "") or (frappe.db.get_value("Sales Invoice", against, "pos_opening_shift") if against else "")
		kind = (log.kind if log else "") or i.get("xpos_return_kind") or "Return"
		if log and log.client_id:
			ids.append(log.client_id)
		entry = {
			"invoice": against,
			"kind": kind,
			"amount": round(amount, 2),
			"mode": log.refund_mode if log else "",
			"reason": (log.reason if log else "") or i.get("xpos_return_reason") or "",
			"time": str(log.at)[11:16] if log and log.at else "",
			"shift": shift_of or "",
		}
		if shift_of and shift_of != name:
			old.append(entry)
		elif kind == "Free":
			free.append(entry)
		else:
			own["count"] += 1
			own["amount"] += amount
	return {"own": own, "free": free, "old": old, "ids": ids}
