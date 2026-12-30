"""The simple Stock screen: receive goods, move them between branches, write off waste, count the
store, and see balances and movements - each branch's store, without ERPNext's forms.

Everything is saved as ERPNext's own documents (Stock Entry, Stock Reconciliation), so stock
values, accounts and reports stay exactly as before. A branch manager works on their branch only.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from xpos.xpos_restaurant.branches import branch_profiles, check_branch, visible_branches

ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner", "Stock Manager", "Stock User"}

KIND_LABELS = {
	"Material Receipt": "Received",
	"Material Transfer": "Transfer",
	"Material Issue": "Waste / used",
	"Stock Reconciliation": "Count",
	"Sales Invoice": "Sold",
	"POS Invoice": "Sold",
	"Purchase Receipt": "Purchase",
	"Purchase Invoice": "Purchase",
}


def _guard(write: bool = False, part=None):
	from xpos.xpos_restaurant.access import require

	def legacy():
		if not ROLES & set(frappe.get_roles()):
			frappe.throw(_("Only a manager can use the stock screen."), frappe.PermissionError)
		return True

	require(part or 'stock', write, legacy)


def _company() -> str:
	return frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")


def branch_store(branch: str) -> str | None:
	"""The store a branch sells from (its tills' warehouse)."""
	for p in branch_profiles(branch):
		wh = frappe.db.get_value("POS Profile", p, "warehouse")
		if wh:
			return wh
	return None


def _store(branch: str) -> str:
	if not branch or not frappe.db.exists("Branch", branch):
		frappe.throw(_("Choose the branch."))
	check_branch(branch)
	wh = branch_store(branch)
	if not wh:
		frappe.throw(_("This branch has no till with a store yet."))
	return wh


def _rows(rows) -> list[dict]:
	rows = frappe.parse_json(rows) if isinstance(rows, str) else (rows or [])
	out = []
	for r in rows:
		item, qty = (r.get("item") or "").strip(), flt(r.get("qty"))
		if not item:
			continue
		if not frappe.db.get_value("Item", item, "is_stock_item"):
			frappe.throw(_("{0} is not a stock material.").format(item))
		out.append({**r, "item": item, "qty": qty})
	if not out:
		frappe.throw(_("Add at least one material."))
	return out


@frappe.whitelist()
def get_stock_context() -> dict:
	"""Branches (with their store) and the materials to pick from."""
	_guard(False, ['stock'])
	branches = [{"branch": b, "store": branch_store(b)} for b in visible_branches()]
	all_branches = [{"branch": b, "store": branch_store(b)} for b in frappe.get_all("Branch", pluck="name", order_by="name asc")]
	items = frappe.get_all(
		"Item",
		filters={"is_stock_item": 1, "disabled": 0, "has_variants": 0},
		fields=["name", "item_name", "stock_uom", "item_group", "valuation_rate"],
		order_by="item_name asc",
		limit_page_length=5000,
	)
	return {
		"branches": [b for b in branches if b["store"]],
		"all_branches": [b for b in all_branches if b["store"]],
		"items": [
			{"item": i.name, "item_name": i.item_name, "uom": i.stock_uom, "group": i.item_group, "rate": flt(i.valuation_rate)}
			for i in items
		],
	}


@frappe.whitelist()
def get_balance(branch: str) -> dict:
	_guard(False, ['stock_balance', 'stock_count', 'stock_transfer', 'stock_waste', 'stock_receive'])
	wh = _store(branch)
	bins = {
		b.item_code: b
		for b in frappe.get_all("Bin", filters={"warehouse": wh}, fields=["item_code", "actual_qty", "stock_value", "valuation_rate"])
	}
	mins = dict(
		frappe.get_all("Item Reorder", filters={"warehouse": wh, "parenttype": "Item"}, fields=["parent", "warehouse_reorder_level"], as_list=True)
	)
	rows = []
	for i in frappe.get_all(
		"Item",
		filters={"is_stock_item": 1, "disabled": 0, "has_variants": 0},
		fields=["name", "item_name", "stock_uom", "item_group"],
		order_by="item_group asc, item_name asc",
		limit_page_length=5000,
	):
		b = bins.get(i.name)
		qty = flt(b.actual_qty) if b else 0
		if not b and not mins.get(i.name):
			continue  # never stocked here
		rows.append(
			{
				"item": i.name,
				"item_name": i.item_name,
				"uom": i.stock_uom,
				"group": i.item_group,
				"qty": qty,
				"value": round(flt(b.stock_value), 2) if b else 0,
				"rate": round(flt(b.valuation_rate), 2) if b else 0,
				"min": flt(mins.get(i.name)),
			}
		)
	from xpos.xpos_restaurant.access import can_see

	if not can_see("costs"):  # this job sees quantities, not money
		for r in rows:
			r["value"] = r["rate"] = 0
		return {"branch": branch, "store": wh, "rows": rows, "total_value": 0, "hide_costs": 1}
	return {"branch": branch, "store": wh, "rows": rows, "total_value": round(sum(r["value"] for r in rows), 2)}


def _entry(purpose: str, rows: list[dict], source: str | None, target: str | None, note: str | None) -> dict:
	doc = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": purpose,
			"purpose": purpose,
			"company": _company(),
			"from_warehouse": source,
			"to_warehouse": target,
			"remarks": (note or "").strip() or None,
			"items": [
				{
					"item_code": r["item"],
					"qty": r["qty"],
					"s_warehouse": source,
					"t_warehouse": target,
					**({"basic_rate": flt(r.get("rate")), "set_basic_rate_manually": 1} if purpose == "Material Receipt" and flt(r.get("rate")) else {}),
				}
				for r in rows
				if r["qty"] > 0
			],
		}
	)
	if not doc.items:
		frappe.throw(_("Write the quantities."))
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.submit()
	return {"name": doc.name, "value": round(flt(doc.total_incoming_value or doc.total_outgoing_value), 2)}


