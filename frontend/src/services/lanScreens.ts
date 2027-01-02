/**
 * Kitchen and packing screens on the shop network (desktop program only).
 *
 * The owner makes a computer a kitchen screen (of one section) or the packing screen in Other
 * settings > Printers. The branch's cashiers then send every ticket straight to it, like to a
 * network printer, so the screens keep working without internet. Its address needn't be typed:
 * the cashier finds it on the shop network (electron/screens/discovery.ts), and a typed address
 * stays first. The screen keeps the times of Start / Ready / Handed over and uploads them to the
 * server when it can.
 */
import { call } from "@/services/api";
import { isElectron } from "@/services/electronBridge";
import type { KitchenTicket } from "@/services/kitchen";

export interface Target {
	ip: string;
	port: number;
	device?: string;
	found?: string[];
}

export interface DeviceRole {
	kind: "" | "Kitchen" | "Packing";
	station?: string;
	label?: string;
	branch?: string;
	key?: string;
	port?: number;
	sections?: Record<string, Target[]>;
	packing?: Target[];
}

interface LanMap {
	key: string;
	branch?: string;
	sections: Record<string, Target[]>;
	packing: Target[];
}

interface QueueItem {
	target: Target;
	tickets: Record<string, unknown>[];
	key: string;
	branch?: string;
	at: number;
	tries: number;
}

const ROLE_KEY = "xpos_device_role";
const LAN_KEY = "xpos_lan_screens";
const QUEUE_KEY = "xpos_screen_queue";
const DROP_AFTER_MS = 2 * 24 * 3600_000;

function read<T>(key: string, fallback: T): T {
	try {
		return (JSON.parse(localStorage.getItem(key) || "null") as T) ?? fallback;
	} catch {
		return fallback;
	}
}
function write(key: string, value: unknown): void {
	try {
		localStorage.setItem(key, JSON.stringify(value));
	} catch {
		/* storage full or blocked */
	}
}

function api() {
	return window.electronAPI?.screen;
}

// ---------------------------------------------------------------- this computer as a screen

export function deviceRole(): DeviceRole {
	return isElectron() ? read<DeviceRole>(ROLE_KEY, { kind: "" }) : { kind: "" };
}

/** True on a computer the owner made a kitchen / packing screen: it shows only that screen. */
export function isScreenDevice(): boolean {
	return !!api() && !!deviceRole().kind;
}

/** Ask the server what this computer is (kept for when the internet is down). */
export async function refreshDeviceRole(): Promise<DeviceRole> {
	if (!isElectron() || !api()) return { kind: "" };
	try {
		const role = (await call<DeviceRole>("xpos.api.kitchen_setup.my_device")) || { kind: "" };
		write(ROLE_KEY, role);
		await api()!.configure(role as unknown as Record<string, unknown>);
		return role;
	} catch {
		return deviceRole();
	}
}

/** The screen uploads what happened (with the times) whenever the server answers. */
export async function uploadScreenEvents(): Promise<void> {
	const screen = api();
	if (!screen || !isScreenDevice()) return;
	const events = await screen.events();
	if (!events.length) return;
	try {
		const res = await call<{ done: string[] }>("xpos.api.kitchen_setup.screen_events", { events: JSON.stringify(events) });
		if (res?.done?.length) await screen.eventsDone(res.done);
	} catch {
		/* offline: next time */
	}
}

/** The screen tells the server its addresses on the shop network (a help for the cashiers). */
let lastHere = 0;
async function tellWhereIAm(): Promise<void> {
	const screen = api();
	if (!screen?.myAddresses || !isScreenDevice() || Date.now() - lastHere < 5 * 60_000) return;
	try {
		const addresses = await screen.myAddresses();
		await call("xpos.api.kitchen_setup.screen_here", { addresses: JSON.stringify(addresses) });
		lastHere = Date.now();
	} catch {
		/* offline: next time */
	}
}

let uploadTimer: ReturnType<typeof setInterval> | null = null;
export function startScreenUploads(): void {
	if (uploadTimer || !isScreenDevice()) return;
	uploadTimer = setInterval(() => {
		void uploadScreenEvents();
		void tellWhereIAm();
	}, 20_000);
	void uploadScreenEvents();
	void tellWhereIAm();
}

// ---------------------------------------------------------------- the cashier sending to screens

/** The branch's screens for this till (kept for when the internet is down). */
export async function refreshLanScreens(posProfile?: string | null): Promise<void> {
	if (!isElectron() || !posProfile) return;
	try {
		write(LAN_KEY, await call<LanMap>("xpos.api.kitchen_setup.lan_screens", { pos_profile: posProfile }));
	} catch {
		/* keep the last one */
	}
}

