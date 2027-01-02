/**
 * Returning an order, or making it free, from the orders screen.
 *
 * Who may do it comes from Jobs (kept on this computer, so it works without internet): no power,
 * no button. The return is made on the server; without internet the desktop program keeps it and
 * sends it when the server answers (made there once, by its client id).
 *
 * Every return made here is also written down on this computer (per shift), so the shift report
 * and the drawer count take the money out of the drawer at once, with or without internet. Cash
 * paid back comes out of the drawer of the shift it was paid in, even for an order of an earlier
 * shift (shown apart, not taken off this shift's sales).
 */
import { __ } from "@/lib/translate";
import { call } from "@/services/api";
import { isElectron } from "@/services/electronBridge";
import { isNetworkError, isOnline } from "@/utils";
import { localNow, queueAction, pendingActions } from "@/services/offlineActions";
import { usePosStore } from "@/stores/posStore";
import { useAuthStore } from "@/stores/authStore";

export type ReturnKind = "Return" | "Free";

export interface ReturnPowers {
	return: boolean;
	hours: number;
	free: boolean;
	free_mode: "open" | "count" | "amount";
	free_left: number;
	owner: boolean;
}

export interface RecipePart {
	item_code: string;
	item_name: string;
	/** Per one meal. */
	qty: number;
	uom: string;
	stock: number;
}

export interface OrderLine {
	row: string;
	uid: string;
	item_code: string;
	item_name: string;
	qty: number;
	rate: number;
	amount: number;
	returned: number;
	modifier_of: string;
	notes: string;
	recipe: boolean;
	stock: number;
	/** The meal's recipe (each part back to the store or thrown away on a return). */
	parts?: RecipePart[];
}

export interface OrderDetails {
	name: string;
	local_id?: string;
	customer_name: string;
	order_type: string;
	table: string;
	till: string;
	branch?: string;
	cashier: string;
	posting_date: string;
	posting_time: string;
	shift: string;
	items: OrderLine[];
	taxes: { label: string; amount: number }[];
	discount: number;
	items_total: number;
	grand_total: number;
	payments: { mode: string; amount: number }[];
	change: number;
	driver?: string;
	contact: Record<string, string>;
	history: { kind: ReturnKind; user_name: string; refund_amount: number; refund_mode: string; reason: string; at: string; items: ReturnedLine[] }[];
	refunded: number;
	age_hours: number;
	/** Read from this computer (no internet). */
	offline?: boolean;
}

export interface ReturnedLine {
	row: string;
	uid?: string;
	item_code?: string;
	name: string;
	qty: number;
	amount: number;
	action: "restock" | "waste";
	parts?: { item_code: string; name: string; qty: number; uom: string; action: "restock" | "waste" }[];
}

/** Every meal's recipe (kept on this computer, so a return without internet shows them). */
export async function allRecipes(): Promise<Record<string, RecipePart[]>> {
	return (await call<Record<string, RecipePart[]>>("xpos.api.order_returns.get_all_recipes").catch(() => null)) || {};
}

/** A return written down on this computer (for the shift report and the drawer). */
export interface ReturnEntry {
	client_id: string;
	local_shift: string;
	kind: ReturnKind;
	invoice: string;
	label: string;
	old: boolean;
	order_shift: string;
	mode: string;
	amount: number;
	reason: string;
	items: ReturnedLine[];
	at: string;
	sent?: boolean;
}

const NONE: ReturnPowers = { return: false, hours: 0, free: false, free_mode: "count", free_left: 0, owner: false };
const LEDGER = "xpos_returns";

function readLedger(): ReturnEntry[] {
	try {
		return JSON.parse(localStorage.getItem(LEDGER) || "[]");
	} catch {
		return [];
	}
}
function writeLedger(list: ReturnEntry[]) {
	try {
		// Two weeks are plenty for any shift still open on this computer.
		const since = Date.now() - 14 * 86400_000;
		localStorage.setItem(LEDGER, JSON.stringify(list.filter((e) => new Date(e.at.replace(" ", "T")).getTime() > since)));
	} catch {
		/* storage full */
	}
}