@frappe.whitelist(methods=["POST"])
def receive(branch: str, rows, note: str | None = None) -> dict:
	"""Goods that came into the branch store (with their cost per unit)."""
	_guard(True, 'stock_receive')
	return _entry("Material Receipt", _rows(rows), None, _store(branch), note)


@frappe.whitelist(methods=["POST"])
def transfer(from_branch: str, to_branch: str, rows, note: str | None = None) -> dict:
	"""Move goods from this branch's store to another branch's store."""
	_guard(True, 'stock_transfer')
	source = _store(from_branch)
	if not to_branch or not frappe.db.exists("Branch", to_branch) or to_branch == from_branch:
		frappe.throw(_("Choose the other branch."))
	target = branch_store(to_branch)
	if not target:
		frappe.throw(_("That branch has no till with a store yet."))
	return _entry("Material Transfer", _rows(rows), source, target, note)


@frappe.whitelist(methods=["POST"])
def waste(branch: str, rows, note: str | None = None) -> dict:
	"""Goods thrown away or used outside sales (spoiled, staff use...)."""
	_guard(True, 'stock_waste')
	if not (note or "").strip():
		frappe.throw(_("Write the reason."))
	rows = _rows(rows)
	store = _store(branch)
	from xpos.xpos_restaurant.approvals import check as needs_owner

	value = 0.0
	for r in rows:
		rate = flt(frappe.db.get_value("Bin", {"item_code": r["item"], "warehouse": store}, "valuation_rate")) or flt(
			frappe.db.get_value("Item", r["item"], "valuation_rate")
		)
		value += flt(r["qty"]) * rate
	pending = needs_owner(
		"waste", value, branch, "xpos.api.stock_simple.waste", {"branch": branch, "rows": rows, "note": note}, note.strip()
	)
	if pending:
		return pending
	return _entry("Material Issue", rows, store, None, note)


@frappe.whitelist(methods=["POST"])
def count(branch: str, rows, note: str | None = None) -> dict:
	"""What was actually found in the store: the balance becomes this (only the counted materials)."""
	_guard(True, 'stock_count')
	wh = _store(branch)
	rows = _rows(rows)
	doc = frappe.get_doc(
		{
			"doctype": "Stock Reconciliation",
			"company": _company(),
			"purpose": "Stock Reconciliation",
			"posting_date": nowdate(),
			"set_posting_time": 0,
			"items": [],
		}
	)
	diff = []
	for r in rows:
		if r["qty"] < 0:
			frappe.throw(_("A count can't be below zero."))
		current = flt(frappe.db.get_value("Bin", {"item_code": r["item"], "warehouse": wh}, "actual_qty"))
		rate = flt(frappe.db.get_value("Bin", {"item_code": r["item"], "warehouse": wh}, "valuation_rate")) or flt(
			frappe.db.get_value("Item", r["item"], "valuation_rate")
		)
		if abs(current - r["qty"]) < 1e-9 and current >= 0:
			continue
		doc.append("items", {"item_code": r["item"], "warehouse": wh, "qty": r["qty"], "valuation_rate": rate or 0.01})
		diff.append({"item": r["item"], "before": current, "after": r["qty"]})
	if not doc.items:
		return {"name": None, "changed": []}
	if note:
		doc.add_comment("Comment", note)
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.submit()
	return {"name": doc.name, "changed": diff}


