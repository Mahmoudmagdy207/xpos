"""The simple Menu screen: each menu item with its price, picture, extras (modifier groups) and
recipe (the materials one portion uses) in one place, and the extras groups themselves.

Saved as ERPNext's own records - Item, Item Price (the tills' price list), Product Bundle (the
recipe the stock is taken from) and Item Modifier Group - so the tills and reports keep working as
they are. The owner edits the menu (one menu for every branch); a branch manager can look.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from xpos.xpos_restaurant.branch_prices import get_branch_prices, set_branch_prices, sync_price
from xpos.xpos_restaurant.owner import is_owner

VIEW_ROLES = {"System Manager", "Restaurant Manager", "Restaurant Owner"}


def _can_view():
	from xpos.xpos_restaurant.access import require

	require("menu", False, lambda: bool(VIEW_ROLES & set(frappe.get_roles())), _("Only a manager can open the menu."))


def _may_edit(part: str | None = None) -> bool:
	"""The owner edits everything; a job edits the parts it was given (part None: any of them)."""
	from xpos.xpos_restaurant.access import can_edit

	owner = is_owner()
	if part:
		return can_edit(part, owner)
	return any(can_edit(p, owner) for p in MENU_PARTS)


def _can(part: str) -> None:
	_can_view()
	if not _may_edit(part):
		frappe.throw(_("Only the owner changes the menu."), frappe.PermissionError)


MENU_PARTS = ("menu_items", "menu_prices", "menu_recipes", "menu_modifiers")


def _can_edit():
	_can_view()
	if not _may_edit():
		frappe.throw(_("Only the owner changes the menu."), frappe.PermissionError)


def price_list() -> str:
	"""The main price list, where menu prices live (branches with their own prices copy it)."""
	from xpos.xpos_restaurant.branch_prices import main_list

	return main_list()


def _menu_root() -> str:
	return frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name") or "All Item Groups"


def _show_costs() -> bool:
	from xpos.xpos_restaurant.access import can_see

	return can_see("costs")


def _costs(material_codes: set[str]) -> dict[str, float]:
	if not _show_costs():
		return {}  # this job doesn't see costs
	if not material_codes:
		return {}
	return {
		i.name: flt(i.valuation_rate)
		for i in frappe.get_all("Item", filters={"name": ["in", list(material_codes)]}, fields=["name", "valuation_rate"])
	}


@frappe.whitelist()
def get_menu() -> dict:
	_can_view()
	show_costs = _show_costs()
	pl = price_list()
	items = frappe.get_all(
		"Item",
		filters={"is_sales_item": 1, "has_variants": 0, "is_stock_item": 0},
		fields=["name", "item_name", "item_group", "image", "disabled"],
		order_by="item_group asc, item_name asc",
		limit_page_length=5000,
	)
	prices = dict(frappe.get_all("Item Price", filters={"price_list": pl, "selling": 1}, fields=["item_code", "price_list_rate"], as_list=True))
	bundles = {b.new_item_code: b.name for b in frappe.get_all("Product Bundle", filters={"disabled": 0}, fields=["name", "new_item_code"])}
	lines = frappe.get_all("Product Bundle Item", filters={"parent": ["in", list(bundles.values()) or [""]]}, fields=["parent", "item_code", "qty"])
	rate = _costs({line.item_code for line in lines})
	cost: dict[str, float] = {}
	for line in lines:
		cost[line.parent] = cost.get(line.parent, 0) + flt(line.qty) * rate.get(line.item_code, 0)
	materials = frappe.get_all(
		"Item",
		filters={"is_stock_item": 1, "disabled": 0, "has_variants": 0},
		fields=["name", "item_name", "stock_uom", "valuation_rate"],
		order_by="item_name asc",
		limit_page_length=5000,
	)
	groups = sorted({i.item_group for i in items if i.item_group} | set(
		frappe.get_all("Item Group", filters={"is_group": 0, "name": ["not in", ["Raw Material", "Sub Assemblies", "Consumable", "Services"]]}, pluck="name")
	))
	return {
		"can_edit": _may_edit(),
		"can": {p.split("_", 1)[1]: _may_edit(p) for p in MENU_PARTS},
		"show_costs": _show_costs(),
		"scope": _scope(),
		"branches": frappe.get_all("Branch", pluck="name", order_by="name asc"),
		"price_list": pl,
		"groups": groups,
		"items": [
			{
				"item": i.name,
				"item_name": i.item_name,
				"group": i.item_group,
				"image": i.image or "",
				"disabled": cint(i.disabled),
				"price": flt(prices.get(i.name)),
				"cost": round(cost.get(bundles.get(i.name), 0), 2),
				"has_recipe": i.name in bundles,
			}
			for i in items
		],
		"materials": [
			{"item": m.name, "item_name": m.item_name, "uom": m.stock_uom, "rate": flt(m.valuation_rate) if show_costs else 0} for m in materials
		],
		"modifier_groups": frappe.get_all(
			"Item Modifier Group", filters={"disabled": 0}, fields=["name", "group_name"], order_by="sort_order asc, group_name asc"
		),
	}


@frappe.whitelist()
def get_item(item: str) -> dict:
	_can_view()
	doc = frappe.get_doc("Item", item)
	bundle = frappe.db.get_value("Product Bundle", {"new_item_code": item}, "name")
	recipe = []
	if bundle:
		rows = frappe.get_all("Product Bundle Item", filters={"parent": bundle}, fields=["item_code", "qty", "uom"], order_by="idx asc")
		rate = _costs({r.item_code for r in rows})
		names = dict(frappe.get_all("Item", filters={"name": ["in", [r.item_code for r in rows] or [""]]}, fields=["name", "item_name"], as_list=True))
		recipe = [
			{"item": r.item_code, "item_name": names.get(r.item_code, r.item_code), "qty": flt(r.qty), "uom": r.uom or "", "rate": rate.get(r.item_code, 0)}
			for r in rows
		]
	return {
		"item": doc.name,
		"item_name": doc.item_name,
		"group": doc.item_group,
		"image": doc.image or "",
		"disabled": cint(doc.disabled),
		"description": doc.description if doc.description != doc.item_name else "",
		"price": flt(frappe.db.get_value("Item Price", {"item_code": item, "price_list": price_list(), "selling": 1}, "price_list_rate")),
		"modifiers": [r.modifier_group for r in (doc.get("xpos_modifier_groups") or [])],
		"recipe": recipe,
		"branch_prices": get_branch_prices(doc.name),
		**_scoped_view(doc),
	}


def _scope() -> list[str] | None:
	"""The branches a job's menu changes stay in (None: the menu itself, every branch)."""
	from xpos.xpos_restaurant.access import menu_branches

	return menu_branches()


