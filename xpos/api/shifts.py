# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

import json
from collections import defaultdict
from contextlib import suppress

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime, nowdate, to_timedelta

from xpos.api.exchange import change_leg_table_exists, payment_tender_fields_exist
from xpos.api.profile_rules import is_blind_closing
from xpos.api.profiles import user_may_use_profile
from xpos.api.utilities import can_close_shift, get_invoice_type, is_pos_cashier
from xpos.utils import row_value
from xpos.x_pos.gift_cards import gift_card_config, gift_card_mode

CLOSING_INVOICE_FIELDS = [
	"name",
	"posting_date",
	"currency",
	"grand_total",
	"net_total",
	"total_taxes_and_charges",
	"change_amount",
	"customer",
	"is_return",
]

SUMMARY_INVOICE_FIELDS = [
	"name",
	"currency",
	"grand_total",
	"net_total",
	"paid_amount",
	"change_amount",
	"is_return",
	"customer",
	"customer_name",
]

MAX_COUNTED_AMOUNT = 999_999_999_999


def counted_amount(value, mode_of_payment) -> float:
	"""A till count, refused with a message instead of a database error when it cannot be stored."""
	amount = flt(value)
	if amount < 0 or amount > MAX_COUNTED_AMOUNT:
		frappe.throw(_("The amount for {0} is out of range.").format(mode_of_payment))
	return amount


def resolve_cash_mode_of_payment(pos_profile: str | None) -> str:
	"""The mode of payment whose drawer change is physically handed back out of."""
	if pos_profile:
		return frappe.db.get_value("POS Profile", pos_profile, "cash_mode_of_payment") or "Cash"
	return "Cash"


def resolve_legacy_change(payments: list, change: float, invoice_currency: str, cash_mode: str) -> tuple:
	"""Work out where a leg-less invoice's change came from, as ``(mode, currency, amount)``."""
	rows = [row for row in payments if row_value(row, "mode_of_payment")]
	row = next(
		(candidate for candidate in rows if row_value(candidate, "mode_of_payment") == cash_mode),
		rows[0] if len(rows) == 1 else None,
	)
	if row is None:
		return cash_mode, invoice_currency, change

	mode = row_value(row, "mode_of_payment")
	currency = row_value(row, "pos_tender_currency")
	native = flt(row_value(row, "pos_tender_amount", 0))
	base = flt(row_value(row, "amount", 0))
	if currency and currency != invoice_currency and native and base:
		return mode, currency, change * native / base

	return mode, invoice_currency, change


def get_shift_payment_totals(
	doctype: str, invoices: list, cash_mode_of_payment: str | None = None
) -> dict[str, dict]:
	"""Return ``{mode_of_payment: {"amount": float, "currency": str}}`` for a shift.

	Amounts are net of change given and denominated in each mode's own tender currency, so a USD
	mode reports dollars and an LBP mode reports pounds. That is what the drawer physically holds
	and what the cashier counts; one blended company-currency figure cannot be counted.

	Fetches every invoice's payment and change rows in one query each rather than one query per
	invoice, so the cost is flat in the number of invoices in the shift.
	"""
	names = [row_value(invoice, "name") for invoice in invoices]
	names = [name for name in names if name]
	if not names:
		return {}

	payment_fields = ["parent", "mode_of_payment", "amount"]
	if payment_tender_fields_exist():
		payment_fields += ["pos_tender_currency", "pos_tender_amount"]

	payments_by_invoice = defaultdict(list)
	for row in frappe.get_all(
		"Sales Invoice Payment",
		filters={"parent": ["in", names], "parenttype": doctype},
		fields=payment_fields,
	):
		payments_by_invoice[row_value(row, "parent")].append(row)

	change_legs_by_invoice = defaultdict(list)
	if change_leg_table_exists():
		for row in frappe.get_all(
			"POS Change Leg",
			filters={"parent": ["in", names], "parenttype": doctype, "parentfield": "pos_change_legs"},
			fields=["parent", "mode_of_payment", "currency", "amount"],
		):
			change_legs_by_invoice[row_value(row, "parent")].append(row)

	totals: dict[str, dict] = {}

	def collect(mode, currency, amount):
		if not mode:
			return
		entry = totals.setdefault(mode, {"amount": 0.0, "currency": currency or ""})
		if currency and not entry["currency"]:
			entry["currency"] = currency
		entry["amount"] += flt(amount)

	for invoice in invoices:
		name = row_value(invoice, "name")
		invoice_currency = row_value(invoice, "currency") or ""
		payments = payments_by_invoice.get(name, [])

		for payment in payments:
			tender_currency = row_value(payment, "pos_tender_currency")
			if tender_currency:
				collect(
					row_value(payment, "mode_of_payment"),
					tender_currency,
					row_value(payment, "pos_tender_amount", 0),
				)
			else:
				collect(
					row_value(payment, "mode_of_payment"),
					invoice_currency,
					row_value(payment, "amount", 0),
				)

		# Change is handed back out of the drawer, so it never counts as collected.
		legs = change_legs_by_invoice.get(name, [])
		if legs:
			for leg in legs:
				collect(
					row_value(leg, "mode_of_payment"),
					row_value(leg, "currency") or invoice_currency,
					-flt(row_value(leg, "amount", 0)),
				)
			continue

		change = flt(row_value(invoice, "change_amount", 0))
		if change > 0:
			mode, currency, amount = resolve_legacy_change(
				payments, change, invoice_currency, cash_mode_of_payment or "Cash"
			)
			collect(mode, currency, -amount)

	return totals


