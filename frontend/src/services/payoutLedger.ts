/**
 * Every payout from the drawer made on this computer during a shift (expenses, maintenance,
 * advances, bonuses), sent or not. Without internet the closing still takes them off the cash the
 * drawer should hold and lists them, also the ones that already reached the server.
 */
import { pendingActions } from "@/services/offlineActions";

export interface LedgerRow {
	cid: string;
	amount: number;
	label: string;
	account: string;
	at: string;
}

const key = (shift: string) => `xpos_payouts:${shift}`;

export function ledger(shift: string): LedgerRow[] {
	try {
		return JSON.parse(localStorage.getItem(key(shift)) || "[]") as LedgerRow[];
	} catch {
		return [];
	}
}

export function notePayout(shift: string, row: Omit<LedgerRow, "at"> & { at?: string }): void {
	if (!shift || !row.cid) return;
	const rows = ledger(shift).filter((r) => r.cid !== row.cid);
	rows.push({ ...row, amount: Number(row.amount) || 0, at: row.at || new Date().toISOString() });
	try {
		localStorage.setItem(key(shift), JSON.stringify(rows));
	} catch {
		/* full: the queue still counts the unsent ones */
	}
}

const cidOf = (args: Record<string, unknown>): string => {
	try {
		const p = typeof args.payload === "string" ? JSON.parse(args.payload) : args.payload;
		return String((p as Record<string, unknown>)?.client_request_id || "");
	} catch {
		return "";
	}
};

/** Payouts of the shift: this computer's (sent or not) plus older queued ones not noted yet. */
export function shiftPayouts(shift: string): (LedgerRow & { pending: boolean })[] {
	const rows = ledger(shift);
	const queued = pendingActions("payout", shift);
	const queuedIds = new Set(queued.map((a) => cidOf(a.args)));
	const out = rows.map((r) => ({ ...r, pending: queuedIds.has(r.cid) }));
	const known = new Set(rows.map((r) => r.cid));
	for (const a of queued) {
		const cid = cidOf(a.args);
		if (cid && known.has(cid)) continue;
		let account = "";
		try {
			const p = JSON.parse(String(a.args.payload || "{}"));
			account = p.expense_account || "";
		} catch {
			/* ignore */
		}
		out.push({ cid: cid || a.id, amount: Number(a.amount) || 0, label: a.label || "", account, at: a.at || "", pending: true });
	}
	return out;
}

export function shiftPayoutTotal(shift: string): number {
	return shiftPayouts(shift).reduce((s, r) => s + (Number(r.amount) || 0), 0);
}