/** Returns written down on this computer for a shift (sent or not). */
export function shiftReturns(localShift: string): ReturnEntry[] {
	return readLedger().filter((e) => e.local_shift === localShift);
}

/** What the signed-in user may do (kept on this computer for use without internet). */
export async function myReturnPowers(): Promise<ReturnPowers> {
	const pos = usePosStore();
	const user = useAuthStore().userName;
	if (!user || user === "Guest") return NONE;
	const res = await call<ReturnPowers>("xpos.api.order_returns.get_my_return_powers", { pos_profile: pos.profileName || "", for_user: user }).catch(() => null);
	if (!res) return NONE;
	// Free orders made here and not on the server yet count already.
	if (res.free && !res.owner && res.free_mode !== "open") {
		const waiting = pendingActions("order_return").filter((a) => (a.args as { kind?: string; manager?: string }).kind === "Free" && !(a.args as { manager?: string }).manager);
		const used = res.free_mode === "count" ? waiting.length : waiting.reduce((s, a) => s + (Number(a.amount) || 0), 0);
		return { ...res, free_left: Math.max(0, res.free_left - used) };
	}
	return res;
}

/** The powers of the manager / owner who opened the invoices on this till (kept here offline). */
export async function managerReturnPowers(user: string): Promise<ReturnPowers> {
	const pos = usePosStore();
	const list = (await call<{ user: string; returns?: ReturnPowers }[]>("xpos.api.cashier_invoices.get_invoice_unlockers", { pos_profile: pos.profileName }).catch(() => [])) || [];
	return list.find((u) => u.user === user)?.returns || NONE;
}

/** The order in full: from the server (or its last copy here), else from this computer's sale. */
export async function loadOrder(invoice: string, localData?: Record<string, any> | null, localId?: string): Promise<OrderDetails> {
	const pos = usePosStore();
	if (!invoice.startsWith("LOCAL-")) {
		try {
			return await call<OrderDetails>("xpos.api.order_returns.get_order", { invoice, pos_profile: pos.profileName });
		} catch (error) {
			if (!localData || !isNetworkError(error)) throw error;
		}
	}
	if (!localData) throw new Error("__offline__");
	const order = fromLocal(localData, invoice, localId);
	const recipes = await allRecipes();
	for (const l of order.items) {
		l.parts = recipes[l.item_code] || [];
		l.recipe = l.parts.length > 0;
	}
	return order;
}

function fromLocal(d: Record<string, any>, label: string, localId?: string): OrderDetails {
	const items: OrderLine[] = ((d.items as Record<string, any>[]) || []).map((i, n) => {
		const qty = Number(i.qty) || 0;
		const rate = Number(i.rate) || 0;
		return {
			row: "",
			uid: String(i.xpos_line_uid || i.row_id || `#${n}`),
			item_code: String(i.item_code || ""),
			item_name: String(i.item_name || i.item_code || ""),
			qty,
			rate,
			// After the line's discount (a percentage or an amount per piece), as on the server.
			amount:
				Number(
					i.amount ??
						(Number(i.discount_percentage) ? rate * qty * (1 - Number(i.discount_percentage) / 100) : rate * qty - (Number(i.discount_amount) || 0) * qty),
				) || 0,
			returned: 0,
			modifier_of: String(i.xpos_modifier_of || ""),
			notes: String(i.additional_notes || i.pos_notes || ""),
			recipe: false,
			stock: 0,
		};
	});
	// Returns of it made on this computer already.
	for (const e of readLedger().filter((x) => x.invoice === (localId || label) || x.label === label)) {
		for (const r of e.items) {
			const line = items.find((i) => i.uid === r.uid);
			if (line) line.returned += r.qty;
		}
	}
	const created = String(d.posting_date || "") + " " + String(d.posting_time || "");
	const payments = ((d.payments as Record<string, any>[]) || []).filter((p) => Number(p.amount)).map((p) => ({ mode: String(p.mode_of_payment), amount: Number(p.amount) || 0 }));
	const itemsTotal = items.reduce((s, i) => s + i.amount, 0);
	// A sale kept on this computer may carry no totals: what was paid (less the change), else its lines.
	const paid = payments.reduce((s, p) => s + p.amount, 0) - (Number(d.change_amount) || 0);
	const grandTotal = Number(d.rounded_total || d.grand_total) || (paid > 0 ? paid : itemsTotal);
	return {
		name: label,
		local_id: localId,
		customer_name: String(d.customer_name || d.customer || ""),
		order_type: String(d.xpos_order_type || ""),
		table: String(d.xpos_table || ""),
		till: String(d.pos_profile || ""),
		cashier: "",
		posting_date: String(d.posting_date || ""),
		posting_time: String(d.posting_time || "").slice(0, 5),
		shift: String(d.pos_opening_shift || ""),
		items,
		taxes: [],
		discount: Number(d.discount_amount) || 0,
		items_total: itemsTotal,
		grand_total: Math.round(grandTotal * 100) / 100,
		payments,
		change: Number(d.change_amount) || 0,
		contact: {},
		history: [],
		refunded: 0,
		age_hours: created.trim() ? (Date.now() - new Date(created.trim().replace(" ", "T")).getTime()) / 3600_000 : 0,
		offline: true,
	};
}

