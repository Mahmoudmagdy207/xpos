/**
 * Approvals for lowering / deleting an active order: someone the owner gave the power types their
 * own user and password on the cashier. Online the server checks it (one-time token); offline the
 * cashier checks the password it already knows for that user, and the server records it later.
 */
import { call } from "@/services/api";
import { isNetworkError, isOnline } from "@/utils";
import { localNow, queueAction } from "@/services/offlineActions";
import { cancelOrderInKitchen } from "@/services/kitchen";
import __ from "@/lib/translate";

export interface Approval {
	approver: string;
	approver_name: string;
	reason: string;
	/** Online approval (used once by the server). */
	token?: string;
	/** Checked on this computer without internet. */
	offline?: boolean;
	/** The signed-in user has the power: no one else was asked. */
	self?: boolean;
	/** The approver is the owner / the admin. */
	owner?: boolean;
	at: string;
}

type Desk = { db?: { verifyPassword?: (u: string, p: string) => Promise<boolean> } };
const desk = () => (window as unknown as { electronAPI?: Desk }).electronAPI;

export type ApprovalAction = "edit" | "delete" | "discount" | "staff_cash" | "service_remove";

/** Who may approve this on the till (kept on this computer for use without internet). */
export function fetchApprovers(profile: string, action: ApprovalAction) {
	const own = action === "discount" || action === "staff_cash" || action === "service_remove";
	return call<{ user: string; full_name: string; owner?: boolean }[]>(
		own ? "xpos.api.active_orders.get_approvers" : "xpos.api.active_orders.get_active_edit_approvers",
		own ? { pos_profile: profile, action } : { pos_profile: profile },
	);
}

async function offlineApproval(profile: string, action: ApprovalAction, usr: string, pwd: string, reason: string): Promise<Approval> {
	const approvers = ((await fetchApprovers(profile, action).catch(() => [])) || []) as {
		user: string;
		full_name: string;
		owner?: boolean;
	}[];
	const who = approvers.find((a) => a.user.toLowerCase() === usr.trim().toLowerCase());
	if (!who) throw new Error(__("This user does not have the power to approve this (or was never seen on this computer)."));
	const ok = await desk()?.db?.verifyPassword?.(who.user, pwd).catch(() => false);
	if (!ok) throw new Error(__("Wrong user or password (without internet only users who signed in on this computer can approve)."));
	return { approver: who.user, approver_name: who.full_name, reason, offline: true, owner: !!who.owner, at: localNow() };
}

export async function requestApproval(
	profile: string,
	action: ApprovalAction,
	invoice: string,
	usr: string,
	pwd: string,
	reason: string,
): Promise<Approval> {
	if (!isOnline()) return offlineApproval(profile, action, usr, pwd, reason);
	try {
		const res = await call<{ token: string; approver: string; approver_name: string; owner?: boolean }>("xpos.api.active_orders.approve", {
			pos_profile: profile,
			usr: usr.trim(),
			pwd,
			action,
			invoice,
			reason,
		});
		return { approver: res.approver, approver_name: res.approver_name, token: res.token, owner: !!res.owner, reason, at: localNow() };
	} catch (error) {
		if (isNetworkError(error)) return offlineApproval(profile, action, usr, pwd, reason);
		throw error;
	}
}

/** The signed-in user himself may approve this (kept on this computer for use without internet). */
export async function mayApproveSelf(profile: string, action: ApprovalAction): Promise<{ user: string; full_name: string; owner?: boolean } | null> {
	const { getActingUser } = await import("@/services/electronBridge");
	const me = String(getActingUser() || "").toLowerCase();
	if (!me) return null;
	const approvers = ((await fetchApprovers(profile, action).catch(() => [])) || []) as { user: string; full_name: string; owner?: boolean }[];
	return approvers.find((a) => a.user.toLowerCase() === me) || null;
}