def get_shift_expected_amounts(opening, doctype: str, invoices: list) -> dict[str, dict]:
	"""Return the expected closing amount per mode of payment, computed server-side.

	Expected = opening float + payments collected - cash taken out of the drawer by submitted
	POS Cash Movements, each in that mode's own tender currency. The opening float is already
	recorded per mode, so once "Cash USD" is its own mode every figure here is natively
	per-currency. This must never be taken from the client: it is the figure the counted cash is
	reconciled against.
	"""
	expected: dict[str, dict] = {}

	def collect(mode, currency, amount):
		if not mode:
			return
		entry = expected.setdefault(mode, {"amount": 0.0, "currency": currency or ""})
		if currency and not entry["currency"]:
			entry["currency"] = currency
		entry["amount"] += flt(amount)

	for detail in opening.balance_details:
		collect(detail.mode_of_payment, row_value(detail, "currency"), flt(detail.amount))

	cash_mode = resolve_cash_mode_of_payment(opening.pos_profile)

	for mode, row in get_shift_payment_totals(doctype, invoices, cash_mode).items():
		collect(mode, row.get("currency"), row.get("amount"))

	movement_total = sum(
		flt(row_value(row, "amount", 0))
		for row in frappe.get_all(
			"POS Cash Movement",
			filters={"pos_opening_shift": opening.name, "docstatus": 1},
			fields=["amount"],
		)
	)
	if movement_total:
		collect(cash_mode, None, -movement_total)

	return expected


def _get_open_shift_rows(user: str):
	return frappe.db.get_all(
		"POS Opening Shift",
		filters={
			"user": user,
			"docstatus": 1,
			"status": "Open",
		},
		or_filters=[
			{"pos_closing_shift": ["is", "not set"]},
			{"pos_closing_shift": ""},
		],
		fields=["name", "pos_profile", "company"],
		order_by="period_start_date desc",
		limit=1,
	)


@frappe.whitelist()
def get_opening_data():
	"""Get data needed for the shift opening dialog.

	Returns POS profiles, companies, and payment methods for the current user.
	"""
	data = {}

	pos_profiles = frappe.db.sql(
		"""
		SELECT DISTINCT p.name, p.company, p.currency, p.warehouse
		FROM `tabPOS Profile` p
		INNER JOIN `tabPOS Profile User` u ON u.parent = p.name
		WHERE p.disabled = 0 AND u.user = %(user)s
		ORDER BY p.name
		""",
		{"user": frappe.session.user},
		as_dict=True,
	)

	data["pos_profiles"] = pos_profiles

	companies = []
	seen = set()
	for profile in pos_profiles:
		company = row_value(profile, "company")
		if company and company not in seen:
			companies.append({"name": company})
			seen.add(company)
	data["companies"] = companies

	profile_names = [row_value(p, "name") for p in pos_profiles if row_value(p, "name")]
	if profile_names:
		payment_methods = frappe.get_list(
			"POS Payment Method",
			filters={"parent": ["in", profile_names]},
			fields=["parent", "mode_of_payment", "default"],
			limit_page_length=0,
			order_by="parent",
			ignore_permissions=True,
		)
		data["payment_methods"] = payment_methods
	else:
		data["payment_methods"] = []

	return data


@frappe.whitelist()
def open_shift(pos_profile: str, company: str, balance_details: str | list[dict] | None = None):
	"""Create and submit a POS Opening Shift."""

	balance_details = json.loads(balance_details) if isinstance(balance_details, str) else balance_details

	new_shift = frappe.get_doc(
		{
			"doctype": "POS Opening Shift",
			"period_start_date": now_datetime(),
			"posting_date": nowdate(),
			"user": frappe.session.user,
			"pos_profile": pos_profile,
			"company": company,
			"docstatus": 1,
		}
	)

	for detail in balance_details or []:
		new_shift.append(
			"balance_details",
			{
				"mode_of_payment": detail.get("mode_of_payment"),
				"amount": counted_amount(detail.get("opening_amount"), detail.get("mode_of_payment")),
			},
		)

	new_shift.insert(ignore_permissions=True)

	data = {
		"pos_opening_shift": new_shift.as_dict(),
	}
	_enrich_shift_data(data, pos_profile)

	return data


