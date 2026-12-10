# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class DrawerCount(Document):
	"""A spot check of the cash drawer while the shift stays open (see xpos.api.restaurant.count_drawer)."""
