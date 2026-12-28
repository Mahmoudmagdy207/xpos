/**
 * A light reminder before a customer comes for a pickup order: one note on the screen, a few
 * minutes before the time they chose (the branch sets how many). It never stops the cashier.
 */
import { showInfo } from "@/services/api";
import { __ } from "@/lib/translate";

const KEY = "xpos_pickup_reminded";
let timer: ReturnType<typeof setInterval> | null = null;

function reminded(): Record<string, number> {
	try {
		return JSON.parse(localStorage.getItem(KEY) || "{}") as Record<string, number>;
	} catch {
		return {};
	}
}

/** The orders to remind of now (due within `minutes`, not reminded yet, not long past). */
export function dueForReminder(
	orders: { name: string; xpos_order_type?: string; xpos_pickup?: number | null; xpos_pickup_at?: string | null }[],
	minutes: number,
	now = Date.now(),
	done: Record<string, number> = {},
): typeof orders {
	return orders.filter((o) => {
		if (!Number(o.xpos_pickup || 0) || o.xpos_order_type !== "Takeaway" || done[o.name]) return false;
		const t = Date.parse(String(o.xpos_pickup_at || "").replace(" ", "T"));
		if (!Number.isFinite(t)) return false;
		const left = (t - now) / 60000;
		return left <= minutes && left > -30;
	});
}

async function check(profile: () => string | null | undefined, minutes: () => number) {
	const name = profile();
	if (!name) return;
	const { fetchActiveOrders } = await import("@/services/activeOrders");
	const list = await fetchActiveOrders(name).catch(() => []);
	const done = reminded();
	const due = dueForReminder(list, minutes(), Date.now(), done);
	for (const o of due) {
		const at = new Date(Date.parse(String(o.xpos_pickup_at).replace(" ", "T"))).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
		const who = (o as { customer_name?: string }).customer_name || "";
		showInfo(__("🕒 {0} comes for the order at {1}: get it ready.", [who, at]));
		done[o.name] = Date.now();
	}
	// Pickups kept for later on this computer without internet: say when one should be opened.
	for (const o of await localScheduledDue(name, done)) {
		showInfo(__("🕒 Pickup at {0} for {1}: open it from the saved drafts and send it to the kitchen", [o.at, o.who]));
		done[o.key] = Date.now();
		due.push({ name: o.key });
	}
	if (due.length) {
		// Forget reminders older than two days.
		for (const [k, v] of Object.entries(done)) if (Date.now() - v > 2 * 86400000) delete done[k];
		localStorage.setItem(KEY, JSON.stringify(done));
	}
}

async function localScheduledDue(profile: string, done: Record<string, number>): Promise<{ key: string; at: string; who: string }[]> {
	const api = (window as unknown as { electronAPI?: { db?: { getPendingInvoices?: () => Promise<unknown[]> } } }).electronAPI?.db;
	if (!api?.getPendingInvoices) return [];
	const { usePosStore } = await import("@/stores/posStore");
	const { showBefore } = await import("@/services/pickupSchedule");
	const before = showBefore(usePosStore().posProfile as Record<string, unknown> | null);
	const out: { key: string; at: string; who: string }[] = [];
	for (const row of ((await api.getPendingInvoices().catch(() => [])) || []) as Record<string, unknown>[]) {
		if (!["pending", "failed"].includes(String(row.status))) continue;
		let d: Record<string, unknown> | null = null;
		try {
			d = typeof row.data === "string" ? JSON.parse(row.data) : (row.data as Record<string, unknown>);
		} catch {
			d = null;
		}
		if (!d || !d.is_draft || d.xpos_placed || !Number(d.xpos_pickup || 0) || (d.pos_profile && d.pos_profile !== profile)) continue;
		const t = Date.parse(String(d.xpos_pickup_at || "").replace(" ", "T"));
		const key = `LOCAL-HELD-${row.id}`;
		if (!Number.isFinite(t) || done[key] || t - before * 60_000 > Date.now()) continue;
		out.push({ key, at: new Date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }), who: String(row.customer_name || d.customer || "") });
	}
	return out;
}

export function startPickupReminder(profile: () => string | null | undefined, minutes: () => number): void {
	if (timer) return;
	timer = setInterval(() => void check(profile, minutes).catch(() => undefined), 60_000);
}
