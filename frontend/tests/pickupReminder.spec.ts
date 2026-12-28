import { describe, expect, it, vi } from "vitest";

vi.mock("@/services/api", () => ({ showInfo: vi.fn() }));
vi.mock("@/lib/translate", () => ({ __: (s: string) => s }));

import { dueForReminder } from "@/services/pickupReminder";

const now = Date.parse("2026-12-28T21:00:00");
const order = (name: string, at: string, extra: Record<string, unknown> = {}) => ({
	name,
	xpos_order_type: "Takeaway",
	xpos_pickup: 1,
	xpos_pickup_at: at,
	...extra,
});

describe("pickup reminder", () => {
	it("reminds within the minutes before, once", () => {
		const list = [order("A", "2026-12-28 21:08:00"), order("B", "2026-12-28 21:30:00")];
		expect(dueForReminder(list, 10, now).map((o) => o.name)).toEqual(["A"]);
		expect(dueForReminder(list, 10, now, { A: now })).toEqual([]);
	});

	it("skips orders that are not pickups or long past", () => {
		const list = [
			order("C", "2026-12-28 21:05:00", { xpos_order_type: "Delivery" }),
			order("D", "2026-12-28 21:05:00", { xpos_pickup: 0 }),
			order("E", "2026-12-28 20:00:00"),
			order("F", ""),
		];
		expect(dueForReminder(list, 10, now)).toEqual([]);
	});
});
