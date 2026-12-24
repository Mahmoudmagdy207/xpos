/**
 * Clean old sales off this computer (desktop program, owner/manager, needs internet).
 *
 * Only sales already on the server go: this computer lists its synced sales, the server answers
 * which it has and which are older than 6 months by the server's own date. Sales not sent yet,
 * and the open shift's, always stay. Nothing is removed from the server.
 */
import { call } from "@/services/api";
import { getPendingInvoices } from "@/services/dbBridge";

export interface CleanupPlan {
	ids: number[];
	cutoff: string;
}

export async function planCleanup(currentShift: string, months = 6): Promise<CleanupPlan> {
	const rows = ((await getPendingInvoices("synced").catch(() => [])) || []) as Record<string, any>[];
	const byName = new Map<string, number>();
	for (const row of rows) {
		if (row.status !== "synced" || !row.server_name) continue;
		let data: any = row.data;
		try {
			while (typeof data === "string") data = JSON.parse(data);
		} catch {
			data = {};
		}
		const shift = String(data?.pos_opening_shift_local_id || data?.pos_opening_shift || "");
		if (currentShift && shift === currentShift) continue; // the open shift stays
		byName.set(String(row.server_name), Number(row.id));
	}
	if (!byName.size) return { ids: [], cutoff: "" };
	const res = await call<{ old: string[]; cutoff: string }>("xpos.api.desktop_cleanup.confirm_old_invoices", {
		names: JSON.stringify([...byName.keys()]),
		months,
	});
	return { ids: (res?.old || []).map((n) => byName.get(n)!).filter(Boolean), cutoff: res?.cutoff || "" };
}

export async function runCleanup(plan: CleanupPlan): Promise<number> {
	if (!plan.ids.length) return 0;
	return (await window.electronAPI?.db.deleteSyncedInvoices?.(plan.ids)) || 0;
}
