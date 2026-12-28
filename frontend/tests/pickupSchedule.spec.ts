import { describe, expect, it, vi } from "vitest";

vi.mock("@/services/api", () => ({ call: vi.fn(async () => ({ slots: ["2000-01-01 10:00:00"] })) }));
vi.mock("@/lib/translate", () => ({ __: (s: string) => s }));

import { fallbackSlots, isScheduledLater, pickupSlots, showBefore } from "@/services/pickupSchedule";

describe("pickup schedule", () => {
	it("offers times every 15 minutes from now on, never a past one", () => {
		const now = new Date("2026-12-28T22:07:00");
		const slots = fallbackSlots(now, 1);
		expect(slots[0]).toBe("2026-12-28 22:15:00");
		expect(slots.at(-1)).toBe("2026-12-28 23:00:00");
	});

	it("a kept copy whose times all passed falls back to times ahead", async () => {
		const slots = await pickupSlots("Till");
		expect(slots.length).toBeGreaterThan(0);
		expect(Date.parse(slots[0].replace(" ", "T"))).toBeGreaterThan(Date.now());
	});

	it("waits as scheduled until shortly before its time", () => {
		const now = Date.parse("2026-12-28T22:00:00");
		expect(isScheduledLater("2026-12-28 23:00:00", 30, now)).toBe(true);
		expect(isScheduledLater("2026-12-28 22:20:00", 30, now)).toBe(false);
		expect(isScheduledLater("", 30, now)).toBe(false);
		expect(showBefore({ xpos_pickup_show: 0 })).toBe(0);
		expect(showBefore({})).toBe(30);
	});
});
