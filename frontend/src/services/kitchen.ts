/**
 * Kitchen tickets (KOT).
 *
 * The cashier sends what is new in the cart to the kitchen. What has already been sent is kept
 * per order (cart session or draft), so pressing the button again, saving the draft or paying
 * only sends the difference. Removing an item that was already sent produces a cancellation line.
 *
 * Offline, tickets wait in a local queue and are sent when the connection returns. The server
 * de-duplicates them by their client UUID, so a retry never doubles a ticket.
 */
import { orderNumber, pushToScreens, refreshLanScreens } from "@/services/lanScreens";
import { call, showError, showInfo, showSuccess, isNetworkError } from "@/services/api";
import { printHtml } from "@/composables/usePrintInvoice";
import { canPrintToNetwork, networkOnly, printNetworkOnly, printToNetwork, stationOverride } from "@/services/networkPrinter";
import { __ } from "@/lib/translate";
import type { CartItem } from "@/types/pos.types";

export type KitchenStatus = "New" | "Preparing" | "Ready" | "Served" | "Cancelled";
export type OrderType = "" | "Takeaway" | "Delivery" | "Dine In";

export interface KitchenRow {
	item_code?: string | null;
	item_name: string;
	item_group?: string;
	qty: number;
	uom?: string;
	notes?: string | null;
}

export interface KitchenTicket {
	name: string;
	ticket_no: number;
	/** The receipt's number, when the order was paid. */
	order_no?: string;
	status: KitchenStatus;
	kitchen_station: string;
	/** The section's name for people (a branch's section is stored as "name - branch"). */
	station_label?: string;
	print_mode: "None" | "Print Station" | "Cashier Device";
	copies: number;
	printer_ip?: string;
	printer_port?: number;
	paper_width?: string;
	order_type: OrderType;
	table_no?: string;
	customer_name?: string;
	source?: string;
	notes?: string;
	order_ref?: string;
	cashier?: string;
	is_cancellation: number;
	/** A paper printed again (from the orders screen): nothing new for the kitchen. */
	reprint?: boolean;
	printed: number;
	creation: string;
	started_at?: string | null;
	ready_at?: string | null;
	items: KitchenRow[];
}

export interface KitchenPayload {
	client_uuid: string;
	pos_profile: string;
	order_ref: string;
	order_type: OrderType;
	table_no?: string;
	customer_name?: string;
	notes?: string;
	cashier?: string;
	source: "POS" | "WhatsApp" | "Other";
	items: KitchenRow[];
	/** The receipt's number (called out in the kitchen and at packing). */
	order_no?: string;
	queued_at?: string;
}

interface ProfileLike {
	name?: string;
	xpos_enable_kitchen?: number | boolean;
	xpos_kot_on_payment?: number | boolean;
	xpos_kot_on_hold?: number | boolean;
	xpos_kitchen_screen?: number | boolean;
	xpos_default_order_type?: string;
	[key: string]: unknown;
}

interface CartLike {
	items: CartItem[];
	currentDraftName: string;
	customerName: string;
	orderNotes: string;
	effectiveOrderType?: string;
	xposTable?: string;
	pickup?: boolean;
	pickupAt?: string;
}

/** "🕒 Pickup 9:30 PM" for the kitchen and the packer (a pickup order), else "". */
function pickupLine(cart: CartLike): string {
	if (!cart.pickup || (cart.effectiveOrderType && cart.effectiveOrderType !== "Takeaway")) return "";
	const t = Date.parse(String(cart.pickupAt || "").replace(" ", "T"));
	const at = Number.isFinite(t) ? " " + new Date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "";
	return `🕒 ${__("Pickup from the branch")}${at}`;
}

const QUEUE_KEY = "xpos_kot_queue";
const SESSION_KEY = "xpos_kot_session";
const SENT_PREFIX = "xpos_kot_sent:";
const STATIONS_KEY = "xpos_kot_stations";

// ---------------------------------------------------------------- settings

const flag = (v: unknown) => v === 1 || v === true || v === "1";