@frappe.whitelist()
def check_open_shift(user: str | None = None):
	"""Check if the current user has an open POS shift."""

	user = user or frappe.session.user

	open_shifts = _get_open_shift_rows(user)

	if not open_shifts:
		return None

	shift = open_shifts[0]
	shift_name = row_value(shift, "name")
	pos_profile = row_value(shift, "pos_profile")
	data = {
		"pos_opening_shift": frappe.get_doc("POS Opening Shift", shift_name).as_dict(),
	}
	_enrich_shift_data(data, pos_profile)

	return data


def get_shift_invoices(opening, doctype: str, fields: list[str]) -> list:
	"""Return the submitted POS invoices of ``opening`` that no closing has consumed yet.

	Invoices belong to a shift through their ``pos_opening_shift`` link. Only a shift with no
	linked invoice falls back to legacy invoices that were never linked to any shift.
	"""
	filters = {
		"pos_opening_shift": opening.name,
		"docstatus": 1,
		"is_pos": 1,
	}
	if doctype == "POS Invoice":
		filters["consolidated_invoice"] = ["in", ["", None]]

	invoices = frappe.get_all(doctype, filters=filters, fields=fields)
	return invoices or get_unlinked_shift_invoices(opening, doctype, fields)


def get_unlinked_shift_invoices(opening, doctype: str, fields: list[str]) -> list:
	"""Legacy fallback: the cashier's invoices without a shift link, posted while the shift was open.

	An invoice linked to another shift is never picked up, and neither is one a closing shift
	already consumed. ``pos_closing_entry`` only exists on Sales Invoice, so it is filtered on
	only where the column is there; the closing shift's own transaction rows cover POS Invoice.
	"""
	filters = {
		"pos_opening_shift": ["is", "not set"],
		"pos_profile": opening.pos_profile,
		"company": opening.company,
		"owner": opening.user,
		"posting_date": [">=", getdate(opening.period_start_date)],
		"docstatus": 1,
		"is_pos": 1,
	}
	if frappe.db.has_column(doctype, "pos_closing_entry"):
		filters["pos_closing_entry"] = ["is", "not set"]
	if doctype == "POS Invoice":
		filters["consolidated_invoice"] = ["in", ["", None]]

	query_fields = list(dict.fromkeys([*fields, "posting_date", "posting_time"]))
	candidates = frappe.get_all(doctype, filters=filters, fields=query_fields)
	if not candidates:
		return []

	link_field = "pos_invoice" if doctype == "POS Invoice" else "sales_invoice"
	closed = set(
		frappe.get_all(
			"Sales Invoice Reference",
			filters={
				"parenttype": "POS Closing Shift",
				"docstatus": 1,
				link_field: ["in", [row_value(row, "name") for row in candidates]],
			},
			pluck=link_field,
		)
	)

	period_start = get_datetime(opening.period_start_date)
	period_end = get_shift_period_end(opening)

	invoices = []
	for row in candidates:
		if row_value(row, "name") in closed:
			continue
		posted_at = get_datetime(row_value(row, "posting_date")) + to_timedelta(
			row_value(row, "posting_time") or "00:00:00"
		)
		if not period_start <= posted_at <= period_end:
			continue
		for extra in ("posting_date", "posting_time"):
			if extra not in fields:
				row.pop(extra, None)
		invoices.append(row)

	return invoices


def get_shift_period_end(opening):
	"""When ``opening`` stopped taking sales: its closing time, or now while it is still open."""
	closing_shift = opening.get("pos_closing_shift")
	if closing_shift:
		period_end = frappe.db.get_value("POS Closing Shift", closing_shift, "period_end_date")
		if period_end:
			return get_datetime(period_end)
	return now_datetime()