def _scoped_view(doc) -> dict:
	"""For a job that changes the menu in its own branches: price and on/off as its branch sees them."""
	scope = _scope()
	if not scope:
		return {}
	from xpos.api.stopped_items import stopped_in

	own = {r["branch"]: r["price"] for r in get_branch_prices(doc.name)}
	base = flt(frappe.db.get_value("Item Price", {"item_code": doc.name, "price_list": price_list(), "selling": 1}, "price_list_rate"))
	stopped = stopped_in(doc.name)
	return {
		"scope": scope,
		"price": own.get(scope[0], base),
		"disabled": 1 if cint(doc.disabled) or all(b in stopped for b in scope) else 0,
		"branch_prices": [],
	}


def _save_in_branches(item: str, data, may_prices: bool, may_items: bool, scope: list[str], new: bool) -> None:
	"""A branch-only job: price → its branches' price; on/off → stopped in its branches."""
	from xpos.api.stopped_items import set_stops

	if may_prices and not new:
		others = [r for r in get_branch_prices(item) if r["branch"] not in scope]
		set_branch_prices(item, others + [{"branch": b, "price": flt(data.get("price"))} for b in scope])
	if may_items:
		if cint(data.get("disabled")):
			set_stops(item, scope)
		else:
			set_stops(item, [], scope)
		if new:  # a new item from a branch shows only in that branch until the owner opens it
			others = [b for b in frappe.get_all("Branch", pluck="name") if b not in scope]
			set_stops(item, others)


def _group(name: str) -> str:
	name = (name or "").strip()
	if not name:
		frappe.throw(_("Choose the category."))
	if not frappe.db.exists("Item Group", name):
		frappe.get_doc({"doctype": "Item Group", "item_group_name": name, "parent_item_group": _menu_root(), "is_group": 0}).insert(
			ignore_permissions=True
		)
	return name


