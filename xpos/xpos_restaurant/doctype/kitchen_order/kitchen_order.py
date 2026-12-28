# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, now_datetime, nowdate

STATUS_TIMESTAMPS = {"Preparing": "started_at", "Ready": "ready_at", "Served": "served_at"}


class KitchenOrder(Document):
	def before_insert(self):
		if not self.ticket_no:
			self.ticket_no = next_ticket_no(self.company)

	def validate(self):
		self.items = [row for row in self.items if row.qty]
		for row in self.items:
			if row.item_code and not row.item_name:
				row.item_name = frappe.db.get_value("Item", row.item_code, "item_name") or row.item_code
		self.is_cancellation = 1 if self.items and all((row.qty or 0) < 0 for row in self.items) else 0

	def on_update(self):
		field = STATUS_TIMESTAMPS.get(self.status)
		if field and not self.get(field):
			self.db_set(field, now_datetime(), update_modified=False)
		# Ready: the customer may be told on WhatsApp (pickup orders; the branch decides).
		if self.status == "Ready" and self.has_value_changed("status"):
			frappe.enqueue(
				"xpos.api.whatsapp.notify_ready",
				kitchen_order=self.name,
				enqueue_after_commit=True,
				queue="short",
			)


def next_ticket_no(company: str | None) -> int:
	"""Running ticket number that restarts every day, per company (what the kitchen calls out)."""
	today = getdate(nowdate())
	last = frappe.db.sql(
		"""select max(ticket_no) from `tabKitchen Order`
		where ifnull(company, '') = %s and date(creation) = %s""",
		(company or "", today),
	)
	return int((last and last[0][0]) or 0) + 1
