"""A till sale's total is a whole pound, rounded DOWN for the customer (58.50 -> 58).

Fractions come from percentage discounts (10% of 65 = 6.50). The till shows and takes the whole
pound below; the server makes the same total by adding the fraction to the invoice discount, so
the drawer, the closing and the returns see one figure (no "change" that was never given).
"""

import math

import frappe
from frappe.utils import cint, flt


def round_down(doc, method=None) -> None:
	if not cint(doc.get("is_pos")) or cint(doc.get("is_return")) or doc.docstatus != 0:
		return
	if cint(doc.get("disable_rounded_total")):
		return
	# Gift cards are money: never rounded (as on the till).
	if any(cint(i.get("gift_card_issue")) or i.get("gift_card") for i in doc.get("items") or []):
		return
	total = flt(doc.grand_total, 2)
	if total <= 0:
		return
	cut = flt(total - math.floor(total + 1e-6), 2)
	if cut < 0.01:
		return
	# Remembered for the price check (profile_rules.repricing_changes): this is not a discount change.
	doc.flags.xpos_round_sent_pct = flt(doc.get("additional_discount_percentage"))
	doc.flags.xpos_round_sent_amount = flt(doc.get("discount_amount"))
	if flt(doc.get("additional_discount_percentage")):
		# The percentage already worked out as an amount: keep that amount and add the fraction.
		doc.additional_discount_percentage = 0
	before_cut = flt(doc.get("discount_amount"))
	doc.discount_amount = flt(flt(doc.get("discount_amount")) + cut, 2)
	doc.apply_discount_on = doc.get("apply_discount_on") or "Grand Total"
	doc.calculate_taxes_and_totals()
	# Still a fraction (taxes on the net): take what is left off the grand total itself.
	left = flt(flt(doc.grand_total, 2) - math.floor(flt(doc.grand_total, 2) + 1e-6), 2)
	if left >= 0.01 and doc.apply_discount_on != "Grand Total":
		doc.apply_discount_on = "Grand Total"
		doc.discount_amount = flt(doc.discount_amount + left, 2)
		doc.calculate_taxes_and_totals()
	doc.flags.xpos_rounded_down = True
	# What the rounding itself added (not a discount the cashier gave).
	doc.flags.xpos_round_cut = flt(flt(doc.discount_amount) - before_cut, 2)