@frappe.whitelist()
def get_movements(branch: str, from_date: str | None = None, to_date: str | None = None, item: str | None = None) -> list[dict]:
	"""Every in and out of the branch store, newest first."""
	_guard(False, 'stock_balance')
	from xpos.xpos_restaurant.access import can_see

	show_costs = can_see("costs")
	wh = _store(branch)
	to_date = getdate(to_date or nowdate())
	from_date = getdate(from_date or add_days(to_date, -6))
	filters = {"warehouse": wh, "is_cancelled": 0, "posting_date": ["between", [from_date, to_date]]}
	if item:
		filters["item_code"] = item
	rows = frappe.get_all(
		"Stock Ledger Entry",
		filters=filters,
		fields=["posting_date", "posting_time", "item_code", "actual_qty", "qty_after_transaction", "voucher_type", "voucher_no", "stock_value_difference"],
		order_by="posting_date desc, posting_time desc, creation desc",
		limit_page_length=1000,
	)
	names = dict(frappe.get_all("Item", filters={"name": ["in", list({r.item_code for r in rows}) or [""]]}, fields=["name", "item_name"], as_list=True))
	# A count records the new balance, not the change: work the change out from the row before.
	for i, r in enumerate(rows):
		if r.voucher_type != "Stock Reconciliation":
			continue
		before = next((x.qty_after_transaction for x in rows[i + 1 :] if x.item_code == r.item_code), None)
		if before is None:
			before = frappe.db.sql(
				"""SELECT qty_after_transaction FROM `tabStock Ledger Entry` WHERE item_code=%s AND warehouse=%s
				AND is_cancelled=0 AND (posting_date < %s OR (posting_date = %s AND posting_time < %s))
				ORDER BY posting_date DESC, posting_time DESC, creation DESC LIMIT 1""",
				(r.item_code, wh, r.posting_date, r.posting_date, r.posting_time),
			)
			before = before[0][0] if before else 0
		r.actual_qty = flt(r.qty_after_transaction) - flt(before)
	out = []
	for r in rows:
		kind = KIND_LABELS.get(r.voucher_type, r.voucher_type)
		if r.voucher_type == "Stock Entry":
			purpose = frappe.db.get_value("Stock Entry", r.voucher_no, "purpose")
			kind = KIND_LABELS.get(purpose, purpose)
		out.append(
			{
				"date": f"{r.posting_date} {str(r.posting_time)[:5]}",
				"item": r.item_code,
				"item_name": names.get(r.item_code, r.item_code),
				"qty": flt(r.actual_qty),
				"after": flt(r.qty_after_transaction),
				"value": round(flt(r.stock_value_difference), 2) if show_costs else 0,
				"kind": kind,
				"doc": r.voucher_no,
			}
		)
	return out


@frappe.whitelist()
def get_recent(branch: str) -> list[dict]:
	"""The last receipts, transfers, waste and counts of this branch."""
	_guard(False, ['stock'])
	wh = _store(branch)
	entries = frappe.db.sql(
		"""SELECT DISTINCT se.name, se.purpose, se.posting_date, se.owner, se.remarks, se.total_incoming_value,
			se.total_outgoing_value, se.docstatus
		FROM `tabStock Entry` se INNER JOIN `tabStock Entry Detail` d ON d.parent = se.name
		WHERE (d.s_warehouse = %(w)s OR d.t_warehouse = %(w)s) AND se.docstatus < 2
		ORDER BY se.creation DESC LIMIT 30""",
		{"w": wh},
		as_dict=True,
	)
	counts = frappe.db.sql(
		"""SELECT DISTINCT sr.name, sr.posting_date, sr.owner, sr.docstatus FROM `tabStock Reconciliation` sr
		INNER JOIN `tabStock Reconciliation Item` i ON i.parent = sr.name
		WHERE i.warehouse = %(w)s AND sr.docstatus < 2 ORDER BY sr.creation DESC LIMIT 15""",
		{"w": wh},
		as_dict=True,
	)
	out = [
		{
			"name": e.name,
			"kind": KIND_LABELS.get(e.purpose, e.purpose),
			"date": str(e.posting_date),
			"by": frappe.utils.get_fullname(e.owner),
			"note": e.remarks or "",
			"value": round(flt(e.total_incoming_value or e.total_outgoing_value), 2),
			"lines": cint(frappe.db.count("Stock Entry Detail", {"parent": e.name})),
		}
		for e in entries
	] + [
		{
			"name": c.name,
			"kind": "Count",
			"date": str(c.posting_date),
			"by": frappe.utils.get_fullname(c.owner),
			"note": "",
			"value": 0,
			"lines": cint(frappe.db.count("Stock Reconciliation Item", {"parent": c.name})),
		}
		for c in counts
	]
	out.sort(key=lambda x: x["date"], reverse=True)
	return out[:40]


