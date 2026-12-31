/**
 * Active orders: dine-in and delivery orders that were placed (kitchen + priced bill) and are not
 * paid / out with a driver yet, and the online orders the cashier took.
 *
 * Nothing here disappears when the internet drops: while online the list and every order in it
 * are read every minute (each answer is kept on this computer by the api layer), so offline the
 * list still shows them and each one opens, takes additions and is paid; orders placed offline
 * live in this computer's database until they go up.
 */
import { useAuthStore } from "@/stores/authStore";
import { call } from "@/services/api";
import { isOnline } from "@/utils";
import { dbStamp } from "@/utils/dbTime";

export interface ActiveOrder {
	name: string;
	customer?: string;
	customer_name: string;
	grand_total: number;
	creation: string;
	xpos_order_type?: string;
	xpos_table?: string | null;
	xpos_source?: string | null;
	xpos_contact_phone?: string | null;
	xpos_delivery_address?: string | null;
	xpos_placed_by?: string | null;
	/** A pickup kept for later (not in the kitchen yet). */
	scheduled?: number;
	owner?: string | null;
	xpos_pickup?: number | null;
	xpos_pickup_at?: string | null;
	pos_notes?: string | null;
	/** Kept on this computer (placed or changed without internet). */
	local?: boolean;
	/** A staff meal sent to the kitchen (no money): handed over or taken off from the list. */
	staff_meal?: import("@/services/staffMealOrders").ServerMeal;
}

type Row = Record<string, any>;

const desk = () =>
	(window as unknown as { electronAPI?: { db?: { getPendingInvoices?: (s?: string) => Promise<unknown[]> } } }).electronAPI;

function parse(data: unknown): Row | null {
	let d: any = data;
	try {
		while (typeof d === "string") d = JSON.parse(d);
	} catch {
		return null;
	}
	return d && typeof d === "object" ? d : null;
}

/** Orders kept on this computer: placed/held offline (drafts), and server orders paid or sent
 *  out here while offline (so they leave the list). */
async function localState(profile: string): Promise<{ drafts: ActiveOrder[]; replaced: Set<string>; closed: Set<string> }> {
	const drafts: ActiveOrder[] = [];
	const replaced = new Set<string>();
	const closed = new Set<string>();
	const api = desk()?.db;
	if (!api?.getPendingInvoices) return { drafts, replaced, closed };
	const rows = ((await api.getPendingInvoices().catch(() => [])) || []) as Row[];
	for (const row of rows) {
		if (["deleted", "cancelled"].includes(String(row.status))) continue;
		const data = parse(row.data);
		// A paid sale stays on this computer after it went up: it still closes the order it paid.
		if (!["pending", "failed", "syncing"].includes(String(row.status))) {
			const name = data && !data.is_draft && typeof data.name === "string" && !data.name.startsWith("LOCAL") ? data.name : "";
			if (name) closed.add(name);
			continue;
		}
		if (!data || (data.pos_profile && data.pos_profile !== profile)) continue;
		const serverName = typeof data.name === "string" && !data.name.startsWith("LOCAL") ? data.name : "";
		if (!data.is_draft) {
			if (serverName) closed.add(serverName); // paid here offline
			continue;
		}
		if (!data.xpos_placed && !["Dine In", "Delivery"].includes(String(data.xpos_order_type || ""))) continue;
		if (serverName) replaced.add(serverName);
		drafts.push({
			name: `LOCAL-HELD-${row.id}`,
			customer: data.customer,
			customer_name: data.customer_name || row.customer_name || data.customer || "",
			grand_total: Number(row.grand_total) || 0,
			creation: dbStamp(row.created_at),
			xpos_order_type: data.xpos_order_type,
			xpos_table: data.xpos_table || null,
			xpos_source: data.xpos_source || null,
			xpos_contact_phone: data.xpos_contact_phone || null,
			xpos_delivery_address: data.xpos_delivery_address || null,
			xpos_pickup: data.xpos_pickup || 0,
			xpos_pickup_at: data.xpos_pickup_at || null,
			local: true,
		});
	}
	// Deleted here without internet (approved): gone from the list already.
	try {
		const { pendingActions } = await import("@/services/offlineActions");
		for (const a of pendingActions("active_delete")) closed.add(String(a.args.invoice));
	} catch {
		/* none */
	}
	// Sent out with a driver offline from a server order: it is out now.
	try {
		const out = JSON.parse(localStorage.getItem("xpos_local_out_orders") || "[]") as Row[];
		for (const o of out) if (typeof o.data?.name === "string") closed.add(o.data.name);
	} catch {
		/* none */
	}
	return { drafts, replaced, closed };
}