/** Money back for the chosen quantities (the order's discount and charges in proportion). */
export function refundFor(order: OrderDetails, qty: Record<string, number>): number {
	const key = (l: OrderLine) => l.row || l.uid;
	const value = order.items.reduce((s, l) => s + (l.amount / (l.qty || 1)) * (qty[key(l)] || 0), 0);
	const left = order.items.reduce((s, l) => s + (l.amount / (l.qty || 1)) * (l.qty - l.returned), 0);
	const all = order.items.every((l) => (qty[key(l)] || 0) >= l.qty - l.returned - 1e-9);
	const paidLeft = Math.max(0, order.grand_total - order.refunded);
	if (all && left > 0) return Math.round(paidLeft * 100) / 100;
	const ratio = order.items_total ? order.grand_total / order.items_total : 1;
	return Math.min(paidLeft, Math.round(value * ratio * 100) / 100);
}

export interface ReturnSources {
	branch?: string;
	safe: { name: string; balance: number };
	shifts?: { name: string; user_name: string; till: string; since: string; cash_mode: string }[];
	modes?: string[];
}

/** Where the money can come from (the returns safe and its balance; from the web, open shifts). */
export async function loadSources(invoice: string, web: boolean): Promise<ReturnSources> {
	const pos = usePosStore();
	const args = web ? { invoice } : { pos_profile: pos.profileName };
	return (await call<ReturnSources>("xpos.api.order_returns.get_return_sources", args).catch(() => null)) || { safe: { name: "", balance: 0 } };
}

export interface ReturnRequest {
	kind: ReturnKind;
	/** The manager / owner who opened the invoices does it in their name. */
	manager?: string;
	/** From the web: the open shift whose drawer pays. */
	webShift?: string;
	order: OrderDetails;
	qty: Record<string, number>;
	action: Record<string, "restock" | "waste">;
	/** For a meal: each part of its recipe (line key → item code → choice). */
	partAction?: Record<string, Record<string, "restock" | "waste">>;
	mode: string;
	reason: string;
}

const lineKey = (l: OrderLine) => l.row || l.uid;
/** Each part of a meal's recipe: what was chosen (thrown away unless chosen back to the store). */
function partsOf(req: ReturnRequest, l: OrderLine): Record<string, "restock" | "waste"> {
	const chosen = req.partAction?.[lineKey(l)] || {};
	return Object.fromEntries((l.parts || []).map((pt) => [pt.item_code, req.kind === "Free" ? "waste" : chosen[pt.item_code] || "waste"]));
}
function lineAction(req: ReturnRequest, l: OrderLine): "restock" | "waste" {
	if (l.parts?.length) return Object.values(partsOf(req, l)).includes("restock") ? "restock" : "waste";
	return req.action[lineKey(l)] || "waste";
}