@frappe.whitelist()
def get_document(name: str) -> dict:
	"""The lines of one receipt / transfer / waste / count."""
	_guard(False, ['stock'])
	if frappe.db.exists("Stock Entry", name):
		doc = frappe.get_doc("Stock Entry", name)
		lines = [
			{"item_name": d.item_name, "qty": flt(d.qty), "uom": d.uom, "rate": round(flt(d.basic_rate), 2), "from": d.s_warehouse or "", "to": d.t_warehouse or ""}
			for d in doc.items
		]
		part = {"Material Receipt": "stock_receive", "Material Transfer": "stock_transfer", "Material Issue": "stock_waste"}.get(doc.purpose, "")
		return {"name": name, "kind": KIND_LABELS.get(doc.purpose, doc.purpose), "date": str(doc.posting_date), "note": doc.remarks or "", "lines": lines, "part": part, "docstatus": doc.docstatus}
	if frappe.db.exists("Stock Reconciliation", name):
		doc = frappe.get_doc("Stock Reconciliation", name)
		lines = [
			{"item_name": d.item_name, "qty": flt(d.qty), "uom": "", "rate": round(flt(d.valuation_rate), 2), "before": flt(d.current_qty), "from": "", "to": d.warehouse}
			for d in doc.items
		]
		return {"name": name, "kind": "Count", "date": str(doc.posting_date), "note": "", "lines": lines, "part": "stock_count", "docstatus": doc.docstatus}
	frappe.throw(_("Not found."))


# ---- New raw material (from the stock, purchases and recipe screens) ----------------------------

# Units offered on the screens: (unit, label). Only those that exist on the site are shown.
MATERIAL_UNITS = [("Kg", "Kilo"), ("Gram", "Gram"), ("Litre", "Litre"), ("Millilitre", "Millilitre"), ("Nos", "Piece"), ("Box", "Box")]


def _may_add_material() -> bool:
	from xpos.xpos_restaurant.access import job_of
	from xpos.xpos_restaurant.owner import is_owner

	if is_owner():
		return True
	job = job_of()
	if job is not None:
		return any(job["areas"].get(a) == "edit" for a in ("stock", "purchases", "menu"))
	return bool(ROLES & set(frappe.get_roles()))


@frappe.whitelist()
def get_material_units() -> list[dict]:
	return [{"uom": u, "label": _(label)} for u, label in MATERIAL_UNITS if frappe.db.exists("UOM", u)]


@frappe.whitelist(methods=["POST"])
def add_material(item_name: str, uom: str) -> dict:
	"""A new raw material (a stock item that isn't sold), ready for recipes, purchases and stock."""
	if not _may_add_material():
		frappe.throw(_("Only a manager can add materials."), frappe.PermissionError)
	item_name = " ".join((item_name or "").split())
	if not item_name:
		frappe.throw(_("Write the material's name."))
	if uom not in {u for u, _l in MATERIAL_UNITS} or not frappe.db.exists("UOM", uom):
		frappe.throw(_("Choose the unit."))
	same = frappe.db.get_value("Item", {"item_name": item_name, "is_stock_item": 1, "disabled": 0}, ["name", "stock_uom"], as_dict=True)
	if same:
		frappe.throw(_("There is already a material called {0} ({1}).").format(item_name, same.name))
	group = "Raw Material" if frappe.db.exists("Item Group", "Raw Material") else frappe.db.get_value("Item Group", {"is_group": 0}, "name")
	n = frappe.db.count("Item", {"name": ["like", "RM-%"]}) + 1
	while frappe.db.exists("Item", f"RM-{n:04d}"):
		n += 1
	doc = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": f"RM-{n:04d}",
			"item_name": item_name,
			"item_group": group,
			"stock_uom": uom,
			"is_stock_item": 1,
			"is_sales_item": 0,
			"is_purchase_item": 1,
			"include_item_in_manufacturing": 1,
			"xpos_hide_in_pos": 1,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	return {"item": doc.name, "item_name": doc.item_name, "uom": doc.stock_uom, "rate": 0}
