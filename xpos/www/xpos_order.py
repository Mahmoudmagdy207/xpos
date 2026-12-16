# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Public menu page customers order from (linked from WhatsApp)."""

import frappe

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.no_breadcrumbs = True
	context.token = frappe.form_dict.get("t") or ""
	# A signed-in visitor (staff testing) needs the CSRF token, or POSTs are refused.
	context.csrf_token = frappe.sessions.get_csrf_token() if frappe.session.user != "Guest" else ""
	return context
