"""The simple Offers screen: three kinds of offer on top of X POS's POS Offer.

- a discount on an item or a menu group (percent, amount off, or a set price), optionally from a
  quantity;
- a free item: buy N of an item / group, get M of an item free;
- a discount on the whole bill from an amount.

An offer is for every branch or for one branch (POS Offer.warehouse = the branch's store, which
the tills already filter on). The tills of the branches concerned are switched to look for offers.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from xpos.xpos_restaurant.branches import branch_profiles, user_branches, visible_branches

VIEW_ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner"}
KINDS = ("discount", "free", "bill")


def _view():
	from xpos.xpos_restaurant.access import require

	require("menu", False, lambda: bool(VIEW_ROLES & set(frappe.get_roles())), _("Only a manager can open the offers."))


def _may_edit() -> bool:
	from xpos.xpos_restaurant.access import can_edit
	from xpos.xpos_restaurant.owner import is_owner

	return can_edit("menu", is_owner())


def _edit():
	_view()
	if not _may_edit():
		frappe.throw(_("Only the owner changes the offers."), frappe.PermissionError)


def _store_of(branch: str) -> str | None:
	from xpos.api.stock_simple import branch_store

	return branch_store(branch)


def _branch_by_store() -> dict[str, str]:
	out = {}
	for b in frappe.get_all("Branch", pluck="name"):
		wh = _store_of(b)
		if wh:
			out[wh] = b
	return out


def _kind(o) -> str:
	if o.offer == "Grand Total" or o.apply_on == "Transaction":
		return "bill"
	if o.offer == "Give Product":
		return "free"
	return "discount"


def _row(o, stores: dict) -> dict:
	kind = _kind(o)
	today = getdate(nowdate())
	status = "off" if cint(o.disabled) else "ended" if o.valid_upto and getdate(o.valid_upto) < today else "later" if o.valid_from and getdate(o.valid_from) > today else "on"
	return {
		"name": o.name,
		"kind": kind,
		"branch": stores.get(o.warehouse or "", "") if o.warehouse else "",
		"on": "group" if o.apply_on == "Item Group" else "item",
		"item": o.item or "",
		"group": o.item_group or "",
		"discount_type": {"Rate": "price", "Discount Amount": "amount"}.get(o.discount_type or "", "percent"),
		"value": flt(o.rate if o.discount_type == "Rate" else o.discount_amount if o.discount_type == "Discount Amount" else o.discount_percentage),
		"min_qty": flt(o.min_qty),
		"min_amt": flt(o.min_amt),
		"free_item": o.apply_item_code or "",
		"free_qty": flt(o.given_qty),
		"from_date": str(o.valid_from or ""),
		"to_date": str(o.valid_upto or ""),
		"auto": cint(o.auto),
		"active": 0 if cint(o.disabled) else 1,
		"status": status,
	}


FIELDS = [
	"name", "offer", "apply_on", "item", "item_group", "discount_type", "rate", "discount_amount", "discount_percentage",
	"min_qty", "min_amt", "apply_item_code", "given_qty", "valid_from", "valid_upto", "auto", "disabled", "warehouse",
]


@frappe.whitelist()
def get_offers() -> dict:
	_view()
	stores = _branch_by_store()
	mine = user_branches()
	rows = []
	for o in frappe.get_all("POS Offer", filters={"offer": ["in", ["Item Price", "Give Product", "Grand Total"]]}, fields=FIELDS, order_by="disabled asc, modified desc"):
		r = _row(o, stores)
		if mine is not None and r["branch"] and r["branch"] not in mine:
			continue
		rows.append(r)
	items = frappe.get_all(
		"Item", filters={"is_sales_item": 1, "disabled": 0, "has_variants": 0}, fields=["name", "item_name", "item_group"], order_by="item_name asc", limit_page_length=3000
	)
	groups = sorted({i.item_group for i in items if i.item_group})
	return {
		"rows": rows,
		"branches": visible_branches(),
		"items": [{"item": i.name, "item_name": i.item_name, "group": i.item_group} for i in items],
		"groups": groups,
		"can_edit": _may_edit(),
		"all_branches": mine is None,
	}


def _company() -> str:
	return frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")


def _describe(d) -> str:
	if d.kind == "bill":
		return _("{0}% off the bill from {1}").format(flt(d.value), flt(d.min_amt))
	target = d.get("item") if d.on == "item" else d.get("group")
	if d.kind == "free":
		return _("Buy {0} {1}, get {2} {3} free").format(flt(d.min_qty) or 1, target, flt(d.free_qty), d.free_item)
	return _("{0} on {1}").format(flt(d.value), target)


@frappe.whitelist(methods=["POST"])
def save_offer(data) -> dict:
	_edit()
	d = frappe._dict(frappe.parse_json(data) if isinstance(data, str) else (data or {}))
	title = (d.get("name") or "").strip()
	old = d.get("old_name")
	if not title:
		frappe.throw(_("Write the offer's name."))
	if d.kind not in KINDS:
		frappe.throw(_("Choose the kind of offer."))
	branch = (d.get("branch") or "").strip()
	mine = user_branches()
	if branch:
		if not frappe.db.exists("Branch", branch):
			frappe.throw(_("Choose the branch."))
		if mine is not None and branch not in mine:
			frappe.throw(_("You manage {0} only.").format(", ".join(mine)), frappe.PermissionError)
		store = _store_of(branch)
		if not store:
			frappe.throw(_("{0} has no till yet.").format(branch))
	elif mine is not None:
		frappe.throw(_("Choose the branch."))
	else:
		store = None
	if d.get("to_date") and d.get("from_date") and getdate(d.to_date) < getdate(d.from_date):
		frappe.throw(_("The end date is before the start date."))

	if old and old != title:
		if frappe.db.exists("POS Offer", title):
			frappe.throw(_("There is already an offer called {0}.").format(title))
		frappe.rename_doc("POS Offer", old, title, force=True)
	if old:
		doc = frappe.get_doc("POS Offer", title)
	else:
		if frappe.db.exists("POS Offer", title):
			frappe.throw(_("There is already an offer called {0}.").format(title))
		doc = frappe.new_doc("POS Offer")
		doc.title = title
		doc.company = _company()

	# Start from a clean offer so fields of another kind don't stay behind.
	doc.update(
		{
			"item": None, "item_group": None, "brand": None, "apply_item_code": None, "apply_item_group": None, "apply_type": "",
			"discount_type": "", "rate": 0, "discount_amount": 0, "discount_percentage": 0, "given_qty": 0, "less_then": 0,
			"min_qty": 0, "max_qty": 0, "min_amt": 0, "max_amt": 0, "replace_item": 0, "replace_cheapest_item": 0,
			"coupon_based": 0, "pos_profile": None,
		}
	)
	if d.kind == "bill":
		if not 0 < flt(d.value) <= 100:
			frappe.throw(_("Write the discount percent (1 to 100)."))
		doc.update({"apply_on": "Transaction", "offer": "Grand Total", "discount_percentage": flt(d.value), "min_amt": flt(d.min_amt)})
	else:
		if d.on == "group":
			if not d.get("group") or not frappe.db.exists("Item Group", d.group):
				frappe.throw(_("Choose the menu group."))
			doc.update({"apply_on": "Item Group", "item_group": d.group})
		else:
			if not d.get("item") or not frappe.db.exists("Item", d.item):
				frappe.throw(_("Choose the item."))
			doc.update({"apply_on": "Item Code", "item": d.item})
		doc.min_qty = flt(d.min_qty)
		if d.kind == "discount":
			value = flt(d.value)
			if value <= 0:
				frappe.throw(_("Write the discount."))
			if d.discount_type == "price":
				doc.update({"offer": "Item Price", "discount_type": "Rate", "rate": value})
			elif d.discount_type == "amount":
				doc.update({"offer": "Item Price", "discount_type": "Discount Amount", "discount_amount": value})
			else:
				if value > 100:
					frappe.throw(_("Write the discount percent (1 to 100)."))
				doc.update({"offer": "Item Price", "discount_type": "Discount Percentage", "discount_percentage": value})
		else:
			if not d.get("free_item") or not frappe.db.exists("Item", d.free_item):
				frappe.throw(_("Choose the free item."))
			if flt(d.free_qty) <= 0:
				frappe.throw(_("Write how many are free."))
			doc.update({"offer": "Give Product", "apply_type": "Item Code", "apply_item_code": d.free_item, "given_qty": flt(d.free_qty), "min_qty": flt(d.min_qty) or 1})
	doc.warehouse = store
	doc.valid_from = d.get("from_date") or nowdate()
	doc.valid_upto = d.get("to_date") or None
	doc.auto = 1 if cint(d.get("auto", 1)) else 0
	doc.disabled = 0 if cint(d.get("active", 1)) else 1
	doc.description = _describe(d)
	doc.flags.ignore_permissions = True
	doc.save() if not doc.is_new() else doc.insert()
	_tills_look_for_offers(branch)
	return _row(frappe.db.get_value("POS Offer", doc.name, FIELDS, as_dict=True), _branch_by_store())


def _tills_look_for_offers(branch: str | None):
	"""The tills ask for offers only when this is on (POS Profile: auto fetch coupons/gifts)."""
	if not frappe.get_meta("POS Profile").has_field("auto_fetch_coupons_gifts"):
		return
	tills = branch_profiles(branch) if branch else frappe.get_all("POS Profile", filters={"disabled": 0}, pluck="name")
	for till in tills:
		if not cint(frappe.db.get_value("POS Profile", till, "auto_fetch_coupons_gifts")):
			doc = frappe.get_doc("POS Profile", till)
			doc.auto_fetch_coupons_gifts = 1
			doc.flags.ignore_permissions = True
			doc.save()


def _check_offer_branch(name: str):
	wh = frappe.db.get_value("POS Offer", name, "warehouse")
	mine = user_branches()
	if mine is None:
		return
	branch = _branch_by_store().get(wh or "")
	if not branch or branch not in mine:
		frappe.throw(_("You manage {0} only.").format(", ".join(mine)), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def set_offer_active(name: str, active: int) -> dict:
	_edit()
	_check_offer_branch(name)
	frappe.db.set_value("POS Offer", name, "disabled", 0 if cint(active) else 1)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def delete_offer(name: str) -> dict:
	_edit()
	_check_offer_branch(name)
	used = frappe.db.exists("DocType", "POS Offer Detail") and frappe.db.exists("POS Offer Detail", {"offer_name": name})
	if used:
		frappe.db.set_value("POS Offer", name, "disabled", 1)
		return {"ok": True, "stopped": True}
	frappe.delete_doc("POS Offer", name, ignore_permissions=True)
	return {"ok": True}