export function kitchenEnabled(profile?: ProfileLike | null): boolean {
	return !!profile && flag(profile.xpos_enable_kitchen);
}
export function kotOnPayment(profile?: ProfileLike | null): boolean {
	return kitchenEnabled(profile) && flag(profile?.xpos_kot_on_payment ?? 1);
}
export function kotOnHold(profile?: ProfileLike | null): boolean {
	return kitchenEnabled(profile) && flag(profile?.xpos_kot_on_hold ?? 1);
}
export function kitchenScreenEnabled(profile?: ProfileLike | null): boolean {
	return kitchenEnabled(profile) && flag(profile?.xpos_kitchen_screen ?? 1);
}
export function defaultOrderType(profile?: ProfileLike | null): OrderType {
	const value = String(profile?.xpos_default_order_type || "Takeaway");
	return (["Takeaway", "Delivery", "Dine In"].includes(value) ? value : "Takeaway") as OrderType;
}

// ---------------------------------------------------------------- storage helpers

function readJson<T>(key: string, fallback: T): T {
	try {
		const raw = localStorage.getItem(key);
		return raw ? (JSON.parse(raw) as T) : fallback;
	} catch {
		return fallback;
	}
}

function writeJson(key: string, value: unknown): void {
	try {
		localStorage.setItem(key, JSON.stringify(value));
	} catch {
		/* storage full or unavailable: the ticket still goes out, only resend tracking is lost */
	}
}