/** Approved by the signed-in user himself (he has the power): only the reason is written. */
export async function approveSelf(profile: string, action: ApprovalAction, invoice: string, reason: string): Promise<Approval> {
	const mine = await mayApproveSelf(profile, action);
	if (!mine) throw new Error(__("This user does not have the power to approve this (or was never seen on this computer)."));
	const offline = (): Approval => ({ approver: mine.user, approver_name: mine.full_name, reason, offline: true, self: true, owner: !!mine.owner, at: localNow() });
	if (!isOnline()) return offline();
	try {
		const res = await call<{ token: string; approver: string; approver_name: string; owner?: boolean }>("xpos.api.active_orders.approve_self", { pos_profile: profile, action, invoice, reason });
		return { approver: res.approver, approver_name: res.approver_name, token: res.token, owner: !!res.owner, self: true, reason, at: localNow() };
	} catch (error) {
		if (isNetworkError(error)) return offline();
		throw error;
	}
}

/** After the edited order was saved: what was taken off, under which approval. */
export function recordEdit(profile: string, invoice: string, removed: { item_code: string; item_name: string; qty: number }[], a: Approval): void {
	if (!removed.length) return;
	const args = {
		pos_profile: profile,
		invoice,
		removed: JSON.stringify(removed),
		token: a.token || "",
		approver: a.approver,
		reason: a.reason,
		at: a.at,
	};
	const queue = () => queueAction({ kind: "active_edit", method: "xpos.api.active_orders.record_edit", args: { ...args, token: "" }, label: invoice });
	if (a.token && isOnline()) {
		void call("xpos.api.active_orders.record_edit", args).catch((e) => (isNetworkError(e) ? queue() : undefined));
	} else queue();
}

/**
 * Delete an active order. Online: on the server (the kitchen gets the cancellation from there).
 * Offline: an order kept on this computer is removed here; a server order waits for the internet
 * (hidden here meanwhile). The kitchen gets the cancellation on this computer in both cases.
 */
export async function deleteActiveOrder(
	profile: { name: string } & Record<string, unknown>,
	order: { name: string; xpos_table?: string | null; xpos_order_type?: string; customer_name?: string; local?: boolean },
	a: Approval,
	cashier: string,
): Promise<{ table: string }> {
	const localId = order.name.startsWith("LOCAL-HELD-") ? Number(order.name.slice(11)) : 0;
	if (!localId && a.token && isOnline()) {
		const res = await call<{ table: string; tickets: unknown[] }>("xpos.api.active_orders.delete_order", {
			pos_profile: profile.name,
			invoice: order.name,
			token: a.token,
		});
		const tickets = (res?.tickets || []) as { print_mode?: string }[];
		if (tickets.length) {
			const { printKitchenTickets, pushToScreensPublic } = await import("@/services/kitchen");
			const toPrint = tickets.filter((t) => t.print_mode === "Cashier Device");
			if (toPrint.length) printKitchenTickets(toPrint as never);
			pushToScreensPublic(tickets as never);
		}
		return { table: res?.table || order.xpos_table || "" };
	}
	// Without internet (or an order kept on this computer).
	await cancelOrderInKitchen(profile, order.name, {
		orderType: order.xpos_order_type || "",
		table: order.xpos_table || "",
		customerName: order.customer_name || "",
		cashier,
	});
	if (localId) {
		const db = (window as unknown as { electronAPI?: { db?: { deletePendingInvoice?: (id: number) => Promise<boolean> } } }).electronAPI?.db;
		await db?.deletePendingInvoice?.(localId);
		queueAction({
			kind: "active_edit",
			method: "xpos.api.active_orders.record_edit",
			args: { pos_profile: profile.name, invoice: order.name, removed: JSON.stringify([{ item_code: "", item_name: `${order.customer_name || ""} (${order.name})`, qty: 1 }]), token: "", approver: a.approver, reason: `${__("Deleted an order kept on this computer")} — ${a.reason}`, at: a.at },
			label: order.name,
		});
	} else {
		queueAction({
			kind: "active_delete",
			method: "xpos.api.active_orders.delete_order",
			args: { pos_profile: profile.name, invoice: order.name, token: "", approver: a.approver, reason: a.reason, at: a.at },
			label: order.name,
		});
	}
	return { table: order.xpos_table || "" };
}