@frappe.whitelist(methods=["POST"])
def save_item(data) -> dict:
	"""Create or update a menu item with its price, extras and recipe."""
	_can_edit()
	data = frappe.parse_json(data) if isinstance(data, str) else frappe._dict(data or {})
	may_items, may_prices, may_recipes = _may_edit("menu_items"), _may_edit("menu_prices"), _may_edit("menu_recipes")
	existing = data.get("item") and frappe.db.exists("Item", data.get("item"))
	if not existing and not may_items:
		frappe.throw(_("Your job doesn't include adding menu items."), frappe.PermissionError)
	scope = _scope()
	if scope and existing:
		# Changes stay in this job's branches: the item itself (name, group...) stays as it is.
		_save_in_branches(data.get("item"), data, may_prices, may_items, scope, new=False)
		if may_recipes:
			_set_recipe(frappe.get_doc("Item", data.get("item")), data.get("recipe") or [])
		return get_item(data.get("item"))
	if existing and not may_items:
		# Only the parts this job may change; the item itself stays as it is.
		if may_prices:
			_set_price(data.get("item"), flt(data.get("price")))
			if "branch_prices" in data:
				set_branch_prices(data.get("item"), data.get("branch_prices") or [])
		if may_recipes:
			_set_recipe(frappe.get_doc("Item", data.get("item")), data.get("recipe") or [])
		return get_item(data.get("item"))
	name = (data.get("item_name") or "").strip()
	if not name:
		frappe.throw(_("Write the item's name."))
	group = _group(data.get("group"))
	if data.get("item") and frappe.db.exists("Item", data.get("item")):
		doc = frappe.get_doc("Item", data.get("item"))
	else:
		doc = frappe.new_doc("Item")
		doc.update(
			{
				"item_code": _new_code(name),
				"is_stock_item": 0,
				"is_sales_item": 1,
				"include_item_in_manufacturing": 0,
				"stock_uom": frappe.db.get_value("UOM", "Nos", "name") or frappe.db.get_value("UOM", {}, "name"),
			}
		)
	doc.item_name = name
	doc.item_group = group
	doc.description = (data.get("description") or "").strip() or name
	doc.disabled = 0 if scope else cint(data.get("disabled"))
	if "image" in data:
		doc.image = data.get("image") or None
	if doc.meta.has_field("xpos_modifier_groups"):
		doc.set("xpos_modifier_groups", [{"modifier_group": g} for g in (data.get("modifiers") or []) if frappe.db.exists("Item Modifier Group", g)])
	doc.flags.ignore_permissions = True
	doc.save()

	if may_prices:
		_set_price(doc.name, flt(data.get("price")))
		if "branch_prices" in data and not scope:
			set_branch_prices(doc.name, data.get("branch_prices") or [])
	if may_recipes:
		_set_recipe(doc, data.get("recipe") or [])
	if scope:
		_save_in_branches(doc.name, data, False, True, scope, new=True)
	return get_item(doc.name)


def _new_code(name: str) -> str:
	"""MENU-0001, MENU-0002... (the name shown everywhere is the item's name)."""
	n = frappe.db.count("Item", {"name": ["like", "MENU-%"]}) + 1
	while frappe.db.exists("Item", f"MENU-{n:04d}"):
		n += 1
	return f"MENU-{n:04d}"


def _set_price(item: str, price: float):
	pl = price_list()
	existing = frappe.db.get_value("Item Price", {"item_code": item, "price_list": pl, "selling": 1}, "name")
	if existing:
		frappe.db.set_value("Item Price", existing, "price_list_rate", price)
		sync_price(frappe.get_doc("Item Price", existing))  # branches without their own price follow
	elif price:
		frappe.get_doc({"doctype": "Item Price", "item_code": item, "price_list": pl, "price_list_rate": price, "selling": 1}).insert(
			ignore_permissions=True
		)


def _set_recipe(item_doc, rows):
	rows = [r for r in (frappe.parse_json(rows) if isinstance(rows, str) else rows) if r.get("item") and flt(r.get("qty")) > 0]
	bundle = frappe.db.get_value("Product Bundle", {"new_item_code": item_doc.name}, "name")
	if not rows:
		if bundle:
			frappe.delete_doc("Product Bundle", bundle, ignore_permissions=True)
		return
	if cint(item_doc.is_stock_item):
		frappe.throw(_("{0} is kept in stock itself, so it can't have a recipe.").format(item_doc.item_name))
	doc = frappe.get_doc("Product Bundle", bundle) if bundle else frappe.get_doc({"doctype": "Product Bundle", "new_item_code": item_doc.name})
	doc.set(
		"items",
		[
			{
				"item_code": r.get("item"),
				"qty": flt(r.get("qty")),
				"uom": frappe.db.get_value("Item", r.get("item"), "stock_uom"),
				"description": frappe.db.get_value("Item", r.get("item"), "item_name"),
			}
			for r in rows
		],
	)
	doc.disabled = 0
	doc.flags.ignore_permissions = True
	doc.save()


