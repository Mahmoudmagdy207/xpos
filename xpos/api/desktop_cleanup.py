# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""Cleaning old sales off a desktop till: the server says which are safely stored and old enough,
by its own date (never the computer's clock)."""

import frappe
from frappe.utils import add_months, cint, getdate, nowdate


@frappe.whitelist(methods=["POST"])
def confirm_old_invoices(names, months: int = 6) -> dict:
	"""Of these invoice names, the ones the server has (submitted) dated before today minus
	``months`` by the server's calendar."""
	names = frappe.parse_json(names) if isinstance(names, str) else (names or [])
	names = [str(n) for n in names if n][:20000]
	months = max(3, cint(months) or 6)
	today = getdate(nowdate())
	cutoff = add_months(today, -months)
	old: list[str] = []
	for dt in ("Sales Invoice", "POS Invoice"):
		if not frappe.db.exists("DocType", dt):
			continue
		for i in range(0, len(names), 500):
			chunk = names[i : i + 500]
			old += frappe.get_all(
				dt,
				filters={"name": ["in", chunk], "docstatus": 1, "posting_date": ["<", cutoff]},
				pluck="name",
				ignore_permissions=True,
			)
	return {"today": str(today), "cutoff": str(cutoff), "old": old}
