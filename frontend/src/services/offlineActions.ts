/**
 * Things the cashier did without internet that the server must get later (desktop program):
 * a payout from the drawer, a staff meal handed over. Kept on this computer (localStorage, so they
 * survive a restart) and sent, in order, when the server answers again. A payout of a shift opened
 * without internet waits until that shift is on the server.
 */
import { call } from "@/services/api";
import { isNetworkError } from "@/utils";
import { useAuthStore } from "@/stores/authStore";

const KEY = "xpos_offline_actions";

export interface OfflineAction {
	id: string;
	kind: "payout" | "staff_meal" | "driver_settle" | "driver_return" | "active_edit" | "active_delete" | "invoice_unlock" | "drawer_count" | "meal_send" | "meal_give" | "meal_return" | "address_save" | "order_return";
	method: string;
	args: Record<string, unknown>;
	/** The shift on this computer (a payout belongs to it). */
	local_shift?: string;
	amount?: number;
	label?: string;
	at: string;
	errors?: number;
	last_error?: string;
	/** Who did it: sent only while that user is signed in (the server checks it is their shift). */
	user?: string;
}

function currentUser(): string {
	try {
		const u = useAuthStore().userName;
		return u && u !== "Guest" ? String(u) : "";
	} catch {
		return "";
	}
}

function read(): OfflineAction[] {
	try {
		return JSON.parse(localStorage.getItem(KEY) || "[]");
	} catch {
		return [];
	}
}
function write(list: OfflineAction[]) {
	try {
		localStorage.setItem(KEY, JSON.stringify(list));
	} catch {
		/* storage full */
	}
}

export function localNow(): string {
	const d = new Date();
	const p = (n: number) => String(n).padStart(2, "0");
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

export function queueAction(action: Omit<OfflineAction, "id" | "at">): OfflineAction {
	const full: OfflineAction = { ...action, id: crypto.randomUUID(), at: localNow(), user: action.user || currentUser() || undefined };
	write([...read(), full]);
	return full;
}

export function pendingActions(kind?: OfflineAction["kind"], localShift?: string): OfflineAction[] {
	return read().filter((a) => (!kind || a.kind === kind) && (!localShift || a.local_shift === localShift));
}

/** Payouts of this shift still waiting for the server (they leave the drawer already). */
export function pendingPayoutTotal(localShift: string): number {
	return pendingActions("payout", localShift).reduce((s, a) => s + (Number(a.amount) || 0), 0);
}

/** What happened to a waiting action goes to the till's log file (so a stuck one can be traced). */
function note(text: string): void {
	try {
		void window.electronAPI?.db?.logWarning?.(`[offline actions] ${text}`)?.catch?.(() => undefined);
	} catch {
		/* no log */
	}
}

/** Money and returns keep trying (about a day and a half): a server fault must not lose them. */
const MONEY = new Set<OfflineAction["kind"]>(["order_return", "payout", "driver_settle", "driver_return", "drawer_count"]);

let flushing = false;
export async function flushOfflineActions(): Promise<void> {
	if (flushing) return;
	flushing = true;
	try {
		const list = read();
		if (!list.length) return;
		const left: OfflineAction[] = [];
		let offline = false;
		const me = currentUser();
		let sentAny = false;
		for (const a of list) {
			// Another cashier's action waits until they sign in again (sent as them, never refused
			// and dropped under someone else).
			if (offline || (a.user && me && a.user !== me)) {
				if (!offline) note(`waits for ${a.user} to sign in (${a.kind}, now ${me})`);
				left.push(a);
				continue;
			}
			const args = JSON.parse(JSON.stringify(a.args)) as Record<string, any>;
			if (a.local_shift) {
				const server = await window.electronAPI?.serverShiftName?.(a.local_shift).catch(() => null);
				if (!server) {
					note(`waits: shift ${a.local_shift} not on the server yet (${a.kind})`);
					left.push(a); // its shift is not on the server yet
					continue;
				}
				if ("pos_opening_shift" in args) args.pos_opening_shift = server;
				if (args.payload) {
					const payload = typeof args.payload === "string" ? JSON.parse(args.payload) : args.payload;
					payload.pos_opening_shift = server;
					args.payload = JSON.stringify(payload);
				}
			}
			try {
				await call(a.method, args);
				note(`sent: ${a.kind} ${a.label || ""}`);
				sentAny = true;
			} catch (error) {
				if (isNetworkError(error)) {
					offline = true;
					left.push(a);
				} else {
					note(`refused (${(a.errors || 0) + 1}): ${a.kind} ${a.method}: ${String((error as Error)?.message || error).slice(0, 300)}`);
				}
				if (isNetworkError(error)) {
					/* kept above */
				} else if ((a.errors || 0) < 20 || (MONEY.has(a.kind) && (a.errors || 0) < 2000)) {
					// A return keeps trying (its order may still be on its way to the server).
					left.push({ ...a, errors: (a.errors || 0) + 1, last_error: String((error as Error)?.message || error).slice(0, 300) });
				}
			}
		}
		// Anything added while sending stays too.
		const added = read().slice(list.length);
		write([...left, ...added]);
		// The server has more of this shift now: its figures are read again (for a closing offline).
		if (sentAny) window.dispatchEvent(new CustomEvent("xpos:offline-actions-sent"));
	} finally {
		flushing = false;
	}
}

let timer: ReturnType<typeof setInterval> | null = null;
export function startOfflineActions(): void {
	if (timer) return;
	const run = async () => {
		await flushOfflineActions();
		const { pushLocalOutOrders } = await import("@/services/offlineDrivers");
		await pushLocalOutOrders();
	};
	timer = setInterval(() => void run(), 60_000);
	window.addEventListener("online", () => void run());
	void run();
}
