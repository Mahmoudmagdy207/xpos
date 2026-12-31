/**
 * Staff meals at the till. "Send to the kitchen" prints the meal on the kitchen printers (and the
 * kitchen screens), and the meal becomes an active order of this cashier (no money) until it is
 * handed over; the shift does not close before. Taken off by mistake (with an approval, like
 * deleting an active order), the kitchen gets a cancellation and the meal waits at the till again.
 *
 * Everything works without internet: what was done here is kept on this computer (ledger below)
 * and the server hears it when the connection returns (offline actions queue).
 */
import { call } from "@/services/api";
import { isNetworkError } from "@/utils";
import { isElectron } from "@/services/electronBridge";
import { pendingActions, queueAction, localNow } from "@/services/offlineActions";
import __ from "@/lib/translate";

export interface ServerMeal {
	name: string;
	employee?: string;
	employee_name: string;
	item: string;
	item_name: string;
	item_group?: string;
	uom?: string;
	qty: number;
	status?: "Waiting" | "Sent";
	sent_by?: string | null;
	sent_at?: string | null;
	pos_profile?: string | null;
	/** Menu, Inside (made here from its recipe) or Outside (bought: handed over as it is). */
	source?: string;
}

export interface MealEntry {
	meal: string;
	employee_name: string;
	item: string;
	item_name: string;
	item_group?: string;
	uom?: string;
	qty: number;
	profile: string;
	/** The shift it was handed over in (this computer's id on the desktop). */
	shift: string;
	sent_at: string;
	state: "sent" | "given" | "returned";
	at: number;
}

const KEY = "xpos_meal_orders";
export const mealRef = (meal: string) => `MEAL-${meal}`;
export const mealLabel = (name: string) => __("Staff meal: {0}", [name]);

function ledger(): Record<string, MealEntry> {
	try {
		const all = JSON.parse(localStorage.getItem(KEY) || "{}") as Record<string, MealEntry>;
		// Kept 3 days.
		const now = Date.now();
		for (const k of Object.keys(all)) if (now - (all[k].at || 0) > 3 * 86400000) delete all[k];
		return all;
	} catch {
		return {};
	}
}
function save(all: Record<string, MealEntry>) {
	try {
		localStorage.setItem(KEY, JSON.stringify(all));
	} catch {
		/* full */
	}
}
function note(e: MealEntry) {
	const all = ledger();
	all[e.meal] = { ...e, at: Date.now() };
	save(all);
}

/** Still waiting for the server (sent / handed over / taken off here without internet). */
function queued(meal: string): boolean {
	return [...pendingActions("meal_send"), ...pendingActions("meal_give"), ...pendingActions("meal_return")].some((a) => a.args?.name === meal);
}

/** The meals as the till sees them: the server's list (the last one read, offline) with what was done here. */
export function mealsNow(rows: ServerMeal[]): { waiting: ServerMeal[]; sent: (ServerMeal & { here: boolean })[] } {
	const all = ledger();
	const waiting: ServerMeal[] = [];
	const sent: (ServerMeal & { here: boolean })[] = [];
	const seen = new Set<string>();
	for (const r of rows) {
		seen.add(r.name);
		const e = all[r.name];
		// What was done here wins over the list (offline the list is an old copy), except a meal
		// sent here that the server already shows as waiting again (taken off on another till).
		const effective = !e
			? r.status || "Waiting"
			: e.state === "given"
				? "Given"
				: e.state === "returned"
					? "Waiting"
					: queued(r.name) || r.status === "Sent"
						? "Sent"
						: "Waiting";
		if (effective === "Waiting") waiting.push({ ...r, status: "Waiting" });
		else if (effective === "Sent") sent.push({ ...r, status: "Sent", here: !!e && e.state === "sent", sent_at: r.sent_at || e?.sent_at });
	}
	// Sent here and not on the server's list yet (no internet since).
	for (const e of Object.values(all)) {
		if (seen.has(e.meal) || e.state !== "sent" || !queued(e.meal)) continue;
		sent.push({ name: e.meal, employee_name: e.employee_name, item: e.item, item_name: e.item_name, item_group: e.item_group, uom: e.uom, qty: e.qty, status: "Sent", sent_at: e.sent_at, here: true });
	}
	return { waiting, sent };
}

/** Meals handed over in a shift on this computer (the closing report lists them). */
export function shiftMeals(shift: string): { employee: string; item: string; qty: number }[] {
	return Object.values(ledger())
		.filter((e) => e.state === "given" && e.shift === String(shift))
		.map((e) => ({ employee: e.employee_name, item: e.item_name, qty: Number(e.qty) || 1 }));
}

async function serverOrQueue(kind: "meal_send" | "meal_give" | "meal_return", method: string, args: Record<string, unknown>, localShift: string, label: string) {
	try {
		await call(method, args);
	} catch (e) {
		if (!isNetworkError(e)) throw e;
		// An approval's one-time token is gone by the time this goes up: the approver's user goes
		// (checked on this computer), as for an approval given without internet.
		const later = args.token && args.approver ? { ...args, token: "" } : args;
		queueAction({ kind, method, args: later, label, ...(isElectron() && localShift ? { local_shift: localShift } : {}) } as never);
	}
}

type Profile = { name: string } & Record<string, unknown>;

