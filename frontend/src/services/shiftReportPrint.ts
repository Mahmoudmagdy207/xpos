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
	totals: { orders: number; sales: number; returns: number; returns_count: number; net: number; discounts: number; average: number; free?: number; free_count?: number; old_refunds?: number };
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
	/** Orders out with drivers: each driver (shop / outside) and the two kinds added up. */
	drivers?: { driver: string; name: string; type?: "Shop" | "External"; orders: number; amount: number; out?: number }[];
	driver_types?: { type: "Shop" | "External"; orders: number; amount: number }[];
	/** The invoices the server counted (the cashier adds only what is not among them). */
	invoices?: string[];
	/** Orders of this shift made free (the customer had a complaint), with why. */
	free_orders?: Refund[];
	/** Money paid back in this shift for orders of earlier shifts (out of this drawer). */
	old_refunds?: Refund[];
	/** Returns made on the cashier that the server has (the cashier adds only the others). */
	return_ids?: string[];
	/** Orders still out with a driver when the server's report was read. */
	out_invoices?: string[];
	/** Orders of this shift returned later, in another shift (web). */
	returned_later?: { invoice: string; kind: string; amount: number; shift: string; at: string }[];
	offline?: boolean;
}

export interface Refund {
	invoice: string;
	kind: string;
	amount: number;
	mode?: string;
	reason?: string;
	time?: string;
	shift?: string;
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
		...(t.free_count ? [row(`${esc(__("Free orders"))} (${t.free_count})`, money(t.free || 0))] : []),
		row(`<b>${esc(__("Net"))}</b>`, `<b>${money(t.net)}</b>`, "tot"),
	].join("");
	const pays = r.payments.map((p) => row(esc(__(p.mode)), money(p.amount))).join("");
	const types = r.order_types.map((o) => `<tr><td>${esc(__(o.type))}</td><td class="c">${o.orders}</td><td class="n">${money(o.amount)}</td></tr>`).join("");
	const closingHead = opts.blind
		? `<tr><th>${esc(__("Method"))}</th><th class="n">${esc(__("Opening"))}</th><th class="n">${esc(__("Counted"))}</th></tr>`
		: `<tr><th>${esc(__("Method"))}</th><th class="n">${esc(__("Opening"))}</th><th class="n">${esc(__("Expected"))}</th><th class="n">${esc(__("Counted"))}</th><th class="n">${esc(__("Difference"))}</th></tr>`;
	const closing = r.closing
		.map((c) =>
			opts.blind
				? `<tr><td>${esc(__(c.mode))}</td><td class="n">${money(c.opening)}</td><td class="n">${money(c.counted)}</td></tr>`
				: `<tr><td>${esc(__(c.mode))}</td><td class="n">${money(c.opening)}</td><td class="n">${money(c.expected)}</td><td class="n">${money(c.counted)}</td><td class="n"><b>${money(c.difference)}</b></td></tr>`,
		)
		.join("");
	const outs = (r.payouts || []).map((p) => row(esc(p.label), money(p.amount))).join("");
	const outsTotal = (r.payouts || []).reduce((a, p) => a + (Number(p.amount) || 0), 0);
	const payoutsBody = outs ? outs + row(`<b>${esc(__("Total"))}</b>`, `<b>${money(outsTotal)}</b>`, "tot") : "";
	const kind = (t?: string) => (t === "External" ? __("Outside driver") : __("Shop driver"));
	const driversBody =
		(r.driver_types || [])
			.map((k) => `<tr class="tot"><td><b>${esc(k.type === "External" ? __("Outside drivers") : __("Shop drivers"))}</b></td><td class="c"><b>${k.orders}</b></td><td class="n"><b>${money(k.amount)}</b></td></tr>`)
			.join("") +
		(r.drivers || [])
			.map((d) => `<tr><td>${esc(d.name)} <small>(${esc(kind(d.type))})${d.out ? ` · ${esc(__("{0} still out", [d.out]))}` : ""}</small></td><td class="c">${d.orders}</td><td class="n">${money(d.amount)}</td></tr>`)
			.join("");
	const refundRows = (list: Refund[] | undefined, withShift: boolean) => {
		const rows = (list || [])
			.map((f) => row(`${esc(f.invoice)}${f.kind === "Free" ? ` <small>(${esc(__("Free"))})</small>` : ""}${withShift && f.shift ? ` <small>· ${esc(__("shift"))} ${esc(f.shift)}</small>` : ""}${f.mode ? ` <small>· ${esc(__(f.mode))}</small>` : ""}${f.reason ? `<br><small>${esc(f.reason)}</small>` : ""}`, money(f.amount)))
			.join("");
		const total = (list || []).reduce((a, f) => a + (Number(f.amount) || 0), 0);
		return rows ? rows + row(`<b>${esc(__("Total"))}</b>`, `<b>${money(total)}</b>`, "tot") : "";
	};
	const laterBody = (r.returned_later || []).map((x) => row(`${esc(x.invoice)} <small>(${esc(__(x.kind === "Free" ? "Free" : "Return"))}) · ${esc(x.shift || __("Web"))} · ${esc(x.at)}</small>`, money(x.amount))).join("");
	const mealsBody = (r.meals || []).map((m) => row(`${esc(m.employee)} — ${esc(m.item)}`, `× ${m.qty}`)).join("");
	const list = (rows: { name: string; qty: number; amount: number }[] | undefined) =>
		(rows || []).map((i) => `<tr><td>${esc(i.name)}</td><td class="c">${qty(i.qty)}</td><td class="n">${money(i.amount)}</td></tr>`).join("");
	const section = (title: string, body: string, head = "", cls = "") =>
		body ? `<h2>${esc(title)}</h2><table${cls ? ` class="${cls}"` : ""}>${head}${body}</table>` : "";
	const itemHead = `<tr><th>${esc(__("Item"))}</th><th class="c">${esc(__("Qty"))}</th><th class="n">${esc(__("Amount"))}</th></tr>`;
	const printed = new Date().toLocaleString();
	return `<!DOCTYPE html><html dir="${rtl ? "rtl" : "ltr"}"><head><meta charset="utf-8"><title>${esc(opts.title || __("Shift report"))}</title><style>
		@page { size: 80mm auto; margin: 2mm; }
		*{box-sizing:border-box}
		body{font-family:Tahoma,"Segoe UI",Arial,sans-serif;width:72mm;max-width:100%;margin:0 auto;padding:0;color:#000;font-size:9.5pt;overflow-wrap:anywhere}
		h1{font-size:13pt;text-align:center;margin:0 0 1mm} h2{font-size:10.5pt;margin:3mm 0 1mm;border-bottom:1px solid #000}
		.c{text-align:center} .n{text-align:${rtl ? "left" : "right"};white-space:nowrap;direction:ltr}
		table{width:100%;border-collapse:collapse} td,th{padding:.6mm 0;border-bottom:1px dashed #999;vertical-align:top}
		th{font-size:8.5pt;text-align:start} tr.tot td{border-top:1px solid #000}
		.meta td:first-child{width:22mm;color:#333} table.closing td,table.closing th{font-size:8pt;padding-inline:.4mm} .foot{text-align:center;font-size:8pt;margin-top:3mm}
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
		${section(__("Money back for orders of earlier shifts"), refundRows(r.old_refunds, true))}
		${section(__("Free orders"), refundRows(r.free_orders, false))}
		${section(__("Closing"), closing, closingHead, "closing")}
		${section(`${__("Items sold")} (${r.items.length})`, list(r.items), itemHead)}
		${section(__("Extras"), list(r.extras), itemHead)}
		${section(__("Returned items"), list(r.returned_items), itemHead)}
		${section(__("Returned later in another shift"), laterBody)}
		${section(__("Orders out with drivers"), driversBody)}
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
	extra: { cashier: string; branch?: string; cash: string; serverShift?: string; exclude?: Set<string>; excludeReturns?: Set<string>; outOnServer?: Set<string> },
): Promise<ShiftReport> {
	const { getPendingInvoices } = await import("@/services/dbBridge");
	const rows = ((await getPendingInvoices().catch(() => [])) || []) as Record<string, unknown>[];
	const round = (n: number) => Math.round(n * 100) / 100;
	const pays: Record<string, number> = {};
	const types: Record<string, { type: string; orders: number; amount: number }> = {};
	const groups: Record<"items" | "extras" | "returned_items", Record<string, { name: string; qty: number; amount: number }>> = { items: {}, extras: {}, returned_items: {} };
	let orders = 0, gross = 0, ret = 0, retCount = 0, discounts = 0;
	const drivers: Record<string, { driver: string; name: string; type?: "Shop" | "External"; orders: number; amount: number }> = {};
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
		// Already counted by the server's report (merged with this one).
		if (extra.exclude && row.server_name && extra.exclude.has(String(row.server_name))) continue;
		const total = Number(inv.grand_total ?? row.grand_total) || 0;
		if (inv.xpos_driver && !inv.is_return) {
			const dr = (drivers[String(inv.xpos_driver)] ||= { driver: String(inv.xpos_driver), name: String(inv.xpos_driver), orders: 0, amount: 0 });
			dr.orders++;
			dr.amount += total;
		}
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
	// Returns / free orders made on this computer in this shift (the server's are counted there).
	let free = 0;
	const freeOrders: Refund[] = [];
	const oldRefunds: Refund[] = [];
	const { shiftReturns } = await import("@/services/orderReturns");
	for (const e of shiftReturns(String(shift.name || ""))) {
		// Paid from the returns safe: not this shift's (the drawer doesn't change), as on the server.
		if (extra.excludeReturns?.has(e.client_id) || e.mode === "__safe__") continue;
		if (e.mode) pays[e.mode] = (pays[e.mode] || 0) - e.amount;
		const entry: Refund = { invoice: e.label, kind: e.kind, amount: round(e.amount), mode: e.mode, reason: e.reason, time: e.at.slice(11, 16), shift: e.order_shift };
		if (e.old) oldRefunds.push(entry);
		else if (e.kind === "Free") {
			free += e.amount;
			freeOrders.push(entry);
		} else {
			retCount++;
			ret += e.amount;
		}
		if (e.kind === "Return" && !e.old)
			for (const it of e.items) {
				const g = (groups.returned_items[String(it.item_code || it.name)] ||= { name: it.name, qty: 0, amount: 0 });
				g.qty += it.qty;
				g.amount += it.amount;
			}
	}
	// Driver settlements of server orders made without internet: their money, and the orders
	// themselves (a sale of this shift as soon as the driver hands the money in).
	const { pendingSettlementTotals, pendingSettledOrders } = await import("@/services/offlineDrivers");
	for (const [m, v] of Object.entries(pendingSettlementTotals(String(shift.name || "")))) pays[m] = (pays[m] || 0) + v;
	const { keptCopy } = await import("@/services/api");
	for (const o of pendingSettledOrders(String(shift.name || ""))) {
		if (extra.exclude?.has(o.name)) continue;
		orders++;
		gross += o.amount;
		const t = (types.Delivery ||= { type: "Delivery", orders: 0, amount: 0 });
		t.orders++;
		t.amount += o.amount;
		// Already in the server's drivers list while it was out.
		if (o.driver && !extra.outOnServer?.has(o.name)) {
			const dr = (drivers[o.driver] ||= { driver: o.driver, name: o.driver_name || o.driver, orders: 0, amount: 0 });
			dr.orders++;
			dr.amount += o.amount;
		}
		// Its items, when this computer read the order before.
		const doc = keptCopy<{ items?: Record<string, any>[] }>("xpos.api.invoices.get_invoice_details", { invoice_name: o.name });
		for (const it of doc?.items || []) {
			const key = it.xpos_modifier_of ? "extras" : "items";
			const g = (groups[key][String(it.item_code || it.item_name)] ||= { name: String(it.item_name || it.item_code || ""), qty: 0, amount: 0 });
			g.qty += Math.abs(Number(it.qty) || 0);
			g.amount += Math.abs(Number(it.amount) || 0);
		}
	}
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
			free: round(free),
			free_count: freeOrders.length,
			old_refunds: round(oldRefunds.reduce((a, o) => a + o.amount, 0)),
			net: round(gross - ret - free),
			discounts: round(discounts),
			average: orders ? round(gross / orders) : 0,
		},
		free_orders: freeOrders,
		old_refunds: oldRefunds,
		payments: Object.entries(pays).map(([mode, amount]) => ({ mode, amount: round(amount) })),
		order_types: Object.values(types).map((t) => ({ ...t, amount: round(t.amount) })).sort((a, b) => b.amount - a.amount),
		closing,
		items: sorted(groups.items),
		extras: sorted(groups.extras),
		returned_items: sorted(groups.returned_items),
		payouts,
		meals: (await import("@/services/staffMealOrders")).shiftMeals(String(shift.name || "")),
		...(await driverParts(Object.values(drivers), String(shift.pos_profile || ""))),
		offline: true,
	};
}

/** Driver names and kinds (shop / outside) from the list this till keeps, and the two totals. */
async function driverParts(list: NonNullable<ShiftReport["drivers"]>, profile: string) {
	const { cachedDrivers, driverInfo } = await import("@/services/offlineDrivers");
	const known = new Map((cachedDrivers(profile) as { name: string; driver_name?: string; driver_type?: string }[]).map((d) => [d.name, d]));
	const drivers = list.map((d) => {
		// A driver added on this computer without internet (it may be on the server by now).
		const added = driverInfo(d.driver);
		const k = known.get(d.driver) || (added ? { name: d.driver, driver_name: added.name, driver_type: added.type } : undefined);
		return { ...d, name: k?.driver_name || d.name, type: (d.type || (k?.driver_type === "External" ? "External" : "Shop")) as "Shop" | "External", amount: Math.round(d.amount * 100) / 100 };
	});
	return { drivers: drivers.sort((a, b) => b.amount - a.amount), driver_types: kinds(drivers) };
}
function kinds(drivers: NonNullable<ShiftReport["drivers"]>): NonNullable<ShiftReport["driver_types"]> {
	const out: Record<string, { type: "Shop" | "External"; orders: number; amount: number }> = {};
	for (const d of drivers) {
		const t = d.type === "External" ? "External" : "Shop";
		const k = (out[t] ||= { type: t, orders: 0, amount: 0 });
		k.orders += d.orders;
		k.amount = Math.round((k.amount + d.amount) * 100) / 100;
	}
	return Object.values(out);
}

const CACHE = "xpos_shift_report:";
/** Keep the server's report of this computer's shift (for the same paper without internet). */
export async function cacheServerShiftReport(localShift: string, serverShift: string): Promise<ShiftReport | null> {
	if (!localShift || !serverShift) return null;
	try {
		const r = await serverShiftReport(serverShift);
		localStorage.setItem(CACHE + localShift, JSON.stringify(r));
		return r;
	} catch {
		return null;
	}
}
function cachedServerReport(localShift: string): ShiftReport | null {
	try {
		return JSON.parse(localStorage.getItem(CACHE + localShift) || "null") as ShiftReport | null;
	} catch {
		return null;
	}
}

/**
 * The same full report everywhere, online or not: the server's (asked now, or the last copy kept
 * here) plus the sales of this computer it does not have yet (never twice), the closing worked out
 * from what was counted.
 */
export async function fullShiftReport(
	shift: LocalShift,
	counted: { mode_of_payment: string; closing_amount?: number; expected_amount?: number; opening_amount?: number }[],
	extra: { cashier: string; branch?: string; cash: string; serverShift?: string },
): Promise<ShiftReport> {
	const localName = String(shift.name || "");
	let server: ShiftReport | null = null;
	let fresh = false;
	if (extra.serverShift && navigator.onLine) {
		server = await cacheServerShiftReport(localName, extra.serverShift);
		fresh = !!server;
	}
	if (!server) server = cachedServerReport(localName);
	const local = await localShiftReport(shift, counted, { ...extra, exclude: new Set(server?.invoices || []), excludeReturns: new Set(server?.return_ids || []), outOnServer: new Set(server?.out_invoices || []) });
	if (!server) return local;
	const round = (n: number) => Math.round(n * 100) / 100;
	const addRows = <T extends { amount: number }>(a: T[], b: T[], key: (x: T) => string, plus: (x: T, y: T) => void) => {
		const map = new Map(a.map((x) => [key(x), { ...x }]));
		for (const y of b) {
			const x = map.get(key(y));
			if (x) plus(x, y);
			else map.set(key(y), { ...y });
		}
		return [...map.values()];
	};
	const t = server.totals;
	const lt = local.totals;
	const orders = t.orders + lt.orders;
	const sales = round(t.sales + lt.sales);
	const out: ShiftReport = {
		...server,
		totals: {
			...t,
			orders,
			sales,
			returns: round(t.returns + lt.returns),
			returns_count: t.returns_count + lt.returns_count,
			free: round((t.free || 0) + (lt.free || 0)),
			free_count: (t.free_count || 0) + (lt.free_count || 0),
			old_refunds: round((t.old_refunds || 0) + (lt.old_refunds || 0)),
			net: round(t.net + lt.net),
			discounts: round(t.discounts + lt.discounts),
			average: orders ? round(sales / orders) : 0,
		},
		payments: addRows(server.payments, local.payments, (x) => x.mode, (x, y) => (x.amount = round(x.amount + y.amount))),
		order_types: addRows(server.order_types, local.order_types, (x) => x.type, (x, y) => {
			x.orders += y.orders;
			x.amount = round(x.amount + y.amount);
		}),
		items: addRows(server.items, local.items, (x) => x.name, (x, y) => {
			x.qty += y.qty;
			x.amount = round(x.amount + y.amount);
		}),
		extras: addRows(server.extras || [], local.extras || [], (x) => x.name, (x, y) => {
			x.qty += y.qty;
			x.amount = round(x.amount + y.amount);
		}),
		returned_items: addRows(server.returned_items || [], local.returned_items || [], (x) => x.name, (x, y) => {
			x.qty += y.qty;
			x.amount = round(x.amount + y.amount);
		}),
		meals: server.meals?.length ? server.meals : local.meals,
		free_orders: [...(server.free_orders || []), ...(local.free_orders || [])],
		old_refunds: [...(server.old_refunds || []), ...(local.old_refunds || [])],
		offline: !fresh,
	};
	const drivers = addRows(server.drivers || [], local.drivers || [], (x) => x.driver, (x, y) => {
		x.orders += y.orders;
		x.amount = round(x.amount + y.amount);
	});
	out.drivers = drivers.sort((a, b) => b.amount - a.amount);
	out.driver_types = kinds(drivers);
	// Payouts: the server's, plus the ones made here it has not received yet.
	const { pendingActions } = await import("@/services/offlineActions");
	const waiting = pendingActions("payout", localName).map((a) => ({ label: a.label || __("Expense"), amount: round(Number(a.amount) || 0) }));
	out.payouts = [...(server.payouts || []), ...waiting];
	// The closing: as the server closed it, or worked out now from what was counted.
	if (!server.closing?.length) {
		const paidOut = out.payouts.reduce((a, p) => a + p.amount, 0);
		const opening: Record<string, number> = {};
		for (const b of shift.balance_details || []) opening[b.mode_of_payment] = Number(b.opening_amount ?? b.amount) || 0;
		const pays = Object.fromEntries(out.payments.map((p) => [p.mode, p.amount]));
		out.closing = counted.map((c) => {
			const open = Number(c.opening_amount ?? opening[c.mode_of_payment]) || 0;
			const expected = round(open + (pays[c.mode_of_payment] || 0) - (c.mode_of_payment === extra.cash ? paidOut : 0));
			const got = Number(c.closing_amount) || 0;
			return { mode: c.mode_of_payment, opening: round(open), expected, counted: round(got), difference: round(got - expected) };
		});
		out.closed = local.closed;
		out.closed_by = local.closed_by;
		out.status = "Closed";
	}
	return out;
}

/** The report of a shift from the server (web, drawer count). */
export async function serverShiftReport(name: string): Promise<ShiftReport> {
	return call<ShiftReport>("xpos.api.shift_reports.print_shift", { name });
}

export async function printShiftReport(r: ShiftReport, opts: { title?: string; blind?: boolean } = {}): Promise<void> {
	await printReceiptHtml(buildShiftReportHtml(r, opts));
}
