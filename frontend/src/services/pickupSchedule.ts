/**
 * Pickup from the branch, scheduled: the times the cashier may give, and when a pickup shows to
 * the cashier (shortly before its time) so it goes to the kitchen at the right moment.
 */
import { call } from "@/services/api";
import { __ } from "@/lib/translate";

const p2 = (n: number) => String(n).padStart(2, "0");
const fmt = (d: Date) => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:00`;
const parse = (s: string | null | undefined) => Date.parse(String(s || "").replace(" ", "T"));

/** Every 15 minutes from now for `hours` hours (offline, when the branch's times are unknown). */
export function fallbackSlots(now = new Date(), hours = 12): string[] {
	const t = new Date(now);
	t.setSeconds(0, 0);
	t.setMinutes(Math.floor(t.getMinutes() / 15) * 15 + 15);
	const out: string[] = [];
	const end = now.getTime() + hours * 3600_000;
	while (t.getTime() <= end) {
		out.push(fmt(t));
		t.setMinutes(t.getMinutes() + 15);
	}
	return out;
}

/** The branch's pickup times from now on (none past, none after it closes). */
export async function pickupSlots(profile: string): Promise<string[]> {
	if (!profile) return fallbackSlots();
	try {
		const r = await call<{ slots: string[] }>("xpos.api.online_hours.get_cashier_pickup", { pos_profile: profile });
		// A copy kept from earlier (offline): only the times still ahead.
		const ahead = (r?.slots || []).filter((s) => parse(s) > Date.now());
		return ahead.length ? ahead : fallbackSlots();
	} catch {
		return fallbackSlots();
	}
}

/** "10:30 PM", "Tomorrow 1:00 AM". */
export function slotText(s: string, now = new Date()): string {
	const t = parse(s);
	if (!Number.isFinite(t)) return s;
	const d = new Date(t);
	const time = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
	return d.toDateString() === now.toDateString() ? time : `${__("Tomorrow")} ${time}`;
}

/** Minutes before its time a pickup shows to the cashier (the branch's setting). */
export function showBefore(profile: Record<string, unknown> | null | undefined): number {
	const v = Number(profile?.xpos_pickup_show);
	return Number.isFinite(v) && v >= 0 && profile?.xpos_pickup_show !== null && profile?.xpos_pickup_show !== undefined ? v : 30;
}

/** Does this pickup go to the kitchen now, or wait (scheduled) until shortly before its time? */
export function isScheduledLater(pickupAt: string | null | undefined, minutesBefore: number, now = Date.now()): boolean {
	const t = parse(pickupAt);
	return Number.isFinite(t) && t - minutesBefore * 60_000 > now;
}