/** The signed-in user: the list read online is kept per user (a branch may keep each cashier to
 * their own orders, and without internet the last copy is shown). */
function me(): string {
	try {
		const u = useAuthStore().userName;
		return u && u !== "Guest" ? String(u) : "";
	} catch {
		return "";
	}
}

export async function fetchActiveOrders(profile: string): Promise<ActiveOrder[]> {
	if (!profile) return [];
	let server: ActiveOrder[] = [];
	try {
		// Offline this is the last list read online (kept by the api layer).
		server = (await call<ActiveOrder[]>("xpos.api.delivery.get_active_orders", { pos_profile: profile, for_user: me() })) || [];
	} catch {
		server = [];
	}
	const { drafts, replaced, closed } = await localState(profile);
	// No internet: a pickup kept for later (nobody took it yet) is hidden; it can't be taken here
	// now, and comes back with the connection.
	const { isOnline } = await import("@/utils");
	const online = isOnline();
	const fromServer = server.filter((o) => !replaced.has(o.name) && !closed.has(o.name) && (online || !o.scheduled));
	const meals = await mealOrders(profile);
	return [...fromServer, ...drafts, ...meals].sort((a, b) => String(a.creation).localeCompare(String(b.creation)));
}

/** Staff meals sent to the kitchen and not handed over yet. */
async function mealOrders(profile: string): Promise<ActiveOrder[]> {
	try {
		const { loadMeals, mealsNow, mealLabel, mealRef } = await import("@/services/staffMealOrders");
		return mealsNow(await loadMeals(profile)).sent.map((m) => ({
			name: mealRef(m.name),
			customer_name: mealLabel(m.employee_name),
			grand_total: 0,
			creation: String(m.sent_at || ""),
			xpos_order_type: "Staff meal",
			xpos_placed_by: m.sent_by || null,
			local: m.here,
			staff_meal: m,
		}));
	} catch {
		return [];
	}
}

let refreshing = false;
/** Online: read the list and each order in it, so all of them open without internet too. */
export async function refreshActiveOrders(profile: string | null | undefined): Promise<void> {
	if (!profile || refreshing || !isOnline()) return;
	refreshing = true;
	try {
		const list = (await call<ActiveOrder[]>("xpos.api.delivery.get_active_orders", { pos_profile: profile, for_user: me() })) || [];
		for (const o of list.slice(0, 120)) {
			if (!isOnline()) break;
			await call("xpos.api.invoices.get_invoice_details", { invoice_name: o.name }).catch(() => undefined);
		}
	} catch {
		/* offline or not allowed: the last copy stays */
	} finally {
		refreshing = false;
	}
}

/**
 * An order placed offline went up and got its server name: its kitchen record follows it, so
 * opening it from the server never resends what the kitchen already has.
 */
export async function followUploadedOrders(): Promise<void> {
	const api = (window as unknown as { electronAPI?: { db?: { getPendingInvoice?: (id: number) => Promise<Row | null> } } })
		.electronAPI?.db;
	if (!api?.getPendingInvoice) return;
	const prefix = "xpos_kot_sent:LOCAL-HELD-";
	for (const key of Object.keys(localStorage)) {
		if (!key.startsWith(prefix)) continue;
		const id = Number(key.slice(prefix.length));
		if (!id) continue;
		const row = await api.getPendingInvoice(id).catch(() => null);
		const serverName = row?.server_name ? String(row.server_name) : "";
		if (!row) {
			localStorage.removeItem(key); // gone (paid / sent out): nothing to follow
			continue;
		}
		if (!serverName) continue;
		const { mergeSentRecords } = await import("@/services/kitchen");
		mergeSentRecords(`LOCAL-HELD-${id}`, serverName);
		if (isOnline()) {
			await call("xpos.api.kitchen.link_order_ref", { old_ref: `LOCAL-HELD-${id}`, new_ref: serverName }).catch(() => undefined);
		}
	}
}


/** This cashier's active orders still open (the shift does not close while there are any). */
export async function myOpenActiveOrders(profile: string, user: string): Promise<ActiveOrder[]> {
	const list = await fetchActiveOrders(profile);
	// A pickup kept for later stays for the next shift (it comes up at its time): it never holds
	// a shift open.
	return list.filter((o) => !o.scheduled && (o.local || (o.xpos_placed_by || o.owner) === user));
}
