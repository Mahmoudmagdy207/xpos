/**
 * Tables shared with the branch's other cashier computers over the shop network (owner's option,
 * Other settings > Printers). Without it, everything here does nothing.
 */
import { call } from "@/services/api";

export interface LanTableState {
	table: string;
	status: "Occupied" | "Free";
	invoice?: string | null;
	grand_total: number;
	total_qty?: number;
	customer_name?: string | null;
	since?: string | null;
	device?: string;
	at: string;
}

const desk = () => (window as unknown as { electronAPI?: { tables?: {
	configure: (c: Record<string, unknown>) => Promise<void>;
	announce: (s: Record<string, unknown>) => Promise<boolean>;
	states: () => Promise<{ enabled: number; device: string; states: Record<string, unknown>[] }>;
	refresh: () => Promise<boolean>;
	returned?: (r: { ids: string[]; label?: string }) => Promise<boolean>;
	returnedElsewhere?: (ids: string[]) => Promise<{ device: string; at: string; label: string } | null>;
} } }).electronAPI?.tables;

/** A return made here without internet: tell the branch's other cashiers (shop network). */
export function announceReturn(ids: (string | undefined | null)[], label?: string): void {
	const api = desk();
	const list = ids.filter(Boolean).map(String);
	if (!api?.returned || !list.length) return;
	void api.returned({ ids: list, label: label || "" }).catch(() => false);
}

/** Did another cashier return this order without internet (not on the server yet)? */
export async function returnedElsewhere(ids: (string | undefined | null)[]): Promise<{ device: string; at: string } | null> {
	const api = desk();
	const list = ids.filter(Boolean).map(String);
	if (!api?.returnedElsewhere || !list.length) return null;
	return (await api.returnedElsewhere(list).catch(() => null)) || null;
}

/** Online: ask the server whether the branch shares tables, and with which computers. */
export async function refreshLanTables(posProfile: string | null | undefined): Promise<void> {
	const api = desk();
	if (!api || !posProfile || !navigator.onLine) return;
	try {
		const cfg = await call<Record<string, unknown>>("xpos.api.kitchen_setup.lan_tills", { pos_profile: posProfile });
		await api.configure(cfg || { enabled: 0 });
	} catch {
		/* offline: the last setting stays */
	}
}

/** Tell the other cashiers a table changed (does nothing when the option is off). */
export function announceTable(
	table: string,
	status: "Occupied" | "Free",
	invoice?: string | null,
	grandTotal = 0,
	customerName?: string | null,
): void {
	const api = desk();
	if (!api || !table) return;
	void api
		.announce({
			table,
			status,
			invoice: invoice || null,
			grand_total: Number(grandTotal) || 0,
			customer_name: customerName || null,
			since: status === "Occupied" ? new Date().toISOString() : null,
		})
		.catch(() => false);
}

/** The tables the OTHER cashier computers hold (busy or freed), newest state each. */
export async function lanTableStates(): Promise<LanTableState[]> {
	const api = desk();
	if (!api) return [];
	const res = await api.states().catch(() => null);
	if (!res?.enabled) return [];
	return (res.states as unknown as LanTableState[]).filter((s) => s.device !== res.device);
}