/** What a screen needs of a ticket (no prices, no printer). */
function forScreen(t: KitchenTicket): Record<string, unknown> {
	return {
		id: t.name,
		order_no: t.order_no || "",
		ticket_no: t.ticket_no || 0,
		kitchen_station: t.kitchen_station,
		station_label: t.station_label || t.kitchen_station,
		order_type: t.order_type || "",
		table_no: t.table_no || "",
		customer_name: t.customer_name || "",
		notes: t.notes || "",
		cashier: t.cashier || "",
		is_cancellation: t.is_cancellation || 0,
		items: (t.items || []).map((r) => ({ item_name: r.item_name, qty: r.qty, notes: r.notes || "" })),
		status: "New",
		creation: localNow(),
	};
}

function localNow(): string {
	const d = new Date();
	const p = (n: number) => String(n).padStart(2, "0");
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

/** Send tickets to the screens of their sections and to the packing screen. */
export function pushToScreens(tickets: KitchenTicket[]): void {
	const lan = read<LanMap | null>(LAN_KEY, null);
	if (!api() || !lan?.key || !tickets.length) return;
	const byTarget = new Map<string, { target: Target; tickets: Record<string, unknown>[] }>();
	const add = (target: Target, t: KitchenTicket) => {
		const k = target.device || `${target.ip}:${target.port}`;
		const entry = byTarget.get(k) || { target, tickets: [] };
		entry.tickets.push(forScreen(t));
		byTarget.set(k, entry);
	};
	for (const t of tickets) {
		for (const target of lan.sections?.[t.kitchen_station] || []) add(target, t);
		for (const target of lan.packing || []) add(target, t);
	}
	if (!byTarget.size) return;
	const queue = read<QueueItem[]>(QUEUE_KEY, []);
	for (const { target, tickets: list } of byTarget.values()) queue.push({ target, tickets: list, key: lan.key, branch: lan.branch, at: Date.now(), tries: 0 });
	write(QUEUE_KEY, queue);
	void flushScreenQueue();
}

let flushing = false;
/** Deliver what is waiting; a screen that is off gets it when it is back. */
export async function flushScreenQueue(): Promise<void> {
	const screen = api();
	if (!screen || flushing) return;
	flushing = true;
	try {
		const queue = read<QueueItem[]>(QUEUE_KEY, []);
		if (!queue.length) return;
		const left: QueueItem[] = [];
		const down = new Set<string>();
		const lanBranch = read<LanMap | null>(LAN_KEY, null)?.branch;
		for (const item of queue) {
			const k = item.target.device || `${item.target.ip}:${item.target.port}`;
			if (Date.now() - item.at > DROP_AFTER_MS) continue;
			if (down.has(k)) {
				left.push(item);
				continue;
			}
			// Fresh addresses from the latest map (the screen may have been found elsewhere).
			const fresh = findTarget(item.target);
			const ok = await screen.send(fresh, item.tickets, item.key, item.branch || lanBranch).catch(() => false);
			if (!ok) {
				down.add(k);
				left.push({ ...item, tries: item.tries + 1 });
			}
		}
		// Items added while sending are kept too.
		const added = read<QueueItem[]>(QUEUE_KEY, []).slice(queue.length);
		write(QUEUE_KEY, [...left, ...added]);
	} finally {
		flushing = false;
	}
}

/** The same screen in the latest map (its typed / reported addresses may have changed). */
function findTarget(t: Target): Target {
	if (!t.device) return t;
	const lan = read<LanMap | null>(LAN_KEY, null);
	const all = [...Object.values(lan?.sections || {}).flat(), ...(lan?.packing || [])];
	return all.find((x) => x.device === t.device) || t;
}

let queueTimer: ReturnType<typeof setInterval> | null = null;
export function startScreenQueue(): void {
	if (queueTimer || !api()) return;
	queueTimer = setInterval(() => void flushScreenQueue(), 15_000);
	void flushScreenQueue();
}

// ---------------------------------------------------------------- the order number

/** The receipt's number split for calling out: the last digits big, the rest (device code) small. */
export function orderNumber(t: { order_no?: string | null; ticket_no?: number | null }): { big: string; small: string } {
	const raw = String(t.order_no || "").trim();
	if (!raw) return { big: t.ticket_no ? String(t.ticket_no) : "—", small: "" };
	const m = raw.match(/^(.*?)[-#/ ]*0*(\d+)$/);
	if (!m) return { big: raw, small: "" };
	return { big: m[2] || "0", small: m[1].replace(/^LOCAL$/, "") };
}
