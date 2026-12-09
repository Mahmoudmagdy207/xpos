# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class KitchenStation(Document):
	def validate(self):
		if self.copies is not None and self.copies < 1:
			self.copies = 1
		if self.is_default and not self.disabled:
			others = frappe.get_all(
				"Kitchen Station",
				filters={"is_default": 1, "name": ("!=", self.name), "company": self.company or ""},
				pluck="name",
			)
			for name in others:
				frappe.db.set_value("Kitchen Station", name, "is_default", 0)
			if others:
				frappe.msgprint(_("{0} is no longer the default station.").format(", ".join(others)))