async function kitchen(profile: Profile, meal: ServerMeal, qty: number, cashier: string) {
	const { kitchenEnabled, sendToKitchen, seedSentForPlaced } = await import("@/services/kitchen");
	if (!kitchenEnabled(profile as never)) return;
	const ref = mealRef(meal.name);
	const item = { item_code: meal.item, item_name: meal.item_name, item_group: meal.item_group, uom: meal.uom, qty: Number(meal.qty) || 1 };
	// Taking it off: what the kitchen had counts as sent even when another till sent it.
	if (!qty) seedSentForPlaced(ref, [item] as never);
	await sendToKitchen({
		profile: profile as never,
		cart: {
			items: qty ? ([item] as never) : [],
			currentDraftName: ref,
			customerName: mealLabel(meal.employee_name),
			orderNotes: __("Staff meal"),
			effectiveOrderType: "Takeaway",
			xposTable: "",
		},
		orderType: "Takeaway",
		cashier,
		silent: true,
	}).catch(() => null);
}

const NEEDS_NET = () => __("Staff meals need the internet: another till may hand the same meal over. Try again when the connection is back.");

/** Taken on the server first (one till only, even at the same second); never without internet. */
async function takeOnServer(method: string, args: Record<string, unknown>, done: (r: { status?: string; mine?: number }) => boolean): Promise<void> {
	if (typeof navigator !== "undefined" && !navigator.onLine) throw new Error(NEEDS_NET());
	let r: { status?: string; mine?: number; by?: string } | undefined;
	try {
		r = await call<{ status?: string; mine?: number; by?: string }>(method, args);
	} catch (e) {
		if (isNetworkError(e)) throw new Error(NEEDS_NET());
		throw e;
	}
	if (!done(r || {})) throw new Error(__("This meal was already taken by {0}.", [r?.by || __("another cashier")]));
}

/** "Send to the kitchen": taken on the server first, then the kitchen paper. */
export async function sendMeal(profile: Profile, shift: string, meal: ServerMeal, cashier: string): Promise<void> {
	const sent_at = localNow();
	await takeOnServer("xpos.api.staff_meals.send", { name: meal.name, pos_profile: profile.name, pos_opening_shift: shift, at: sent_at }, (r) => r.status === "Sent" && !!r.mine);
	await kitchen(profile, meal, Number(meal.qty) || 1, cashier);
	note({ meal: meal.name, employee_name: meal.employee_name, item: meal.item, item_name: meal.item_name, item_group: meal.item_group, uom: meal.uom, qty: Number(meal.qty) || 1, profile: profile.name, shift, sent_at, state: "sent", at: Date.now() });
}

/** A meal bought from outside, handed over straight from the waiting list: taken on the server first. */
export async function giveWaitingMeal(profile: Profile, shift: string, meal: ServerMeal): Promise<void> {
	const at = localNow();
	await takeOnServer("xpos.api.staff_meals.give", { name: meal.name, pos_profile: profile.name, pos_opening_shift: shift, at }, (r) => r.status === "Given");
	note({ meal: meal.name, employee_name: meal.employee_name, item: meal.item, item_name: meal.item_name, qty: Number(meal.qty) || 1, profile: profile.name, sent_at: "", shift, state: "given", at: Date.now() } as MealEntry);
}

/** Handed over (from the active orders): it leaves stock now. */
export async function deliverMeal(profile: Profile, shift: string, meal: ServerMeal): Promise<void> {
	const all = ledger();
	const e = all[meal.name];
	note({
		...(e || { meal: meal.name, employee_name: meal.employee_name, item: meal.item, item_name: meal.item_name, qty: Number(meal.qty) || 1, profile: profile.name, sent_at: meal.sent_at || "" }),
		shift,
		state: "given",
		at: Date.now(),
	} as MealEntry);
	await serverOrQueue("meal_give", "xpos.api.staff_meals.give", { name: meal.name, pos_profile: profile.name, pos_opening_shift: shift, at: localNow() }, shift, meal.employee_name);
}

/** Taken off the active orders (approved): the kitchen gets "deleted", the meal waits again. */
export async function returnMeal(
	profile: Profile,
	shift: string,
	meal: ServerMeal,
	a: { token?: string; approver?: string; reason?: string; at?: string },
	cashier: string,
): Promise<void> {
	await kitchen(profile, meal, 0, cashier);
	note({ meal: meal.name, employee_name: meal.employee_name, item: meal.item, item_name: meal.item_name, item_group: meal.item_group, uom: meal.uom, qty: Number(meal.qty) || 1, profile: profile.name, shift, sent_at: "", state: "returned", at: Date.now() });
	await serverOrQueue(
		"meal_return",
		"xpos.api.staff_meals.return_meal",
		{ name: meal.name, pos_profile: profile.name, token: a.token || "", approver: a.approver || "", reason: a.reason || "", at: a.at || localNow() },
		"",
		meal.employee_name,
	);
}

/** The meals list (offline: the last one read, kept on this computer by the api layer). */
export async function loadMeals(profile: string): Promise<ServerMeal[]> {
	if (!profile) return [];
	return ((await call<ServerMeal[]>("xpos.api.staff_meals.get_waiting", { pos_profile: profile }).catch(() => [])) || []) as ServerMeal[];
}
