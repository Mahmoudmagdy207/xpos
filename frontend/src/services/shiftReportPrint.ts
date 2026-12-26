/**
 * The full shift report on the receipt printer (80mm): printed at closing and at a drawer count
 * when the branch turns it on (Branches > Cashier invoices).
 *
 * The desktop program works it out from the sales kept on this computer, so it prints the same
 * with or without internet; the web asks the server.
 */
import { call } from "@/services/api";
import { printReceiptHtml } from "@/composables/usePrintInvoice";
import { __ } from "@/lib/translate";

export interface ShiftReport {
	name: string;
	till: string;
	branch?: string;
	cashier: string;
	opened: string;
	closed?: string;
	closed_by?: string;
	status?: string;
	totals: { orders: number; sales: number; returns: number; returns_count: number; net: number; discounts: number; average: number };
	payments: { mode: string; amount: number }[];
	order_types: { type: string; orders: number; amount: number }[];
	closing: { mode: string; opening: number; expected: number; counted: number; difference: number }[];
	items: { name: string; qty: number; amount: number }[];
	extras?: { name: string; qty: number; amount: number }[];
	returned_items?: { name: string; qty: number; amount: number }[];
	/** Money taken out of the drawer during the shift (expenses, maintenance, advances, bonuses). */
	payouts?: { label: string; amount: number }[];
	/** Staff meals handed over in the shift (no money). */
	meals?: { employee: string; item: string; qty: number }[];
	offline?: boolean;
}

function esc(v: unknown): string {
	return String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}
