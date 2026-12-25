"""Dine-in service charge and tax, per branch (each one on or off, the owner sets the rate).

* Service: a percentage of the food of a dine-in order, its own line on the invoice. A cashier with
  the Jobs power "Remove the service charge" (or with the approval of someone who has it) can take
  it off an order; that is recorded (Reports > Discounts).
* Tax: a percentage of the food only (not the service, not the delivery fee).
Both are invoice tax lines "On Net Total", added on the server from the branch's settings, so the
cashier (also without internet) and the server count the same.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

SERVICE_ACCOUNT = "خدمة الصالة"
TAX_ACCOUNT = "ضريبة القيمة المضافة"
SERVICE_LABEL = "Service"
TAX_LABEL = "Tax"
PART = "service_remove"


def _branch_of(pos_profile: str | None) -> str | None:
	return frappe.db.get_value("POS Profile", pos_profile, "xpos_branch") if pos_profile else None


def branch_charges(branch: str | None) -> dict:
	meta = frappe.get_meta("Branch")
	if not branch or not meta.has_field("xpos_service_enabled"):
		return {"service_enabled": 0, "service_rate": 0, "tax_enabled": 0, "tax_rate": 0}
	v = frappe.db.get_value("Branch", branch, ["xpos_service_enabled", "xpos_service_rate", "xpos_tax_enabled", "xpos_tax_rate"], as_dict=True) or {}
	return {
		"service_enabled": cint(v.get("xpos_service_enabled")),
		"service_rate": flt(v.get("xpos_service_rate")),
		"tax_enabled": cint(v.get("xpos_tax_enabled")),
		"tax_rate": flt(v.get("xpos_tax_rate")),
	}


@frappe.whitelist()
def get_charges(pos_profile: str) -> dict:
	"""For the cashier (kept on the computer for use without internet)."""
	from xpos.api.profiles import user_may_use_profile

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	c = branch_charges(_branch_of(pos_profile))
	c["service_label"] = _(SERVICE_LABEL)
	c["tax_label"] = _(TAX_LABEL)
	return c


@frappe.whitelist()
def get_branch_charges() -> dict:
	from xpos.xpos_restaurant.owner import is_owner

	branches = frappe.get_all("Branch", pluck="name", order_by="name")
	return {"branches": [{"branch": b, **branch_charges(b)} for b in branches], "can_edit": bool(is_owner())}


@frappe.whitelist(methods=["POST"])
def save_branch_charges(branch: str, data) -> dict:
	from xpos.xpos_restaurant.owner import is_owner

	if not is_owner():
		frappe.throw(_("Only the owner sets the service charge and the tax."), frappe.PermissionError)
	d = frappe.parse_json(data) if isinstance(data, str) else data
	if not frappe.db.exists("Branch", branch):
		frappe.throw(_("Branch not found."))
	frappe.db.set_value(
		"Branch",
		branch,
		{
			"xpos_service_enabled": 1 if cint(d.get("service_enabled")) else 0,
			"xpos_service_rate": max(min(flt(d.get("service_rate")), 100), 0),
			"xpos_tax_enabled": 1 if cint(d.get("tax_enabled")) else 0,
			"xpos_tax_rate": max(min(flt(d.get("tax_rate")), 100), 0),
		},
	)
	return get_branch_charges()


def _account(company: str, name: str, root: str) -> str:
	abbr = frappe.get_cached_value("Company", company, "abbr")
	full = f"{name} - {abbr}"
	if frappe.db.exists("Account", full):
		return full
	if root == "Income":
		parent = frappe.db.get_value("Account", {"company": company, "root_type": "Income", "is_group": 1, "account_name": ["like", "%Direct Income%"]}, "name") or frappe.db.get_value(
			"Account", {"company": company, "root_type": "Income", "is_group": 1}, "name"
		)
		extra = {"root_type": "Income", "account_type": "Income Account"}
	else:
		parent = frappe.db.get_value("Account", {"company": company, "is_group": 1, "account_type": "Tax"}, "name") or frappe.db.get_value(
			"Account", {"company": company, "root_type": "Liability", "is_group": 1, "account_name": ["like", "%Duties and Taxes%"]}, "name"
		) or frappe.db.get_value("Account", {"company": company, "root_type": "Liability", "is_group": 1}, "name")
		extra = {"root_type": "Liability", "account_type": "Tax"}
	frappe.get_doc({"doctype": "Account", "account_name": name, "company": company, "parent_account": parent, "is_group": 0, **extra}).insert(ignore_permissions=True)
	return full


def apply(doc, method=None) -> None:
	"""before_validate of a POS sale: the branch's service / tax lines, from its settings."""
	if not doc.get("pos_profile") or doc.get("is_return") or doc.get("is_consolidated"):
		return
	c = branch_charges(_branch_of(doc.pos_profile))
	company = doc.company
	ours = set()
	if c["service_enabled"] or c["tax_enabled"] or doc.get("taxes"):
		abbr = frappe.get_cached_value("Company", company, "abbr")
		ours = {f"{SERVICE_ACCOUNT} - {abbr}", f"{TAX_ACCOUNT} - {abbr}"}
	for row in list(doc.get("taxes") or []):
		if row.account_head in ours and row.charge_type == "On Net Total":
			doc.remove(row)
	if not (c["service_enabled"] or c["tax_enabled"]):
		return
	cost_center = frappe.db.get_value("POS Profile", doc.pos_profile, "cost_center") or frappe.get_cached_value("Company", company, "cost_center")
	if c["tax_enabled"] and c["tax_rate"]:
		doc.append(
			"taxes",
			{"charge_type": "On Net Total", "account_head": _account(company, TAX_ACCOUNT, "Liability"), "description": f"{_(TAX_LABEL)} {c['tax_rate']:g}%", "rate": c["tax_rate"], "cost_center": cost_center, "included_in_print_rate": 0},
		)
	dine_in = doc.get("xpos_order_type") == "Dine In"
	if c["service_enabled"] and c["service_rate"] and dine_in and not cint(doc.get("xpos_service_removed")):
		doc.append(
			"taxes",
			{
				"charge_type": "On Net Total",
				"account_head": _account(company, SERVICE_ACCOUNT, "Income"),
				"description": f"{_(SERVICE_LABEL)} {c['service_rate']:g}%",
				"rate": c["service_rate"],
				"cost_center": cost_center,
				"included_in_print_rate": 0,
			},
		)


