# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_url

WEBHOOK_METHOD = "xpos.api.whatsapp.webhook"


class XPOSWhatsAppSettings(Document):
	@property
	def webhook_url(self):
		return get_url(f"/api/method/{WEBHOOK_METHOD}")

	def validate(self):
		if not self.enabled:
			return
		if not self.pos_profile:
			frappe.throw(_("Choose the POS Profile that receives the orders"))
		user = self.order_user or "Administrator"
		from xpos.api.profiles import user_may_use_profile

		if not user_may_use_profile(self.pos_profile, user):
			frappe.throw(_("User {0} is not allowed to use POS Profile {1}").format(user, self.pos_profile))
