/**
 * An advance or a bonus paid to an employee from the drawer (see xpos/api/staff_cash.py).
 * The list of employees and what each may still take is kept on this computer, so it works the
 * same without internet; a payment made offline waits in the queue (and already leaves the drawer).
 */
import { reactive } from "vue";
import { call } from "@/services/api";
import { isNetworkError, isOnline } from "@/utils";
import { isElectron } from "@/services/electronBridge";
import { pendingActions, queueAction } from "@/services/offlineActions";
import type { Approval } from "@/services/activeApproval";
import { notePayout } from "@/services/payoutLedger";

export interface StaffCashEmployee {
	employee: string;
	employee_name: string;
	user_id: string;
	power: boolean;
	room: number;
}

export type StaffCashKind = "Advance" | "Bonus";

/** The one dialog (mounted once, in the app). */
export const staffCashGate = reactive({ open: false });

export function openStaffCash(): void {
	staffCashGate.open = true;
}

export interface StaffCashList {
	employees: StaffCashEmployee[];
	advance_account: string;
	bonus_account: string;
	at?: string;
}

type Secure = { seal: (s: string) => Promise<string>; open: (s: string) => Promise<string | null> };
const secure = (): Secure | undefined => (window as unknown as { electronAPI?: { secure?: Secure } }).electronAPI?.secure;
const keptKey = (profile: string) => `xpos_staff_cash:${profile}`;

/** The list kept on this computer, encrypted (opened only to use it without internet). */
async function keptList(profile: string): Promise<StaffCashList | null> {
	const s = secure();
	const raw = localStorage.getItem(keptKey(profile));
	if (!s || !raw) return null;
	try {
		const plain = await s.open(raw);
		return plain ? (JSON.parse(plain) as StaffCashList) : null;
	} catch {
		return null;
	}
}

export async function fetchStaffCash(profile: string): Promise<StaffCashList> {
	const shape = (res: StaffCashList | null) => ({
		employees: res?.employees || [],
		advance_account: res?.advance_account || "",
		bonus_account: res?.bonus_account || "",
		at: res?.at,
	});
	if (!isOnline()) {
		const kept = await keptList(profile);
		if (kept) return shape(kept);
		throw new Error("__offline__");
	}
	try {
		const res = await call<StaffCashList>("xpos.api.staff_cash.get_staff_cash", { pos_profile: profile });
		const s = secure();
		if (s && res) {
			try {
				localStorage.setItem(keptKey(profile), await s.seal(JSON.stringify(res)));
			} catch {
				/* not kept */
			}
		}
		return shape(res);
	} catch (error) {
		if (!isNetworkError(error)) throw error;
		const kept = await keptList(profile);
		if (kept) return shape(kept);
		throw error;
	}
}

/** An account that belongs to these payments (kept out of the plain payout lists). */
export function isStaffCashAccount(account: string): boolean {
	return /^(سلف الموظفين|مكافآت الموظفين)( - |$)/.test(account || "");
}

export function primeStaffCash(profile: string): void {
	// An older version kept this list in the plain copy of reads: remove it.
	try {
		Object.keys(localStorage)
			.filter((k) => k.startsWith("xpos_rc:xpos.api.staff_cash."))
			.forEach((k) => localStorage.removeItem(k));
	} catch {
		/* ignore */
	}
	if (profile) void fetchStaffCash(profile).catch(() => undefined);
}

/** Advances to this employee made on this computer that the server doesn't count yet. */
export function queuedAdvances(employee: string): number {
	return pendingActions("payout")
		.map((a) => {
			try {
				return JSON.parse(String(a.args.payload || "{}"));
			} catch {
				return {};
			}
		})
		.filter((p) => p.staff_cash && p.kind === "Advance" && p.employee === employee)
		.reduce((s, p) => s + (Number(p.amount) || 0), 0);
}

/** The rule this payment breaks on this computer ("" when none). */
export function staffCashRule(
	emp: StaffCashEmployee,
	kind: StaffCashKind,
	amount: number,
	a: Approval,
	tr: (s: string, args?: unknown[]) => string,
): string {
	if ((emp.power || (emp.user_id && emp.user_id === a.approver)) && !a.owner) {
		return tr("Only the owner or the admin can approve this for someone who has the power to approve it.");
	}
	if (kind === "Advance") {
		const left = Math.max(0, Math.round((emp.room - queuedAdvances(emp.employee)) * 100) / 100);
		if (amount - left > 0.005) return tr("The advance is more than what {0} earned this month so far ({1} left).", [emp.employee_name, left]);
	}
	return "";
}

export async function payStaff(args: {
	profile: string;
	shift: string;
	localShift: string;
	account: string;
	emp: StaffCashEmployee;
	kind: StaffCashKind;
	amount: number;
	reason: string;
	approval: Approval;
}): Promise<{ queued: boolean }> {
	const label = args.kind === "Advance" ? "Advance" : "Bonus";
	const payload = {
		staff_cash: 1,
		pos_profile: args.profile,
		pos_opening_shift: args.shift,
		employee: args.emp.employee,
		employee_name: args.emp.employee_name,
		kind: args.kind,
		amount: args.amount,
		reason: args.reason,
		// For the drawer list on this computer.
		expense_account: args.account,
		approver: args.approval.approver,
		token: args.approval.token || "",
		offline: args.approval.offline || !isOnline() ? 1 : 0,
		at: args.approval.at,
		client_request_id: crypto.randomUUID(),
	};
	const queue = () =>
		queueAction({
			kind: "payout",
			method: "xpos.api.staff_cash.pay_staff",
			args: { payload: JSON.stringify({ ...payload, token: "", offline: 1 }) },
			local_shift: args.localShift,
			amount: args.amount,
			label: `${label}: ${args.emp.employee_name}`,
		});
	if (!isOnline() && !isElectron()) throw new Error("__offline__");
	// The drawer gives it out: counted at closing (also without internet).
	const note = () => notePayout(args.localShift, { cid: payload.client_request_id, amount: args.amount, label: `${label}: ${args.emp.employee_name}`, account: args.account });
	// No internet, or the shift not on the server yet: kept here and sent with the shift.
	if (!isOnline() || (isElectron() && !args.shift)) {
		note();
		queue();
		return { queued: true };
	}
	try {
		await call("xpos.api.staff_cash.pay_staff", { payload: JSON.stringify(payload) });
		note();
		return { queued: false };
	} catch (error) {
		if (!isNetworkError(error) || !isElectron()) throw error;
		note();
		queue();
		return { queued: true };
	}
}