function uuid(): string {
	if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
	return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

// ---------------------------------------------------------------- order reference & sent quantities

/** The draft name once the order is saved, otherwise a session id that lives until the cart is cleared. */
export function currentOrderRef(cart: CartLike): string {
	if (cart.currentDraftName) return cart.currentDraftName;
	let session = localStorage.getItem(SESSION_KEY);
	if (!session) {
		session = `cart-${uuid()}`;
		localStorage.setItem(SESSION_KEY, session);
	}
	return session;
}

/** Called when a cart is finished or cleared: the next sale starts a fresh order. */
export function resetKitchenSession(): void {
	const session = localStorage.getItem(SESSION_KEY);
	if (session) localStorage.removeItem(SENT_PREFIX + session);
	localStorage.removeItem(SESSION_KEY);
}

/**
 * When an unsaved cart becomes a draft, its sent quantities move with it, so recalling the
 * draft later does not resend what the kitchen already has.
 */
export function adoptSessionForDraft(draftName: string): void {
	const session = localStorage.getItem(SESSION_KEY);
	if (!session || !draftName || session === draftName) return;
	// Tickets still waiting offline go out under the draft's name.
	setQueue(getQueue().map((p) => (p.order_ref === session ? { ...p, order_ref: draftName } : p)));
	if (navigator.onLine) {
		call("xpos.api.kitchen.link_order_ref", { old_ref: session, new_ref: draftName }).catch(() => {
			/* not fatal: the local record still prevents resending */
		});
	}
	const sent = readJson<Record<string, number>>(SENT_PREFIX + session, {});
	const existing = readJson<Record<string, number>>(SENT_PREFIX + draftName, {});
	for (const [key, qty] of Object.entries(sent)) existing[key] = (existing[key] || 0) + qty;
	writeJson(SENT_PREFIX + draftName, existing);
	localStorage.removeItem(SENT_PREFIX + session);
	localStorage.removeItem(SESSION_KEY);
}

/**
 * A placed order opened here (maybe placed on another computer, maybe without internet to ask
 * the server): what is on it is already with the kitchen. Seeded only when nothing is known.
 */
export function seedSentForPlaced(ref: string, items: CartItem[]): void {
	if (!ref || Object.keys(getSent(ref)).length) return;
	const rows = buildKitchenDelta(items, {}).filter((r) => r.qty > 0);
	if (rows.length) addSent(ref, rows);
}

/** After two tabs are merged on the server, what was sent for both counts for the merged tab. */
export function mergeSentRecords(sourceRef: string, targetRef: string): void {
	const source = readJson<Record<string, number>>(SENT_PREFIX + sourceRef, {});
	const target = readJson<Record<string, number>>(SENT_PREFIX + targetRef, {});
	for (const [key, qty] of Object.entries(source)) target[key] = (target[key] || 0) + qty;
	writeJson(SENT_PREFIX + targetRef, target);
	localStorage.removeItem(SENT_PREFIX + sourceRef);
}

const rowKey = (code: string | null | undefined, notes: string | null | undefined) =>
	`${code || ""}|${(notes || "").trim()}`;

function getSent(ref: string): Record<string, number> {
	return readJson<Record<string, number>>(SENT_PREFIX + ref, {});
}

const NAMES_KEY = "xpos_kot_names";

/** Item names seen on sent rows, so a cancellation of a removed item still shows its name. */
function rememberNames(rows: KitchenRow[]): void {
	const names = readJson<Record<string, string>>(NAMES_KEY, {});
	for (const row of rows) if (row.item_code && row.item_name) names[row.item_code] = row.item_name;
	const keys = Object.keys(names);
	if (keys.length > 2000) for (const key of keys.slice(0, keys.length - 2000)) delete names[key];
	writeJson(NAMES_KEY, names);
}

function addSent(ref: string, rows: KitchenRow[]): void {
	rememberNames(rows);
	const sent = getSent(ref);
	for (const row of rows) {
		const key = rowKey(row.item_code, row.notes);
		sent[key] = round((sent[key] || 0) + row.qty);
		if (!sent[key]) delete sent[key];
	}
	writeJson(SENT_PREFIX + ref, sent);
}

/** For a recalled draft the server knows best what was sent, possibly from another terminal. */
async function syncSentFromServer(ref: string): Promise<void> {
	if (!ref || ref.startsWith("cart-") || !navigator.onLine) return;
	try {
		const rows = await call<{ item_code: string; notes: string; qty: number }[]>(
			"xpos.api.kitchen.get_sent_quantities",
			{ order_ref: ref },
		);
		const local = getSent(ref);
		const merged: Record<string, number> = {};
		for (const row of rows || []) merged[rowKey(row.item_code, row.notes)] = round(row.qty);
		// Never forget what this device knows it sent (the server may not have it yet).
		for (const [key, qty] of Object.entries(local)) merged[key] = Math.max(merged[key] || 0, qty);
		writeJson(SENT_PREFIX + ref, merged);
	} catch {
		/* offline or no permission: keep the local record */
	}
}

const round = (n: number) => Math.round(n * 1000) / 1000;

/** Cart rows minus what was already sent, by item and note. */
export function buildKitchenDelta(items: CartItem[], sent: Record<string, number>): KitchenRow[] {
	const wanted = new Map<string, KitchenRow>();
	for (const item of items) {
		// Priced modifiers are already on their item's note; the kitchen needs one line, not two.
		if (item.gift_card_issue || !item.item_code || item.xpos_modifier_parent) continue;
		const qty = Number(item.qty) || 0;
		if (qty <= 0) continue;
		const key = rowKey(item.item_code, item.pos_notes);
		const existing = wanted.get(key);
		if (existing) existing.qty = round(existing.qty + qty);
		else
			wanted.set(key, {
				item_code: item.item_code,
				item_name: String(item.local_item_name || item.item_name || item.item_code),
				item_group: item.item_group,
				qty,
				uom: item.uom,
				notes: (item.pos_notes || "").trim() || null,
			});
	}

	const delta: KitchenRow[] = [];
	for (const [key, row] of wanted) {
		const diff = round(row.qty - (sent[key] || 0));
		if (diff) delta.push({ ...row, qty: diff });
	}
	for (const [key, qty] of Object.entries(sent)) {
		if (qty > 0 && !wanted.has(key)) {
			const [code, notes] = key.split("|");
			const name =
				items.find((i) => i.item_code === code)?.item_name ||
				readJson<Record<string, string>>(NAMES_KEY, {})[code] ||
				code;
			delta.push({ item_code: code, item_name: String(name), qty: -qty, notes: notes || null });
		}
	}
	return delta;
}

// ---------------------------------------------------------------- offline queue

function getQueue(): KitchenPayload[] {
	return readJson<KitchenPayload[]>(QUEUE_KEY, []);
}

function setQueue(queue: KitchenPayload[]): void {
	writeJson(QUEUE_KEY, queue);
}

export function pendingKitchenCount(): number {
	return getQueue().length;
}

let flushing = false;

/** Send queued tickets. Each one is removed only after the server confirmed it. */
export async function flushKitchenQueue(): Promise<number> {
	if (flushing || !navigator.onLine) return 0;
	flushing = true;
	let sent = 0;
	try {
		for (const payload of getQueue()) {
			try {
				// Cashier-device tickets were already printed while offline; print stations pick up
				// the rest from the kitchen screen once they arrive.
				await call<KitchenTicket[]>("xpos.api.kitchen.submit_kitchen_order", {
					data: JSON.stringify(payload),
				});
				setQueue(getQueue().filter((p) => p.client_uuid !== payload.client_uuid));
				sent++;
			} catch (error) {
				if (isNetworkError(error)) break;
				// A ticket the server rejects (deleted profile, no items) would block the queue forever.
				console.error("Kitchen ticket rejected", payload, error);
				setQueue(getQueue().filter((p) => p.client_uuid !== payload.client_uuid));
			}
		}
	} finally {
		flushing = false;
	}
	if (sent) showInfo(__("{0} kitchen ticket(s) sent after reconnecting", [sent]));
	return sent;
}

let flushTimer: ReturnType<typeof setInterval> | null = null;

export function startKitchenQueue(): void {
	if (flushTimer) return;
	window.addEventListener("online", () => void flushKitchenQueue());
	flushTimer = setInterval(() => void flushKitchenQueue(), 20000);
	void flushKitchenQueue();
}

// ---------------------------------------------------------------- stations cache (for offline printing)

interface StationInfo {
	name: string;
	label?: string;
	print_mode: string;
	copies: number;
	is_default?: number;
	printer_ip?: string;
	printer_port?: number;
	paper_width?: string;
	/** Item groups the section takes (the till's branch), for routing tickets offline. */
	groups?: string[];
}

export async function refreshStationCache(posProfile?: string | null): Promise<StationInfo[]> {
	try {
		// For a till: its branch's sections, each with its printer there and its item groups.
		const stations = await call<StationInfo[]>(
			"xpos.api.kitchen.get_kitchen_stations",
			posProfile ? { pos_profile: posProfile } : {},
		);
		writeJson(STATIONS_KEY, stations || []);
		void refreshLanScreens(posProfile);
		return stations || [];
	} catch {
		return readJson<StationInfo[]>(STATIONS_KEY, []);
	}
}

function cashierPrintsOffline(): boolean {
	return readJson<StationInfo[]>(STATIONS_KEY, []).some((s) => s.print_mode === "Cashier Device");
}

// ---------------------------------------------------------------- sending

export interface SendOptions {
	profile: ProfileLike | null;
	cart: CartLike;
	cashier?: string;
	orderType?: OrderType;
	tableNo?: string;
	/** No "nothing new" message and no success toast (automatic sends on payment / draft). */
	silent?: boolean;
	/** The receipt's number of the paid order. */
	orderNo?: string;
}

export async function sendToKitchen(options: SendOptions): Promise<KitchenTicket[] | "queued" | null> {
	const { profile, cart } = options;
	if (!kitchenEnabled(profile) || !profile?.name) return null;

	const ref = currentOrderRef(cart);
	await syncSentFromServer(ref);
	const sentBefore = getSent(ref);
	const rows = buildKitchenDelta(cart.items, sentBefore);
	// Nothing of this order went to the kitchen before: the whole order (else a change).
	const first = !Object.values(sentBefore || {}).some((q) => Number(q) > 0);
	if (!rows.length) {
		if (!options.silent) showInfo(__("Nothing new to send to the kitchen"));
		return null;
	}

	const payload: KitchenPayload = {
		client_uuid: uuid(),
		pos_profile: profile.name,
		order_ref: ref,
		order_type: (options.orderType || cart.effectiveOrderType || defaultOrderType(profile)) as OrderType,
		table_no: options.tableNo || cart.xposTable || "",
		// The walk-in default says nothing to the kitchen; a named customer does.
		customer_name:
			cart.customerName && cart.customerName !== String(profile.customer || "")
				? cart.customerName
				: "",
		notes: [pickupLine(cart), cart.orderNotes || ""].filter(Boolean).join(" · "),
		cashier: options.cashier || "",
		source: "POS",
		items: rows,
		order_no: options.orderNo || "",
	};
	// Recorded before the request so a double tap cannot send the same rows twice.
	addSent(ref, rows);

	if (navigator.onLine) {
		try {
			const tickets = await call<KitchenTicket[]>("xpos.api.kitchen.submit_kitchen_order", {
				data: JSON.stringify(payload),
			});
			const toPrint = (tickets || []).filter((t) => t.print_mode === "Cashier Device");
			if (toPrint.length) printKitchenTickets(toPrint);
			pushToScreens(tickets || []);
			packingFor(profile, payload, rows, first, (tickets || []).find((t) => t.ticket_no)?.ticket_no);
			if (!options.silent) {
				const numbers = [...new Set((tickets || []).map((t) => t.ticket_no))].join(", ");
				showSuccess(__("Sent to kitchen — ticket #{0}", [numbers]));
			}
			return tickets || [];
		} catch (error) {
			if (!isNetworkError(error)) {
				addSent(
					ref,
					rows.map((r) => ({ ...r, qty: -r.qty })),
				);
				showError(__("Could not send to kitchen: {0}", [errorText(error)]));
				return null;
			}
		}
	}

	// No internet and no invoice number yet (a kitchen send before paying): a running number of
	// this computer for the day, so the ticket and the screens never show "#—".
	if (!payload.order_no) payload.order_no = `K${nextLocalTicketNo()}`;
	setQueue([...getQueue(), { ...payload, queued_at: new Date().toISOString() }]);
	const offline = localTickets(payload);
	if (cashierPrintsOffline()) {
		printKitchenTickets(offline.filter((t) => t.print_mode === "Cashier Device"));
	}
	// The screens on the shop network get the order even without internet.
	pushToScreens(offline);
	packingFor(profile, payload, rows, first, offline.find((t) => t.ticket_no)?.ticket_no);
	if (!options.silent) showInfo(__("Offline: the kitchen ticket will be sent when the connection returns"));
	return "queued";
}

/** The packing paper with the kitchen ticket (in the background: the cashier goes on). */
function packingFor(profile: ProfileLike | null, payload: KitchenPayload, rows: KitchenRow[], first: boolean, ticketNo?: number) {
	void import("@/services/packing")
		.then(({ printPackingWithKitchen }) =>
			printPackingWithKitchen(
				profile as never,
				{ ticketNo, invoice: payload.order_no, orderType: payload.order_type, table: payload.table_no, customer: payload.customer_name, notes: payload.notes, first },
				rows.map((r) => ({ item_name: r.item_name, qty: Number(r.qty) || 0, notes: r.notes })),
			),
		)
		.catch((e) => console.error("Packing paper failed", e));
}

/**
 * The kitchen paper of an order printed again (orders screen): the same sections and printers as a
 * send, marked "printed again"; the kitchen screens and the server get nothing new.
 */
export function reprintKitchen(
	profile: ProfileLike | null,
	order: { ref: string; orderNo: string; orderType?: string; table?: string; customer?: string; cashier?: string; notes?: string; items: KitchenRow[] },
): boolean {
	if (!profile?.name || !order.items.length) return false;
	const payload: KitchenPayload = {
		client_uuid: uuid(),
		pos_profile: profile.name,
		order_ref: order.ref,
		order_type: (order.orderType || defaultOrderType(profile)) as OrderType,
		table_no: order.table || "",
		customer_name: order.customer || "",
		notes: order.notes || "",
		cashier: order.cashier || "",
		source: "POS",
		items: order.items.filter((r) => Number(r.qty) > 0),
		order_no: order.orderNo || "",
	};
	const tickets = localTickets(payload)
		.filter((t) => t.print_mode !== "None")
		.map((t) => ({ ...t, reprint: true }));
	if (!tickets.length) return false;
	printKitchenTickets(tickets);
	return true;
}

/** Screens on the shop network get these tickets (for tickets made by the server). */
export function pushToScreensPublic(tickets: KitchenTicket[]): void {
	pushToScreens(tickets);
}

/**
 * An active order deleted (with approval): the kitchen gets a cancellation of everything it had
 * for it, through the same path as any send (printers, screens, offline queue).
 */
export async function cancelOrderInKitchen(
	profile: ProfileLike | null,
	ref: string,
	meta: { orderType?: string; table?: string; customerName?: string; cashier?: string },
): Promise<void> {
	if (!profile || !kitchenEnabled(profile) || !ref) return;
	if (!Object.keys(getSent(ref)).length && !ref.startsWith("LOCAL-HELD-")) {
		// Never opened here: what it had (as read before the internet dropped) counts as sent.
		try {
			const details = await call<{ items?: CartItem[] }>("xpos.api.invoices.get_invoice_details", { invoice_name: ref });
			seedSentForPlaced(ref, (details?.items || []) as CartItem[]);
		} catch {
			return;
		}
	}
	await sendToKitchen({
		profile,
		cart: {
			items: [],
			currentDraftName: ref,
			customerName: meta.customerName || "",
			orderNotes: "",
			effectiveOrderType: meta.orderType || "",
			xposTable: meta.table || "",
		},
		cashier: meta.cashier || "",
		silent: true,
	}).catch(() => null);
}

function nextLocalTicketNo(): number {
	const day = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
	const kept = readJson<{ day: string; n: number }>("xpos_local_ticket_no", { day, n: 0 });
	const n = (kept.day === day ? kept.n : 0) + 1;
	try {
		localStorage.setItem("xpos_local_ticket_no", JSON.stringify({ day, n }));
	} catch {
		/* full */
	}
	return n;
}

function errorText(error: unknown): string {
	if (error instanceof Error) return error.message;
	if (typeof error === "string") return error;
	return __("Unknown error");
}

/** Offline: split the rows by the cached sections' item groups, each on its own printer. */
function localTickets(payload: KitchenPayload): KitchenTicket[] {
	const stations = readJson<StationInfo[]>(STATIONS_KEY, []);
	if (!stations.some((s) => (s.groups || []).length)) return [localTicket(payload)];
	const main = stations.find((s) => s.is_default) || stations[0];
	// A group claimed by the main section and another goes to the other one (as on the server).
	const ordered = [...stations.filter((s) => !s.is_default), ...stations.filter((s) => s.is_default)];
	const bySection = new Map<string, KitchenRow[]>();
	for (const row of payload.items) {
		const section = ordered.find((s) => row.item_group && (s.groups || []).includes(row.item_group)) || main;
		bySection.set(section.name, [...(bySection.get(section.name) || []), row]);
	}
	return [...bySection.entries()].map(([name, rows]) => {
		const s = stations.find((x) => x.name === name)!;
		return {
			...localTicket({ ...payload, items: rows }),
			// The id the server gives this ticket's row when the queue is sent (client_uuid:section).
			name: `${payload.client_uuid}:${name}`.slice(0, 140),
			kitchen_station: name,
			station_label: s.label || name,
			print_mode: s.print_mode === "None" ? "None" : "Cashier Device",
			printer_ip: s.printer_ip || "",
			printer_port: s.printer_port || 9100,
			paper_width: s.paper_width || "80mm",
			copies: s.copies || 1,
		};
	});
}

function localTicket(payload: KitchenPayload): KitchenTicket {
	// Offline the server cannot route the ticket; it prints on the default station's printer.
	const stations = readJson<StationInfo[]>(STATIONS_KEY, []);
	const station = stations.find((s) => s.is_default) || stations[0];
	return {
		printer_ip: station?.printer_ip || "",
		printer_port: station?.printer_port || 9100,
		paper_width: station?.paper_width || "80mm",
		name: `${payload.client_uuid}:${station?.name || ""}`.slice(0, 140),
		ticket_no: 0,
		order_no: payload.order_no || "",
		status: "New",
		kitchen_station: __("Kitchen"),
		print_mode: "Cashier Device",
		copies: 1,
		order_type: payload.order_type,
		table_no: payload.table_no,
		customer_name: payload.customer_name,
		notes: payload.notes,
		order_ref: payload.order_ref,
		cashier: payload.cashier,
		is_cancellation: payload.items.every((r) => r.qty < 0) ? 1 : 0,
		printed: 0,
		creation: new Date().toISOString(),
		items: payload.items,
	};
}

// ---------------------------------------------------------------- printing

const ORDER_TYPE_LABELS: Record<string, string> = {
	Takeaway: "Takeaway",
	Delivery: "Delivery",
	"Dine In": "Dine In",
};

function escapeHtml(value: unknown): string {
	return String(value ?? "")
		.replace(/&/g, "&amp;")
		.replace(/</g, "&lt;")
		.replace(/>/g, "&gt;")
		.replace(/"/g, "&quot;");
}

function formatQty(qty: number): string {
	const abs = Math.abs(qty);
	return Number.isInteger(abs) ? String(abs) : abs.toFixed(2).replace(/\.?0+$/, "");
}

function formatTime(value: string): string {
	const date = new Date(value.includes("T") ? value : value.replace(" ", "T"));
	if (Number.isNaN(date.getTime())) return value;
	return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function ticketBody(ticket: KitchenTicket): string {
	const rows = ticket.items
		.map((row) => {
			const cancelled = row.qty < 0;
			return `<tr class="${cancelled ? "cancel" : ""}">
				<td class="qty">${cancelled ? "−" : ""}${formatQty(row.qty)}</td>
				<td class="name">${escapeHtml(row.item_name)}${cancelled ? ` <b>(${escapeHtml(__("CANCEL"))})</b>` : ""}
				${row.notes ? `<div class="note">» ${escapeHtml(row.notes)}</div>` : ""}</td>
			</tr>`;
		})
		.join("");
	// A pickup: "🕒 Pickup from the branch 10:30 PM" in place of "Takeaway" (it led the notes).
	const pickupHead = `🕒 ${__("Pickup from the branch")}`;
	let notes = ticket.notes || "";
	let typeLabel = ticket.order_type ? __(ORDER_TYPE_LABELS[ticket.order_type] || ticket.order_type) : "";
	if (notes.startsWith(pickupHead)) {
		const cut = notes.indexOf(" · ");
		typeLabel = cut >= 0 ? notes.slice(0, cut) : notes;
		notes = cut >= 0 ? notes.slice(cut + 3) : "";
	}
	const meta = [
		typeLabel ? escapeHtml(typeLabel) : "",
		ticket.table_no ? `${escapeHtml(__("Table"))}: ${escapeHtml(ticket.table_no)}` : "",
	]
		.filter(Boolean)
		.join(" — ");
	return `<section class="ticket">
		<div class="station">${escapeHtml(ticket.station_label || ticket.kitchen_station)}</div>
		${ticket.is_cancellation ? `<div class="banner">${escapeHtml(__("CANCELLATION"))}</div>` : ""}
		${ticket.reprint ? `<div class="banner">${escapeHtml(__("PRINTED AGAIN"))}</div>` : ""}
		<div class="no">#${escapeHtml(orderNumber(ticket).big)}${orderNumber(ticket).small ? `<span class="pre">${escapeHtml(orderNumber(ticket).small)}</span>` : ""}</div>
		${meta ? `<div class="meta">${meta}</div>` : ""}
		${ticket.customer_name ? `<div class="meta">${escapeHtml(ticket.customer_name)}</div>` : ""}
		<div class="time">${escapeHtml(formatTime(ticket.creation))}${ticket.cashier ? " · " + escapeHtml(ticket.cashier) : ""}</div>
		<table>${rows}</table>
		${notes ? `<div class="order-note">${escapeHtml(notes)}</div>` : ""}
	</section>`;
}

export function buildKitchenTicketsHtml(tickets: KitchenTicket[]): string {
	const sections: string[] = [];
	for (const ticket of tickets) {
		const copies = Math.max(1, Number(ticket.copies) || 1);
		for (let i = 0; i < copies; i++) sections.push(ticketBody(ticket));
	}
	return `<!doctype html><html dir="auto"><head><meta charset="utf-8"><title>KOT</title>
	<style>
		@page { size: 80mm auto; margin: 2mm; }
		* { box-sizing: border-box; }
		body { font-family: Tahoma, "Segoe UI", Arial, sans-serif; margin: 0; color: #000; width: 76mm; }
		.ticket { padding: 2mm 1mm 4mm; page-break-after: always; break-after: page; }
		.ticket:last-child { page-break-after: auto; break-after: auto; }
		.station { text-align: center; font-size: 13px; font-weight: bold; text-transform: uppercase; border-bottom: 1px dashed #000; padding-bottom: 2px; }
		.banner { text-align: center; font-size: 18px; font-weight: bold; background: #000; color: #fff; margin: 3px 0; padding: 2px; }
		.no { text-align: center; font-size: 34px; font-weight: bold; line-height: 1.1; margin: 4px 0 2px; }
		.no .pre { display: block; font-size: 11px; font-weight: normal; }
		.meta { text-align: center; font-size: 15px; font-weight: bold; }
		.time { text-align: center; font-size: 11px; margin-bottom: 4px; border-bottom: 1px dashed #000; padding-bottom: 4px; }
		table { width: 100%; border-collapse: collapse; }
		td { vertical-align: top; padding: 3px 0; font-size: 16px; border-bottom: 1px dotted #999; }
		td.qty { width: 12mm; font-weight: bold; font-size: 18px; text-align: center; }
		td.name { font-weight: bold; unicode-bidi: plaintext; text-align: start; }
		.note { font-weight: normal; font-size: 14px; margin-top: 1px; unicode-bidi: plaintext; }
		tr.cancel td { text-decoration: line-through; }
		tr.cancel td b { text-decoration: none; }
		.order-note { margin-top: 4px; border: 1px solid #000; padding: 3px; font-size: 14px; unicode-bidi: plaintext; }
	</style></head><body>${sections.join("")}</body></html>`;
}

export function printKitchenTickets(tickets: KitchenTicket[]): void {
	if (!tickets.length) return;
	// A printer typed on this device for the section wins over the server's.
	tickets = tickets.map((t) => {
		const own = stationOverride(t.kitchen_station);
		return own ? { ...t, printer_ip: own.ip, printer_port: own.port || 9100, paper_width: own.paper_width || t.paper_width } : t;
	});
	if (!canPrintToNetwork()) {
		printHtml(buildKitchenTicketsHtml(tickets));
		return;
	}
	const only = networkOnly();
	// Each station's tickets go to that station's IP printer; the rest use the print dialog.
	const byPrinter = new Map<string, KitchenTicket[]>();
	const dialog: KitchenTicket[] = [];
	for (const ticket of tickets) {
		if (ticket.printer_ip) {
			const key = `${ticket.printer_ip}:${ticket.printer_port || 9100}:${ticket.paper_width || "80mm"}`;
			byPrinter.set(key, [...(byPrinter.get(key) || []), ticket]);
		} else dialog.push(ticket);
	}
	for (const group of byPrinter.values()) {
		const first = group[0];
		printToNetwork(buildKitchenTicketsHtml(group), {
			ip: first.printer_ip!,
			port: first.printer_port,
			paper_width: first.paper_width,
		}).then((ok) => {
			if (!ok) {
				// Network printer only on this device: it waits for the printer (no print window).
				if (only) {
					void printNetworkOnly(buildKitchenTicketsHtml(group), { ip: first.printer_ip!, port: first.printer_port, paper_width: first.paper_width });
					return;
				}
				showError(__("Kitchen printer {0} did not answer; printing here instead", [first.printer_ip!]));
				printHtml(buildKitchenTicketsHtml(group));
			}
		});
	}
	// Sections without a printer of their own: the receipt printer when this device prints to the network only.
	if (dialog.length) {
		if (only) void printNetworkOnly(buildKitchenTicketsHtml(dialog));
		else printHtml(buildKitchenTicketsHtml(dialog));
	}
}