@frappe.whitelist()
def close_shift(opening_shift: str, closing_details: str | list[dict] | None):
	"""Create a POS Closing Shift and close the opening shift.

	- Aggregates invoices by POS opening shift reference
	- Tax summary per shift
	- Payment reconciliation with expected vs actual amounts
	"""
	opening = frappe.get_doc("POS Opening Shift", opening_shift)
	own = opening.user == frappe.session.user
	if not (own or user_may_use_profile(opening.pos_profile)) or not can_close_shift(pos_profile=opening.pos_profile):
		frappe.throw(_("Only a Supervisor can close a shift."), frappe.PermissionError)

	from xpos.api.delivery import assert_no_active_orders, assert_no_out_orders

	if not frappe.flags.get("xpos_force_close"):
		assert_no_out_orders(opening.pos_profile, opening.user)
		# A closing made offline and sent later already happened: it is not refused for this.
		if not frappe.flags.get("xpos_deferred_close"):
			assert_no_active_orders(opening.pos_profile, opening.user)
			from xpos.api.staff_meals import assert_no_sent_meals

			assert_no_sent_meals(opening.user, opening.pos_profile)

	closing_details = json.loads(closing_details) if isinstance(closing_details, str) else closing_details
	doctype = get_invoice_type()

	invoices = get_shift_invoices(opening, doctype, CLOSING_INVOICE_FIELDS)

	grand_total = sum(flt(row_value(inv, "grand_total", 0)) for inv in invoices)
	net_total = sum(flt(row_value(inv, "net_total", 0)) for inv in invoices)
	total_qty = len(invoices)

	returns_count = sum(1 for inv in invoices if inv.get("is_return"))

	closing_shift = frappe.get_doc(
		{
			"doctype": "POS Closing Shift",
			"period_start_date": opening.period_start_date,
			"period_end_date": now_datetime(),
			"posting_date": nowdate(),
			"posting_time": now_datetime().strftime("%H:%M:%S"),
			"pos_profile": opening.pos_profile,
			"user": frappe.session.user,
			"company": opening.company,
			"pos_opening_shift": opening.name,
			"grand_total": grand_total,
			"net_total": net_total,
			"total_quantity": total_qty,
		}
	)

	if closing_details:
		expected_amounts = get_shift_expected_amounts(opening, doctype, invoices)
		opening_amounts = {detail.mode_of_payment: flt(detail.amount) for detail in opening.balance_details}
		gift_mode = gift_card_mode(opening.company)

		for detail in closing_details:
			mode_of_payment = detail.get("mode_of_payment")
			closing_amount = counted_amount(detail.get("closing_amount"), mode_of_payment)
			server_row = expected_amounts.get(mode_of_payment) or {}
			expected_amount = flt(server_row.get("amount", 0))
			if mode_of_payment == gift_mode:
				# Redeemed gift cards are not counted in the till (also under blind closing).
				closing_amount = expected_amount

			closing_shift.append(
				"payment_reconciliation",
				{
					"mode_of_payment": mode_of_payment,
					"currency": server_row.get("currency") or None,
					"opening_amount": flt(opening_amounts.get(mode_of_payment, 0)),
					"expected_amount": expected_amount,
					"closing_amount": closing_amount,
					"difference": closing_amount - expected_amount,
				},
			)

	tax_summary = _get_shift_tax_summary(invoices, doctype)
	for tax in tax_summary:
		with suppress(AttributeError):
			closing_shift.append(
				"taxes",
				{
					"account_head": tax.get("account_head"),
					"rate": flt(tax.get("rate")),
					"amount": flt(tax.get("amount")),
				},
			)

	invoice_link_field = "pos_invoice" if doctype == "POS Invoice" else "sales_invoice"
	for inv in invoices:
		row = {
			invoice_link_field: row_value(inv, "name"),
			"posting_date": row_value(inv, "posting_date"),
			"customer": row_value(inv, "customer"),
			"grand_total": row_value(inv, "grand_total", 0),
		}
		closing_shift.append("pos_transactions", row)

	# Who may close was checked above (supervisor / close_shift right); a cashier need not have
	# desk rights on Sales Invoice for the closing's invoice links and submit hooks.
	closing_shift.flags.ignore_permissions = True
	closing_shift.insert(ignore_permissions=True)
	closing_shift.submit()

	result = {
		"name": closing_shift.name,
		"pos_closing_shift": closing_shift.name,
		"total_invoices": total_qty,
		"returns_count": returns_count,
	}
	blind = is_blind_closing(opening.pos_profile)
	if not blind:
		result.update(grand_total=grand_total, net_total=net_total)
	show_result = frappe.get_meta("POS Profile").has_field("xpos_show_close_result") and cint(
		frappe.db.get_value("POS Profile", opening.pos_profile, "xpos_show_close_result")
	)
	if not blind or show_result:
		# Once the shift is closed the count can no longer change, so the cashier may see
		# whether the drawer was right, short or over.
		company_currency = frappe.get_cached_value("Company", opening.company, "default_currency")
		rows = [
			{
				"mode_of_payment": row.mode_of_payment,
				"currency": row.currency or company_currency,
				"closing_amount": flt(row.closing_amount),
				"difference": flt(row.difference),
			}
			for row in closing_shift.get("payment_reconciliation") or []
		]
		result.update(
			reconciliation=rows,
			total_difference=sum(r["difference"] for r in rows),
			total_counted=sum(r["closing_amount"] for r in rows),
			total_invoices=total_qty,
			posting_date=str(closing_shift.posting_date),
			user=frappe.session.user,
			pos_profile=opening.pos_profile,
		)
		from xpos.api.restaurant import currency_info

		info = currency_info(opening.company)
		result.update(currency_symbol=info["symbol"], symbol_on_right=info["symbol_on_right"])
	return result