@frappe.whitelist(methods=["POST"])
def set_item_active(item: str, active: int) -> dict:
	_can('menu_items')
	scope = _scope()
	if scope:
		from xpos.api.stopped_items import set_stops

		set_stops(item, [], scope) if cint(active) else set_stops(item, scope)
		return {"ok": True, "branches": scope}
	frappe.db.set_value("Item", item, "disabled", 0 if cint(active) else 1)
	return {"ok": True}


@frappe.whitelist()
def get_modifier_group(name: str) -> dict:
	_can_view()
	doc = frappe.get_doc("Item Modifier Group", name)
	return {
		"name": doc.name,
		"group_name": doc.group_name,
		"min_select": cint(doc.min_select),
		"max_select": cint(doc.max_select),
		"options": [
			{"option_name": o.option_name, "price": flt(o.price), "item": o.item or "", "is_default": cint(o.is_default)} for o in doc.options
		],
		"used_by": frappe.get_all("Item Modifier Group Link", filters={"modifier_group": name, "parenttype": "Item"}, pluck="parent"),
	}


@frappe.whitelist(methods=["POST"])
def save_modifier_group(data) -> dict:
	"""An extras group (Size, Sauces, Remove...) with its choices and their extra price."""
	_can('menu_modifiers')
	data = frappe.parse_json(data) if isinstance(data, str) else frappe._dict(data or {})
	title = (data.get("group_name") or "").strip()
	if not title:
		frappe.throw(_("Write the group's name."))
	options = [o for o in (data.get("options") or []) if (o.get("option_name") or "").strip()]
	if not options:
		frappe.throw(_("Add at least one choice."))
	doc = frappe.get_doc("Item Modifier Group", data.get("name")) if data.get("name") else frappe.new_doc("Item Modifier Group")
	doc.group_name = title
	doc.min_select = max(cint(data.get("min_select")), 0)
	doc.max_select = max(cint(data.get("max_select")), 0)
	doc.set(
		"options",
		[
			{
				"option_name": o["option_name"].strip(),
				"price": flt(o.get("price")),
				"item": o.get("item") or None,
				"is_default": cint(o.get("is_default")),
			}
			for o in options
		],
	)
	doc.flags.ignore_permissions = True
	doc.save()
	return get_modifier_group(doc.name)


@frappe.whitelist(methods=["POST"])
def upload_image(item: str, data_url: str) -> dict:
	"""A picture for the menu item (sent as a data URL, shrunk by the browser first)."""
	import base64

	_can('menu_items')
	if not frappe.db.exists("Item", item):
		frappe.throw(_("Save the item first."))
	if not data_url or "," not in data_url:
		frappe.throw(_("Choose a picture."))
	head, body = data_url.split(",", 1)
	ext = "png" if "png" in head else "webp" if "webp" in head else "jpg"
	content = base64.b64decode(body)
	if len(content) > 3_000_000:
		frappe.throw(_("The picture is too big."))
	f = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{frappe.scrub(item)}-{frappe.generate_hash(length=6)}.{ext}",
			"content": content,
			"is_private": 0,
			"attached_to_doctype": "Item",
			"attached_to_name": item,
		}
	)
	f.flags.ignore_permissions = True
	f.insert()
	frappe.db.set_value("Item", item, "image", f.file_url)
	return {"image": f.file_url}


# ---- Categories (menu groups as the cashier's buttons) -----------------------------------------


@frappe.whitelist()
def get_categories() -> list[dict]:
	"""Every menu group with something to sell: picture, order and whether the cashier sees it."""
	_can_view()
	counts = {}
	for g in frappe.get_all("Item", filters={"disabled": 0, "is_sales_item": 1, "has_variants": 0, "xpos_hide_in_pos": 0}, pluck="item_group"):
		counts[g] = counts.get(g, 0) + 1
	# Plus the menu's own categories still without items (just added).
	empty = frappe.get_all("Item Group", filters={"parent_item_group": _menu_root(), "is_group": 0}, pluck="name")
	system = {"Raw Material", "Sub Assemblies", "Consumable", "Services", "Products"}
	names = set(counts) | {g for g in empty if g not in system}
	rows = frappe.get_all(
		"Item Group", filters={"name": ["in", list(names) or [""]]}, fields=["name", "image", "xpos_pos_order", "xpos_pos_hidden"]
	)
	rows.sort(key=lambda r: (r.xpos_pos_order or 9999, r.name))
	return [
		{"name": r.name, "image": r.image or "", "order": r.xpos_pos_order or 0, "hidden": int(r.xpos_pos_hidden or 0), "items": counts.get(r.name, 0)}
		for r in rows
	]