/** Make the return now, or keep it here until the server answers. */
export async function submitReturn(req: ReturnRequest): Promise<{ queued: boolean; amount: number }> {
	const pos = usePosStore();
	// Another cashier returned it without internet (not on the server yet): not twice.
	const { returnedElsewhere, announceReturn } = await import("@/services/lanTables");
	const ids = [req.order.local_id, req.order.name];
	const elsewhere = await returnedElsewhere(ids);
	if (elsewhere) {
		throw new Error(__("This order was already returned on {0} while the internet was off. Wait for the internet to come back.", [elsewhere.device || __("another cashier")]));
	}
	const key = (l: OrderLine) => l.row || l.uid;
	const lines = req.order.items
		.filter((l) => (req.qty[key(l)] || 0) > 0)
		.map((l) => ({ row: l.row, uid: l.uid, qty: req.qty[key(l)], action: req.kind === "Free" ? "waste" : lineAction(req, l), parts: l.parts?.length ? partsOf(req, l) : undefined }));
	const amount = refundFor(req.order, req.qty);
	const client_id = crypto.randomUUID();
	const localShift = String(pos.posOpeningShift?.name || "");
	const serverShift = await pos.knownServerShift().catch(() => "");
	const invoice = req.order.offline ? req.order.local_id || req.order.name : req.order.name;
	const data = {
		client_id,
		kind: req.kind,
		invoice,
		lines,
		refund_mode: req.mode,
		reason: req.reason,
		pos_profile: pos.profileName,
		at: localNow(),
		offline: 0,
		manager: req.manager || "",
		web_shift: req.webShift || "",
	};
	const items: ReturnedLine[] = req.order.items
		.filter((l) => (req.qty[key(l)] || 0) > 0)
		.map((l) => ({
			row: l.row,
			uid: l.uid,
			item_code: l.item_code,
			name: l.item_name,
			qty: req.qty[key(l)],
			amount: Math.round((l.amount / (l.qty || 1)) * req.qty[key(l)] * 100) / 100,
			action: (req.kind === "Free" ? "waste" : lineAction(req, l)) as "restock" | "waste",
			parts: (l.parts || []).map((pt) => ({ item_code: pt.item_code, name: pt.item_name, qty: Math.round(pt.qty * req.qty[key(l)] * 1000) / 1000, uom: pt.uom, action: partsOf(req, l)[pt.item_code] })),
		}));
	const orderShift = String(req.order.shift || "");
	const entry: ReturnEntry = {
		client_id,
		local_shift: localShift,
		kind: req.kind,
		invoice,
		label: req.order.name,
		old: !!orderShift && orderShift !== localShift && orderShift !== serverShift,
		order_shift: orderShift,
		mode: req.mode,
		amount,
		reason: req.reason,
		items,
		at: data.at,
	};
	let queued = false;
	if (isOnline() && (!isElectron() || serverShift)) {
		try {
			await call("xpos.api.order_returns.create", { data: JSON.stringify(data), pos_opening_shift: serverShift || localShift });
			entry.sent = true;
		} catch (error) {
			if (!isNetworkError(error) || !isElectron()) throw error;
			queued = true;
		}
	} else if (isElectron()) queued = true;
	else throw new Error("__offline__");
	if (queued) {
		queueAction({
			kind: "order_return",
			method: "xpos.api.order_returns.create",
			args: { data: JSON.stringify({ ...data, offline: 1 }), pos_opening_shift: localShift, kind: req.kind, manager: req.manager || "" },
			local_shift: localShift,
			amount,
			label: req.order.name,
		});
	}
	if (isElectron()) writeLedger([...readLedger(), { ...entry, sent: entry.sent && !queued }]);
	// Made without internet: the other cashiers must know before the server does.
	if (queued) announceReturn(ids, req.order.name);
	return { queued, amount };
}