@frappe.whitelist()
def get_shift_summary(opening_shift: str):
	"""Get summary of the current shift for closing.

	Enhanced version with tax breakdown and return info. On a blind-closing
	profile the totals that reveal what the drawer should hold are left out.
	"""
	opening = frappe.get_doc("POS Opening Shift", opening_shift)
	ensure_shift_access(opening)
	doctype = get_invoice_type()

	invoices = get_shift_invoices(opening, doctype, SUMMARY_INVOICE_FIELDS)

	if is_blind_closing(opening.pos_profile):
		expected = get_shift_expected_amounts(opening, doctype, invoices)
		return {
			"blind_closing": True,
			"total_invoices": len(invoices),
			"returns_count": sum(1 for inv in invoices if inv.get("is_return")),
			"payment_modes": {
				mode: {"currency": row.get("currency") or ""} for mode, row in expected.items()
			},
			"pos_profile": opening.pos_profile,
			"company": opening.company,
		}

	grand_total = sum(flt(row_value(inv, "grand_total", 0)) for inv in invoices)
	net_total = sum(flt(row_value(inv, "net_total", 0)) for inv in invoices)
	returns_count = sum(1 for inv in invoices if inv.get("is_return"))

	payment_summary = get_shift_payment_totals(
		doctype, invoices, resolve_cash_mode_of_payment(opening.pos_profile)
	)

	opening_balances = {}
	for detail in opening.balance_details:
		mode = detail.mode_of_payment
		opening_balances[mode] = {
			"amount": flt(detail.amount),
			"currency": row_value(detail, "currency") or "",
		}

	tax_summary = _get_shift_tax_summary(invoices, doctype)

	return {
		"total_invoices": len(invoices),
		"grand_total": grand_total,
		"net_total": net_total,
		"returns_count": returns_count,
		"payment_summary": payment_summary,
		"opening_balances": opening_balances,
		"expected_amounts": get_shift_expected_amounts(opening, doctype, invoices),
		"tax_summary": tax_summary,
		"pos_profile": opening.pos_profile,
		"company": opening.company,
		"invoices": [
			{
				"name": row_value(inv, "name"),
				"customer": row_value(inv, "customer"),
				"customer_name": row_value(inv, "customer_name"),
				"grand_total": row_value(inv, "grand_total", 0),
				"is_return": row_value(inv, "is_return", 0),
			}
			for inv in invoices
		],
	}


