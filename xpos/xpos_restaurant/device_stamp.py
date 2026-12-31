# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Which cashier computer a sale came from (BR04-POS02...): the device of its shift, written on the
invoice itself so lists, reports and the receipt can show it."""

import frappe


def stamp(doc, method=None) -> None:
	"""Sales Invoice before_validate: the device of the shift it is paid in (drafts follow the shift)."""
	if doc.docstatus != 0 or not doc.meta.has_field("xpos_device"):
		return
	shift = doc.get("pos_opening_shift")
	if not shift:
		return
	device = frappe.db.get_value("POS Opening Shift", shift, "xpos_device") if frappe.get_meta("POS Opening Shift").has_field("xpos_device") else None
	if device:
		doc.xpos_device = device


def backfill() -> None:
	"""after_migrate: older invoices get the device of their shift (once; only empty ones)."""
	if not frappe.get_meta("Sales Invoice").has_field("xpos_device") or not frappe.get_meta("POS Opening Shift").has_field("xpos_device"):
		return
	if not frappe.get_meta("Sales Invoice").has_field("pos_opening_shift"):
		return
	frappe.db.sql(
		"""
		UPDATE `tabSales Invoice` si
		JOIN `tabPOS Opening Shift` os ON os.name = si.pos_opening_shift
		SET si.xpos_device = os.xpos_device
		WHERE IFNULL(si.xpos_device, '') = '' AND IFNULL(os.xpos_device, '') != ''
		"""
	)
	frappe.db.commit()
