/**
 * Shift closings made while the server could not be reached.
 *
 * The cashier counts the drawer and closes the shift as usual; the count is kept on this device
 * (localStorage, so it survives restarts) and sent once the server answers again, after the
 * shift's offline sales have gone up. The server works out right / short / over then, from the
 * synced sales, so nothing about the expected amount is ever decided on the device.
 */
import { call, showInfo, showSuccess } from "@/services/api";
import __ from "@/lib/translate";

const KEY = "xpos_pending_closings";
const RETRY_MS = 60_000;

export interface PendingClosing {
	local_id: string;
	opening_shift: string;
	pos_profile?: string;
	closing_details: Record<string, unknown>[];
	closed_at: string;
	user?: string;
}

export function getPendingClosings(): PendingClosing[] {
	try {
		return JSON.parse(localStorage.getItem(KEY) || "[]");
	} catch {
		return [];
	}
}

function save(list: PendingClosing[]) {
	try {
		localStorage.setItem(KEY, JSON.stringify(list));
	} catch {
		/* storage full or blocked: the closing stays in memory for this session */
	}
}

export function queueClosing(entry: Omit<PendingClosing, "local_id" | "closed_at">): PendingClosing {
	const item: PendingClosing = {
		...entry,
		local_id: `close-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
		closed_at: new Date().toISOString(),
	};
	const list = getPendingClosings().filter((c) => c.opening_shift !== entry.opening_shift);
	list.push(item);
	save(list);
	return item;
}

let syncing = false;

/** Send queued closings, oldest first, once this device's offline sales are all on the server. */
export async function syncPendingClosings(): Promise<void> {
	const list = getPendingClosings();
	if (!list.length || syncing || !navigator.onLine) return;
	syncing = true;
	try {
		const { useOfflineStore } = await import("@/stores/offlineStore");
		const offlineStore = useOfflineStore();
		await offlineStore.syncPendingInvoices();
		await offlineStore.loadPendingInvoices?.();
		if (offlineStore.pendingCount > 0) return; // sales first: the count is reconciled against them

		for (const item of list) {
			const result = (await call("xpos.api.restaurant.close_shift_deferred", {
				opening_shift: item.opening_shift,
				closing_details: JSON.stringify(item.closing_details),
				local_id: item.local_id,
			})) as { name?: string; total_difference?: number } | undefined;
			save(getPendingClosings().filter((c) => c.local_id !== item.local_id));
			const diff = Math.round(Number(result?.total_difference || 0) * 100) / 100;
			const verdict =
				Math.abs(diff) < 0.01 ? __("Drawer is balanced") : diff < 0 ? __("Short") : __("Over");
			showSuccess(
				__("Offline shift closing sent: {0}", [
					Math.abs(diff) < 0.01 ? verdict : `${verdict} ${Math.abs(diff).toFixed(2)}`,
				]),
			);
		}
	} catch (error) {
		if ((error as Error)?.message !== "__offline__") {
			console.warn("[XPOS] Offline closing not sent yet:", error);
		}
	} finally {
		syncing = false;
	}
}

let started = false;
export function startPendingClosingSync(): void {
	if (started) return;
	started = true;
	window.addEventListener("online", () => void syncPendingClosings());
	setInterval(() => void syncPendingClosings(), RETRY_MS);
	setTimeout(() => void syncPendingClosings(), 5_000);
	if (getPendingClosings().length) {
		showInfo(__("A shift closed offline is waiting to be sent to the server."));
	}
}

/** Ask the browser not to clear this app's offline data when the device runs low on space. */
export function requestPersistentStorage(): void {
	try {
		void navigator.storage?.persist?.();
	} catch {
		/* not supported */
	}
}