@frappe.whitelist()
def device_shift_figures(opening_shift: str) -> dict:
	"""The shift's figures for the cashier computer only (its desktop key acting as the cashier),
	kept on the computer for a closing without internet. Never shown on the screen: under blind
	closing the cashier still counts without seeing what the drawer should hold."""
	if not frappe.flags.get("xpos_till_caller"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	opening = frappe.get_doc("POS Opening Shift", opening_shift)
	ensure_shift_access(opening)
	doctype = get_invoice_type()
	invoices = get_shift_invoices(opening, doctype, SUMMARY_INVOICE_FIELDS)
	return {
		"total_invoices": len(invoices),
		"grand_total": sum(flt(row_value(inv, "grand_total", 0)) for inv in invoices),
		"net_total": sum(flt(row_value(inv, "net_total", 0)) for inv in invoices),
		"returns_count": sum(1 for inv in invoices if inv.get("is_return")),
		"payment_summary": get_shift_payment_totals(doctype, invoices, resolve_cash_mode_of_payment(opening.pos_profile)),
		"opening_balances": {
			d.mode_of_payment: {"amount": flt(d.amount), "currency": row_value(d, "currency") or ""} for d in opening.balance_details
		},
		"expected_amounts": get_shift_expected_amounts(opening, doctype, invoices),
	}


def ensure_shift_access(opening) -> None:
	"""Shift figures are for the shift's own cashier or someone allowed to close shifts."""
	user = frappe.session.user
	if opening.user == user:
		return  # a cashier may always see their own shift, even if since moved to another till
	if not user_may_use_profile(opening.pos_profile, user) or not can_close_shift(user, opening.pos_profile):
		frappe.throw(_("You are not permitted to view this shift."), frappe.PermissionError)


def attach_tender_currencies(data: dict, profile_doc):
	"""Decorate the profile's payment rows with their tender currency, type and current rate."""
	from xpos.api.exchange import build_tender_rate_payload, get_currency_meta

	rows = (data.get("pos_profile") or {}).get("payments") or []
	if not rows:
		return

	company_currency = frappe.get_cached_value("Company", profile_doc.company, "default_currency")
	by_mode = {entry["mode_of_payment"]: entry for entry in build_tender_rate_payload(profile_doc)}

	for row in rows:
		entry = by_mode.get(row.get("mode_of_payment"))
		if not entry:
			continue
		row["pos_tender_currency"] = entry["currency"]
		row["type"] = entry["type"]
		row["is_foreign_tender"] = entry["is_foreign_tender"]
		row["takes_reference"] = bool(entry.get("takes_reference"))
		row["requires_reference"] = bool(entry.get("requires_reference"))
		row["exchange_rate"] = entry["exchange_rate"]
		row["rate_date"] = entry["rate_date"]
		row["precision"] = entry["precision"]
		row["symbol"] = entry["symbol"]

	data["company_currency"] = company_currency
	data["company_currency_meta"] = get_currency_meta(company_currency)


def _enrich_shift_data(data: dict, pos_profile: str):
	"""Add profile, company, settings, and tax template data to shift response."""
	try:
		profile = frappe.get_cached_doc("POS Profile", pos_profile)
	except AttributeError:
		frappe.clear_cache(doctype="POS Profile")
		profile = frappe.get_doc("POS Profile", pos_profile)
	data["pos_profile"] = profile.as_dict()
	data["company"] = frappe.get_cached_doc("Company", profile.company).as_dict()
	data["is_cashier"] = is_pos_cashier(frappe.session.user, pos_profile)
	data["gift_cards"] = gift_card_config(profile)
	attach_tender_currencies(data, profile)

	allow_negative_stock = cint(frappe.db.get_single_value("Stock Settings", "allow_negative_stock") or 0)
	data["stock_settings"] = {"allow_negative_stock": bool(allow_negative_stock)}

	data["disable_rounded_total"] = cint(
		frappe.db.get_single_value("Global Defaults", "disable_rounded_total") or 0
	)

	if profile.taxes_and_charges:
		try:
			tax_template = frappe.get_cached_doc(
				"Sales Taxes and Charges Template", profile.taxes_and_charges
			)
			data["taxes"] = [
				{
					"description": tax.description
					or (str(tax.account_head).split(" - ")[0] if tax.account_head else "Tax"),
					"charge_type": tax.charge_type,
					"rate": flt(tax.rate),
					"account_head": tax.account_head,
					"included_in_print_rate": cint(tax.included_in_print_rate) or 0,
				}
				for tax in tax_template.taxes
			]
			data["tax_inclusive"] = cint(profile.get("tax_inclusive")) or 0
		except frappe.DoesNotExistError:
			data["taxes"] = []
			data["tax_inclusive"] = 0
	else:
		data["taxes"] = []
		data["tax_inclusive"] = 0

	from xpos.api.auth import user_has_pos_permission

	data["print_settings"] = {
		"print_format": profile.get("print_format") or "POS Invoice",
		"print_format_for_online": profile.get("print_format_for_online"),
		"allow_print_before_pay": 1
		if user_has_pos_permission("print_draft_invoice", pos_profile=pos_profile)
		else 0,
		"auto_print_receipt": cint(profile.get("auto_print_receipt")) or 0,
		"letter_head": profile.get("letter_head") or "",
	}


def _get_shift_tax_summary(invoices: list, doctype: str = "Sales Invoice") -> list:
	"""Aggregate tax info across all shift invoices."""
	if not invoices:
		return []

	inv_names = [row_value(inv, "name") for inv in invoices if row_value(inv, "name")]
	if not inv_names:
		return []

	taxes = frappe.get_all(
		"Sales Taxes and Charges",
		filters={"parent": ["in", inv_names], "parenttype": doctype},
		fields=["account_head", "rate", {"SUM": "tax_amount", "as": "amount"}],
		group_by="account_head, rate",
		order_by="account_head",
	)
	# The closing screen reads ``tax_amount`` and a readable name (it showed 0.00 before).
	for t in taxes:
		t["tax_amount"] = flt(t.get("amount"))
		t["description"] = (t.get("account_head") or "").rsplit(" - ", 1)[0]

	return taxes


def _plain_dt(value):
	"""Accept ISO strings from older desktop builds ("2026-12-11T23:12:13.000Z")."""
	if isinstance(value, str) and "T" in value:
		return value.replace("T", " ").rstrip("Z").split(".")[0]
	return value


def _plain_date(value):
	value = _plain_dt(value)
	return value[:10] if isinstance(value, str) else value


def _server_user(user: str | None) -> str:
	"""Desktop hubs may sign in with local-only users (e.g. ``admin``); map those
	to the API user so the shift still syncs instead of failing on the User link."""
	if user and frappe.db.exists("User", user):
		return user
	return frappe.session.user


@frappe.whitelist()
def create_opening_shift(data: str | dict, local_id: str | None = None) -> dict:
	"""Create POS Opening Shift from desktop app sync.

	Used by the sync engine to push locally-created shifts to the server.

	Args:
	    data: JSON string containing shift data
	    local_id: Local ID from the desktop app for deduplication

	Returns:
	    dict with 'name' key containing the server docname
	"""
	data = json.loads(data) if isinstance(data, str) else data

	if local_id:
		# Every computer numbers its own shifts from 1, so the same local id from another
		# computer is a different shift: match the till and the cashier too.
		filters = {
			"xpos_local_id": local_id,
			"pos_profile": data.get("pos_profile"),
			"user": _server_user(data.get("user")),
		}
		# A reinstalled computer counts from 1 again: only this computer's own shift is a repeat.
		if frappe.get_meta("POS Opening Shift").has_field("xpos_device"):
			from xpos.xpos_restaurant.devices import desktop_code

			code = desktop_code()
			if code:
				filters["xpos_device"] = code
		existing = frappe.db.get_value("POS Opening Shift", filters, "name")
		if existing:
			return {"name": existing, "duplicate": True}

	new_shift = frappe.get_doc(
		{
			"doctype": "POS Opening Shift",
			"period_start_date": _plain_dt(data.get("period_start_date")) or now_datetime(),
			"posting_date": _plain_date(data.get("posting_date")) or nowdate(),
			"user": _server_user(data.get("user")),
			"pos_profile": data.get("pos_profile"),
			"company": data.get("company"),
			"xpos_local_id": local_id,
			"docstatus": 1,  # Submit immediately
		}
	)

	# Add balance details if provided
	balance_details = data.get("balance_details") or []
	for detail in balance_details:
		new_shift.append(
			"balance_details",
			{
				"mode_of_payment": detail.get("mode_of_payment"),
				"amount": counted_amount(
					detail.get("opening_amount") or detail.get("amount"), detail.get("mode_of_payment")
				),
			},
		)

	if new_shift.meta.has_field("xpos_device"):
		from xpos.xpos_restaurant.devices import desktop_code

		new_shift.xpos_device = desktop_code()
	new_shift.insert(ignore_permissions=True)

	return {"name": new_shift.name}


@frappe.whitelist()
def create_closing_shift(data: str | dict, local_id: str | None = None) -> dict:
	"""Create POS Closing Shift from desktop app sync.

	Used by the sync engine to push locally-created closing shifts to the server.

	Args:
	    data: JSON string containing closing data
	    local_id: Local ID from the desktop app for deduplication

	Returns:
	    dict with 'name' key containing the server docname
	"""
	if not can_close_shift():
		frappe.throw(_("Only a Supervisor can close a shift."), frappe.PermissionError)

	data = json.loads(data) if isinstance(data, str) else data

	if local_id:
		existing = frappe.db.get_value(
			"POS Closing Shift",
			{"xpos_local_id": local_id, "pos_opening_shift": data.get("pos_opening_shift")},
			"name",
		)
		if existing:
			return {"name": existing, "duplicate": True}

	opening_shift = data.get("pos_opening_shift")
	if not opening_shift:
		frappe.throw(_("Opening Shift is required"))

	try:
		opening = frappe.get_doc("POS Opening Shift", opening_shift)
		from xpos.api.delivery import assert_no_out_orders

		assert_no_out_orders(opening.pos_profile, opening.user)
	except frappe.DoesNotExistError:
		frappe.throw(_("POS Opening Shift {0} not found").format(opening_shift))
	if not user_may_use_profile(opening.pos_profile) or not can_close_shift(pos_profile=opening.pos_profile):
		frappe.throw(_("Only a Supervisor can close a shift."), frappe.PermissionError)

	closing_shift = frappe.get_doc(
		{
			"doctype": "POS Closing Shift",
			"period_start_date": opening.period_start_date,
			"period_end_date": _plain_dt(data.get("period_end_date")) or now_datetime(),
			"posting_date": data.get("posting_date") or nowdate(),
			"posting_time": data.get("posting_time") or now_datetime().strftime("%H:%M:%S"),
			"pos_profile": data.get("pos_profile") or opening.pos_profile,
			"user": _server_user(data.get("user")) if data.get("user") else opening.user,
			"company": data.get("company") or opening.company,
			"pos_opening_shift": opening.name,
			"grand_total": flt(data.get("grand_total", 0)),
			"net_total": flt(data.get("net_total", 0)),
			"total_quantity": cint(data.get("total_quantity", 0)),
			"xpos_local_id": local_id,
		}
	)

	# Money paid out of the drawer on the till without internet comes with its closing: recorded
	# first, so the server's expected cash counts it (no false shortage when it would arrive later).
	apply_till_payouts(opening, data.get("payouts"))

	payment_details = data.get("payment_reconciliation") or data.get("closing_details") or []
	# The till's own expected figures are never trusted: they are what the count is reconciled against.
	expected_amounts = get_shift_expected_amounts(
		opening, get_invoice_type(), get_shift_invoices(opening, get_invoice_type(), CLOSING_INVOICE_FIELDS)
	)
	opening_amounts = {d.mode_of_payment: flt(d.amount) for d in opening.balance_details}
	for detail in payment_details:
		mode_of_payment = detail.get("mode_of_payment")
		closing_amount = counted_amount(detail.get("closing_amount"), mode_of_payment)
		server_row = expected_amounts.get(mode_of_payment) or {}
		expected_amount = flt(server_row.get("amount", 0))
		closing_shift.append(
			"payment_reconciliation",
			{
				"mode_of_payment": mode_of_payment,
				"currency": server_row.get("currency") or None,
				"opening_amount": flt(opening_amounts.get(mode_of_payment, 0)),
				"expected_amount": expected_amount,
				"closing_amount": closing_amount,
				"difference": closing_amount - expected_amount,
			},
		)

	closing_shift.insert(ignore_permissions=True)
	closing_shift.submit()

	return {"name": closing_shift.name}


TILL_PAYOUT_METHODS = ("xpos.api.cash_movements.create_pos_expense", "xpos.api.staff_cash.pay_staff", "xpos.api.order_returns.create")


def apply_till_payouts(opening, payouts) -> None:
	"""Record the drawer payouts a till made without internet for this shift (each once: they carry
	a client_request_id, and the till may still send them on its own later). One that fails is
	logged and does not stop the closing; it arrives later and the closing is corrected then."""
	if isinstance(payouts, str):
		try:
			payouts = json.loads(payouts)
		except ValueError:
			payouts = []
	for p in payouts or []:
		method = (p or {}).get("method")
		if method not in TILL_PAYOUT_METHODS:
			continue
		args = p.get("args") or {}
		if method == "xpos.api.order_returns.create":
			# A return made here offline: its money left this shift's drawer.
			frappe.db.savepoint("till_payout")
			try:
				frappe.get_attr(method)(args.get("data") or "{}", pos_opening_shift=opening.name)
			except Exception:
				frappe.db.rollback(save_point="till_payout")
				frappe.log_error(title="Till return with closing", message=frappe.get_traceback())
				frappe.clear_messages()
			continue
		payload = args.get("payload") or {}
		try:
			payload = json.loads(payload) if isinstance(payload, str) else dict(payload)
		except ValueError:
			continue
		payload["pos_opening_shift"] = opening.name
		payload["offline"] = 1
		frappe.db.savepoint("till_payout")
		try:
			frappe.get_attr(method)(json.dumps(payload))
		except Exception:
			frappe.db.rollback(save_point="till_payout")
			frappe.log_error(title="Till payout with closing", message=frappe.get_traceback())
			frappe.clear_messages()


def refresh_closing_expected(opening_name: str) -> None:
	"""A payout that reached the server after its shift was closed: the closing's expected amounts
	and differences are worked out again, so it shows no false shortage."""
	closing = frappe.db.get_value(
		"POS Closing Shift", {"pos_opening_shift": opening_name, "docstatus": 1}, "name", order_by="creation desc"
	)
	if not closing:
		return
	opening = frappe.get_doc("POS Opening Shift", opening_name)
	expected = get_shift_expected_amounts(
		opening, get_invoice_type(), get_shift_invoices(opening, get_invoice_type(), CLOSING_INVOICE_FIELDS)
	)
	doc = frappe.get_doc("POS Closing Shift", closing)
	changed = []
	for row in doc.payment_reconciliation:
		amount = flt((expected.get(row.mode_of_payment) or {}).get("amount", 0))
		if abs(amount - flt(row.expected_amount)) < 0.005:
			continue
		changed.append(f"{row.mode_of_payment}: {flt(row.expected_amount)} → {amount}")
		row.db_set(
			{"expected_amount": amount, "difference": flt(row.closing_amount) - amount}, update_modified=False
		)
	if changed:
		doc.add_comment("Info", _("Expected amounts updated: a drawer payout arrived after closing ({0})").format("; ".join(changed)))


@frappe.whitelist(methods=["POST"])
def recalc_closing(opening_shift: str) -> dict:
	"""Owner only: work a closed shift's expected amounts out again (e.g. after money that reached
	the server late). Leaves a note on the closing with the old and new figures."""
	if "System Manager" not in frappe.get_roles():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	refresh_closing_expected(opening_shift)
	name = frappe.db.get_value("POS Closing Shift", {"pos_opening_shift": opening_shift, "docstatus": 1}, "name")
	rows = frappe.get_all("POS Closing Shift Detail", filters={"parent": name}, fields=["mode_of_payment", "expected_amount", "closing_amount", "difference"]) if name else []
	return {"closing": name, "rows": rows}


@frappe.whitelist()
def desktop_shift_matches(name: str, pos_profile: str) -> bool:
	"""Whether the server shift a computer linked to its local shift is really on that till
	(older servers linked shifts from different computers that had the same local number)."""
	row = frappe.db.get_value("POS Opening Shift", name, ["pos_profile", "user"], as_dict=True)
	if not row or row.pos_profile != pos_profile:
		return False
	# The till says who is working; another cashier's shift with the same number is not this one.
	me = frappe.session.user
	if row.user == me:
		return True
	if (me.startswith("till-") and me.endswith("@kak.local")) or me == "Administrator":
		return True  # the computer's own key, not a cashier: can't tell who is working
	return False


@frappe.whitelist()
def shift_status(name: str) -> str:
	"""Open/Closed — a till asks, so it notices a shift the owner closed from the web."""
	return frappe.db.get_value("POS Opening Shift", name, "status") or ""