function money(v: number): string {
	return (Math.round((Number(v) || 0) * 100) / 100).toFixed(2);
}
function qty(v: number): string {
	const n = Number(v) || 0;
	return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

/** title: "Shift report" (closing) or "Drawer count". blind: leave out the expected amount and difference. */
export function buildShiftReportHtml(r: ShiftReport, opts: { title?: string; blind?: boolean } = {}): string {
	const rtl = typeof document !== "undefined" && document.documentElement.dir === "rtl";
	const row = (a: string, b: string, cls = "") => `<tr class="${cls}"><td>${a}</td><td class="n">${b}</td></tr>`;
	const t = r.totals;
	const sales = [
		row(esc(__("Sales")), money(t.sales)),
		row(esc(__("Orders")), String(t.orders)),
		row(esc(__("Average order")), money(t.average)),
		row(esc(__("Discounts")), money(t.discounts)),
		row(`${esc(__("Returns"))} (${t.returns_count})`, money(t.returns)),
		row(`<b>${esc(__("Net"))}</b>`, `<b>${money(t.net)}</b>`, "tot"),
	].join("");
	const pays = r.payments.map((p) => row(esc(p.mode), money(p.amount))).join("");
	const types = r.order_types.map((o) => `<tr><td>${esc(__(o.type))}</td><td class="c">${o.orders}</td><td class="n">${money(o.amount)}</td></tr>`).join("");
	const closingHead = opts.blind
		? `<tr><th>${esc(__("Method"))}</th><th class="n">${esc(__("Opening"))}</th><th class="n">${esc(__("Counted"))}</th></tr>`
		: `<tr><th>${esc(__("Method"))}</th><th class="n">${esc(__("Expected"))}</th><th class="n">${esc(__("Counted"))}</th><th class="n">${esc(__("Difference"))}</th></tr>`;
	const closing = r.closing
		.map((c) =>
			opts.blind
				? `<tr><td>${esc(c.mode)}</td><td class="n">${money(c.opening)}</td><td class="n">${money(c.counted)}</td></tr>`
				: `<tr><td>${esc(c.mode)}</td><td class="n">${money(c.expected)}</td><td class="n">${money(c.counted)}</td><td class="n"><b>${money(c.difference)}</b></td></tr>`,
		)
		.join("");
	const outs = (r.payouts || []).map((p) => row(esc(p.label), money(p.amount))).join("");
	const outsTotal = (r.payouts || []).reduce((a, p) => a + (Number(p.amount) || 0), 0);
	const payoutsBody = outs ? outs + row(`<b>${esc(__("Total"))}</b>`, `<b>${money(outsTotal)}</b>`, "tot") : "";
	const mealsBody = (r.meals || []).map((m) => row(`${esc(m.employee)} — ${esc(m.item)}`, `× ${m.qty}`)).join("");
	const list = (rows: { name: string; qty: number; amount: number }[] | undefined) =>
		(rows || []).map((i) => `<tr><td>${esc(i.name)}</td><td class="c">${qty(i.qty)}</td><td class="n">${money(i.amount)}</td></tr>`).join("");
	const section = (title: string, body: string, head = "") =>
		body ? `<h2>${esc(title)}</h2><table>${head}${body}</table>` : "";
	const itemHead = `<tr><th>${esc(__("Item"))}</th><th class="c">${esc(__("Qty"))}</th><th class="n">${esc(__("Amount"))}</th></tr>`;
	const printed = new Date().toLocaleString();
	return `<!DOCTYPE html><html dir="${rtl ? "rtl" : "ltr"}"><head><meta charset="utf-8"><title>${esc(opts.title || __("Shift report"))}</title><style>
		@page { size: 80mm auto; margin: 2mm; }
		body{font-family:Tahoma,"Segoe UI",Arial,sans-serif;width:76mm;margin:0;padding:1mm;color:#000;font-size:9.5pt}
		h1{font-size:13pt;text-align:center;margin:0 0 1mm} h2{font-size:10.5pt;margin:3mm 0 1mm;border-bottom:1px solid #000}
		.c{text-align:center} .n{text-align:${rtl ? "left" : "right"};white-space:nowrap;direction:ltr}
		table{width:100%;border-collapse:collapse} td,th{padding:.6mm 0;border-bottom:1px dashed #999;vertical-align:top}
		th{font-size:8.5pt;text-align:start} tr.tot td{border-top:1px solid #000}
		.meta td:first-child{width:24mm;color:#333} .foot{text-align:center;font-size:8pt;margin-top:3mm}
	</style></head><body>
		<h1>${esc(opts.title || __("Shift report"))}</h1>
		<table class="meta">
			${row(esc(__("Cashier")), `<b>${esc(r.cashier)}</b>`)}
			${row(esc(__("Branch")), esc([r.branch, r.till].filter(Boolean).join(" · ")))}
			${row(esc(__("Opened")), esc(r.opened))}
			${r.closed ? row(esc(__("Closed")), esc([r.closed_by, r.closed].filter(Boolean).join(" · "))) : ""}
			${row(esc(__("Shift")), esc(r.name))}
		</table>
		${section(__("Sales"), sales)}
		${section(__("By payment method"), pays)}
		${section(__("By order type"), types)}
		${section(__("Paid out of the drawer"), payoutsBody)}
		${section(__("Closing"), closing, closingHead)}
		${section(`${__("Items sold")} (${r.items.length})`, list(r.items), itemHead)}
		${section(__("Extras"), list(r.extras), itemHead)}
		${section(__("Returned items"), list(r.returned_items), itemHead)}
		${section(__("Staff meals"), mealsBody)}
		<div class="foot">${esc(printed)}${r.offline ? " · 📴" : ""}</div>
	</body></html>`;
}

interface LocalShift {
	name?: string;
	pos_profile?: string;
	user?: string;
	period_start_date?: string;
	balance_details?: { mode_of_payment: string; opening_amount?: number; amount?: number }[];
}

/** The report from the sales kept on this computer (desktop program, with or without internet). */
export async function localShiftReport(
	shift: LocalShift,
	counted: { mode_of_payment: string; closing_amount?: number; expected_amount?: number; opening_amount?: number }[],
	extra: { cashier: string; branch?: string; cash: string; serverShift?: string },
): Promise<ShiftReport> {
	const { getPendingInvoices } = await import("@/services/dbBridge");
	const rows = ((await getPendingInvoices().catch(() => [])) || []) as Record<string, unknown>[];
	const round = (n: number) => Math.round(n * 100) / 100;
	const pays: Record<string, number> = {};
	const types: Record<string, { type: string; orders: number; amount: number }> = {};
	const groups: Record<"items" | "extras" | "returned_items", Record<string, { name: string; qty: number; amount: number }>> = { items: {}, extras: {}, returned_items: {} };
	let orders = 0, gross = 0, ret = 0, retCount = 0, discounts = 0;
	for (const row of rows) {
		let data: unknown = row.data;
		try {
			while (typeof data === "string") data = JSON.parse(data);
		} catch {
			continue;
		}
		const inv = (data || {}) as Record<string, any>;
		const of = String(inv.pos_opening_shift || inv.pos_opening_shift_local_id || "");
		// The sale carries this computer's shift id or, once sent, the server's name for it.
		const mine = of === String(shift.name) || (!!extra.serverShift && of === extra.serverShift);
		if (!mine || ["deleted", "cancelled"].includes(String(row.status))) continue;
		if (inv.is_draft) continue;
		const total = Number(inv.grand_total ?? row.grand_total) || 0;
		for (const p of inv.payments || []) pays[String(p.mode_of_payment)] = (pays[String(p.mode_of_payment)] || 0) + (Number(p.amount) || 0);
		if (Number(inv.change_amount)) pays[extra.cash] = (pays[extra.cash] || 0) - Number(inv.change_amount);
		if (inv.is_return) {
			retCount++;
			ret += Math.abs(total);
		} else {
			orders++;
			gross += total;
			const type = String(inv.xpos_order_type || "Takeaway");
			const t = (types[type] ||= { type, orders: 0, amount: 0 });
			t.orders++;
			t.amount += total;
		}
		discounts += Number(inv.discount_amount) || 0;
		for (const it of inv.items || []) {
			discounts += (Number(it.discount_amount) || 0) * (Number(it.qty) || 0);
			const key = inv.is_return ? "returned_items" : it.xpos_modifier_of ? "extras" : "items";
			const g = (groups[key][String(it.item_code || it.item_name)] ||= { name: String(it.item_name || it.item_code || ""), qty: 0, amount: 0 });
			g.qty += Math.abs(Number(it.qty) || 0);
			g.amount += Math.abs(Number(it.amount ?? (Number(it.rate) || 0) * (Number(it.qty) || 0)) || 0);
		}
	}
	// Driver settlements of server orders made without internet.
	const { pendingSettlementTotals } = await import("@/services/offlineDrivers");
	for (const [m, v] of Object.entries(pendingSettlementTotals(String(shift.name || "")))) pays[m] = (pays[m] || 0) + v;
	const opening: Record<string, number> = {};
	for (const b of shift.balance_details || []) opening[b.mode_of_payment] = Number(b.opening_amount ?? b.amount) || 0;
	// Every payout of the shift made on this computer (sent or not): the drawer gave it out.
	const { shiftPayouts } = await import("@/services/payoutLedger");
	const payouts = shiftPayouts(String(shift.name || "")).map((p) => ({ label: p.label || p.account || __("Expense"), amount: round(Number(p.amount) || 0) }));
	const paidOut = payouts.reduce((a, p) => a + p.amount, 0);
	const closing = counted.map((c) => {
		const open = Number(c.opening_amount ?? opening[c.mode_of_payment]) || 0;
		// Worked out here every time (a blind closing screen has no expected amount to pass on):
		// opening + what came in by this method − what was paid out of the drawer (cash).
		const expected = open + (pays[c.mode_of_payment] || 0) - (c.mode_of_payment === extra.cash ? paidOut : 0);
		const got = Number(c.closing_amount) || 0;
		return { mode: c.mode_of_payment, opening: round(open), expected: round(expected), counted: round(got), difference: round(got - expected) };
	});
	const sorted = (g: Record<string, { name: string; qty: number; amount: number }>) =>
		Object.values(g).map((x) => ({ ...x, amount: round(x.amount) })).sort((a, b) => b.qty - a.qty);
	const now = new Date();
	const p2 = (n: number) => String(n).padStart(2, "0");
	return {
		name: String(shift.name || ""),
		till: String(shift.pos_profile || ""),
		branch: extra.branch || "",
		cashier: extra.cashier,
		opened: String(shift.period_start_date || "").slice(0, 16),
		closed: `${now.getFullYear()}-${p2(now.getMonth() + 1)}-${p2(now.getDate())} ${p2(now.getHours())}:${p2(now.getMinutes())}`,
		closed_by: extra.cashier,
		status: "Closed",
		totals: {
			orders,
			sales: round(gross),
			returns: round(ret),
			returns_count: retCount,
			net: round(gross - ret),
			discounts: round(discounts),
			average: orders ? round(gross / orders) : 0,
		},
		payments: Object.entries(pays).map(([mode, amount]) => ({ mode, amount: round(amount) })),
		order_types: Object.values(types).map((t) => ({ ...t, amount: round(t.amount) })).sort((a, b) => b.amount - a.amount),
		closing,
		items: sorted(groups.items),
		extras: sorted(groups.extras),
		returned_items: sorted(groups.returned_items),
		payouts,
		meals: (await import("@/services/staffMealOrders")).shiftMeals(String(shift.name || "")),
		offline: true,
	};
}

/** The report of a shift from the server (web, drawer count). */
export async function serverShiftReport(name: string): Promise<ShiftReport> {
	return call<ShiftReport>("xpos.api.shift_reports.print_shift", { name });
}

export async function printShiftReport(r: ShiftReport, opts: { title?: string; blind?: boolean } = {}): Promise<void> {
	await printReceiptHtml(buildShiftReportHtml(r, opts));
}