def apply_fields(invoice_doc, data: dict) -> None:
	"""The cashier took the service off (who allowed it, why, when)."""
	if not invoice_doc.meta.has_field("xpos_service_removed"):
		return
	removed = 1 if cint(data.get("xpos_service_removed")) else 0
	invoice_doc.xpos_service_removed = removed
	if removed and data.get("xpos_service_removed_by") and frappe.db.exists("User", data.get("xpos_service_removed_by")):
		invoice_doc.xpos_service_removed_by = data.get("xpos_service_removed_by")
		invoice_doc.xpos_service_reason = str(data.get("xpos_service_reason") or "")[:300]
	elif not removed:
		invoice_doc.xpos_service_removed_by = None


def log_removed(doc, method=None) -> None:
	"""When the sale is paid: the service taken off is recorded for the owner."""
	try:
		if not cint(doc.get("xpos_service_removed")) or doc.get("is_return"):
			return
		c = branch_charges(_branch_of(doc.pos_profile))
		if not c["service_enabled"] or doc.get("xpos_order_type") != "Dine In":
			return
		from xpos.api.active_orders import may_approve
		from xpos.api.cashier_invoices import _log
		from xpos.xpos_restaurant.cashier_rules import actor

		approver = doc.get("xpos_service_removed_by") or ""
		amount = round(flt(doc.net_total) * c["service_rate"] / 100, 2)
		details = f"{_('Service removed')}: {amount:g} ({c['service_rate']:g}%) — {_('Total')}: {flt(doc.grand_total):g}"
		if doc.get("xpos_service_reason"):
			details = f"{doc.xpos_service_reason} — {details}"
		if not approver or not may_approve(approver, PART):
			details += " — " + _("the approver does not have the power")
		_log("Service removed", actor(), doc.pos_profile, doc.name, manager=approver or None, at=now_datetime(), details=details)
	except Exception:
		frappe.log_error(title="XPOS: service removed record")