@frappe.whitelist(methods=["POST"])
def save_categories(rows) -> list[dict]:
	"""The order of the categories (as listed) and which ones the cashier sees."""
	_can("menu_items")
	rows = frappe.parse_json(rows) if isinstance(rows, str) else (rows or [])
	for i, r in enumerate(rows):
		name = r.get("name")
		if not name or not frappe.db.exists("Item Group", name):
			continue
		frappe.db.set_value("Item Group", name, {"xpos_pos_order": i + 1, "xpos_pos_hidden": 1 if cint(r.get("hidden")) else 0})
	return get_categories()


@frappe.whitelist(methods=["POST"])
def upload_category_image(group: str, data_url: str) -> dict:
	"""A picture for a category button (sent as a data URL, shrunk by the browser first)."""
	import base64

	_can("menu_items")
	if not frappe.db.exists("Item Group", group):
		frappe.throw(_("Choose the category."))
	if not data_url or "," not in data_url:
		frappe.throw(_("Choose a picture."))
	head, body = data_url.split(",", 1)
	ext = "png" if "png" in head else "webp" if "webp" in head else "jpg"
	content = base64.b64decode(body)
	if len(content) > 3_000_000:
		frappe.throw(_("The picture is too big."))
	f = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"group-{frappe.generate_hash(length=8)}.{ext}",
			"content": content,
			"is_private": 0,
			"attached_to_doctype": "Item Group",
			"attached_to_name": group,
		}
	)
	f.flags.ignore_permissions = True
	f.insert()
	frappe.db.set_value("Item Group", group, "image", f.file_url)  # modified: the tills pull it
	return {"image": f.file_url}


@frappe.whitelist(methods=["POST"])
def add_category(name: str) -> list[dict]:
	"""A new category (button on the cashier); items are put in it from Menu items."""
	_can("menu_items")
	name = (name or "").strip()
	if frappe.db.exists("Item Group", name):
		frappe.throw(_("There is already a category called {0}.").format(name))
	_group(name)
	return get_categories()


@frappe.whitelist(methods=["POST"])
def rename_category(name: str, new_name: str) -> list[dict]:
	_can("menu_items")
	new_name = (new_name or "").strip()
	if not new_name or not frappe.db.exists("Item Group", name):
		frappe.throw(_("Choose the category."))
	if new_name != name:
		if frappe.db.exists("Item Group", new_name):
			frappe.throw(_("There is already a category called {0}.").format(new_name))
		frappe.rename_doc("Item Group", name, new_name, force=True)
		frappe.db.set_value("Item Group", new_name, "item_group_name", new_name)  # modified: the tills pull it
	return get_categories()


@frappe.whitelist(methods=["POST"])
def delete_category(name: str, move_to: str | None = None) -> list[dict]:
	"""Remove a category: its items move to another one first."""
	_can("menu_items")
	if not frappe.db.exists("Item Group", name):
		frappe.throw(_("Choose the category."))
	items = frappe.get_all("Item", filters={"item_group": name}, pluck="name")
	if items:
		if not move_to or move_to == name or not frappe.db.exists("Item Group", move_to):
			frappe.throw(_("Choose the category its items move to."))
		for item in items:
			frappe.db.set_value("Item", item, "item_group", move_to)  # modified: the tills pull it
	# Kitchen sections that took this category take the new one.
	for row in frappe.get_all("Kitchen Station Item Group", filters={"item_group": name}, fields=["name", "parent"]):
		if move_to and not frappe.db.exists("Kitchen Station Item Group", {"parent": row.parent, "item_group": move_to}):
			frappe.db.set_value("Kitchen Station Item Group", row.name, "item_group", move_to)
		else:
			frappe.db.delete("Kitchen Station Item Group", {"name": row.name})
	frappe.delete_doc("Item Group", name, ignore_permissions=True, force=True)
	return get_categories()
