"""The customer's delivery address as one line on the Customer itself (xpos_delivery_address), so
it travels to every cashier computer with the customer list and works without internet."""

import frappe
from frappe import _


def address_text(address: str | None) -> str:
	if not address:
		return ""
	if not frappe.db.exists("Address", address):
		return ""
	from xpos.api.customer_addresses import address_text as text_of

	return text_of(frappe.get_doc("Address", address))


def customer_address(customer: str) -> str:
	address = frappe.db.get_value("Customer", customer, "customer_primary_address")
	if not address:
		address = frappe.db.get_value(
			"Dynamic Link", {"link_doctype": "Customer", "link_name": customer, "parenttype": "Address"}, "parent"
		)
	return address_text(address)


def refresh(customer: str) -> None:
	if not customer or not frappe.get_meta("Customer").has_field("xpos_delivery_address"):
		return
	text = customer_address(customer)[:500]
	if (frappe.db.get_value("Customer", customer, "xpos_delivery_address") or "") != text:
		# A change to "modified" sends it to the tills with the next customer sync.
		frappe.db.set_value("Customer", customer, "xpos_delivery_address", text or None)


def on_address_change(doc, method=None):
	"""Address saved: the customers it belongs to get the new line."""
	for link in doc.get("links") or []:
		if link.link_doctype == "Customer" and link.link_name:
			refresh(link.link_name)


def backfill() -> None:
	"""Once: fill the line for customers that already have an address."""
	if not frappe.get_meta("Customer").has_field("xpos_delivery_address"):
		return
	names = frappe.get_all(
		"Dynamic Link",
		filters={"link_doctype": "Customer", "parenttype": "Address"},
		pluck="link_name",
		distinct=True,
	)
	for name in names:
		if not frappe.db.get_value("Customer", name, "xpos_delivery_address"):
			try:
				refresh(name)
			except Exception:
				frappe.log_error(title="XPOS: customer address line")


def _leaf(doctype: str, preferred: str | None) -> str | None:
	"""The default group if it can hold customers, else the first one that can."""
	if preferred and not frappe.db.get_value(doctype, preferred, "is_group"):
		return preferred
	return frappe.db.get_value(doctype, {"is_group": 0}, "name", order_by="lft asc") or preferred


@frappe.whitelist(methods=["POST"])
def create_from_till(local_id: str, customer_name: str, mobile_no: str = "", address: str = "") -> dict:
	"""A customer a cashier computer added without internet. Safe to send twice: the same local id
	returns the same customer. A phone that already belongs to a customer links to that one."""
	from xpos.api.delivery import _save_contact

	# The till's own key uploads it (an approved desktop: checked by the key guard).
	from xpos.xpos_restaurant.device_key import DEVICE_ROLE

	if (
		not frappe.has_permission("Customer", "create")
		and not frappe.has_permission("POS Invoice", "create")
		and DEVICE_ROLE not in frappe.get_roles()
	):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	local_id = (local_id or "").strip()[:140]
	customer_name = (customer_name or "").strip()[:140]
	if not local_id or not customer_name:
		frappe.throw(_("Customer name is required"))
	name = frappe.db.get_value("Customer", {"xpos_local_id": local_id}, "name")
	mobile_no = (mobile_no or "").strip()[:40]
	if not name and mobile_no:
		name = frappe.db.get_value("Customer", {"mobile_no": mobile_no, "disabled": 0}, "name")
	if not name:
		doc = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": customer_name,
				"customer_type": "Individual",
				"customer_group": _leaf("Customer Group", frappe.db.get_single_value("Selling Settings", "customer_group")),
				"territory": _leaf("Territory", frappe.db.get_single_value("Selling Settings", "territory")),
				"mobile_no": mobile_no or None,
				"xpos_local_id": local_id,
			}
		)
		doc.insert(ignore_permissions=True)
		name = doc.name
	if mobile_no or address:
		_save_contact(name, mobile_no, (address or "").strip())
	refresh(name)
	return {"name": name, "customer_name": frappe.db.get_value("Customer", name, "customer_name")}
