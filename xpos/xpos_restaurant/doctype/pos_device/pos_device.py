# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class POSDevice(Document):
	"""A till (browser or tablet) a manager has allowed to open the POS. See xpos.xpos_restaurant.devices."""

	def validate(self):
		if self.has_value_changed("status") and self.status == "Approved" and not self.approved_by:
			self.approved_by = frappe.session.user
			self.approved_at = frappe.utils.now_datetime()

	def on_update(self):
		frappe.cache.delete_value(f"xpos_device:{self.device_id}")
