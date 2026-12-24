/**
 * What the branch lets a cashier see of the invoices (set by the owner on the branch): only the
 * last invoices, customer copies counted per shift, no reports. Kept on the device for offline.
 * The server checks the same rules; this only shapes the screens.
 */
import { ref } from "vue";
import { call } from "@/services/api";

export interface CashierRules {
	restricted: number;
	last_n?: number;
	hide_minutes?: number;
	/** -1: no limit. */
	copies?: number;
	copies_used?: number;
	no_reports?: number;
	limits_list?: number;
	unlocked?: number;
}

const KEY = "xpos_cashier_rules";
const OFFLINE_LOG = "xpos_copy_log_offline";

function read(): Record<string, CashierRules> {
	try {
		return JSON.parse(localStorage.getItem(KEY) || "{}");
	} catch {
		return {};
	}
}

export const cashierRules = ref<CashierRules>({ restricted: 0 });

export async function loadCashierRules(posProfile?: string | null): Promise<CashierRules> {
	if (!posProfile) return (cashierRules.value = { restricted: 0 });
	const cached = read()[posProfile];
	if (cached) cashierRules.value = cached;
	try {
		const rules = (await call<CashierRules>("xpos.api.cashier_invoices.get_rules", { pos_profile: posProfile })) || { restricted: 0 };
		const all = read();
		all[posProfile] = rules;
		localStorage.setItem(KEY, JSON.stringify(all));
		cashierRules.value = rules;
		void flushOfflineCopies(posProfile);
	} catch {
		/* offline: the last known rules */
	}
	return cashierRules.value;
}

export function reportsClosed(): boolean {
	return !!(cashierRules.value.restricted && cashierRules.value.no_reports && !cashierRules.value.unlocked);
}

/** Copies left in this shift (-1: no limit). */
export function copiesLeft(): number {
	const r = cashierRules.value;
	if (!r.restricted || r.unlocked || r.copies === undefined || r.copies < 0) return -1;
	return Math.max(0, r.copies - (r.copies_used || 0));
}

/** A copy printed without internet: counted here and recorded on the server later. */
export function countOfflineCopy(posProfile: string, invoice: string): void {
	const r = cashierRules.value;
	r.copies_used = (r.copies_used || 0) + 1;
	const all = read();
	all[posProfile] = r;
	localStorage.setItem(KEY, JSON.stringify(all));
	let queue: Record<string, string>[] = [];
	try {
		queue = JSON.parse(localStorage.getItem(OFFLINE_LOG) || "[]");
	} catch {
		queue = [];
	}
	const d = new Date();
	const p = (n: number) => String(n).padStart(2, "0");
	const at = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
	queue.push({ pos_profile: posProfile, invoice, at, kind: "Customer copy" });
	localStorage.setItem(OFFLINE_LOG, JSON.stringify(queue));
}

async function flushOfflineCopies(posProfile: string): Promise<void> {
	let queue: Record<string, string>[] = [];
	try {
		queue = JSON.parse(localStorage.getItem(OFFLINE_LOG) || "[]");
	} catch {
		return;
	}
	const mine = queue.filter((e) => e.pos_profile === posProfile);
	if (!mine.length) return;
	try {
		await call("xpos.api.cashier_invoices.log_offline", { pos_profile: posProfile, entries: JSON.stringify(mine) });
		localStorage.setItem(OFFLINE_LOG, JSON.stringify(queue.filter((e) => e.pos_profile !== posProfile)));
	} catch {
		/* next time */
	}
}
