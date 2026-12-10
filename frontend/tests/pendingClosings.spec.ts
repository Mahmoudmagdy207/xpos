/**
 * @vitest-environment jsdom
 *
 * A shift closed while the server is unreachable is kept on the device and sent later,
 * once, after the device's offline sales.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const call = vi.fn();
vi.mock("@/services/api", () => ({
	call: (...a: unknown[]) => call(...a),
	showInfo: vi.fn(),
	showSuccess: vi.fn(),
}));
const offline = {
	pendingCount: 0,
	syncPendingInvoices: vi.fn(async () => {}),
	loadPendingInvoices: vi.fn(async () => {}),
};
vi.mock("@/stores/offlineStore", () => ({ useOfflineStore: () => offline }));

import { getPendingClosings, queueClosing, syncPendingClosings } from "@/services/pendingClosings";

describe("pending closings", () => {
	beforeEach(() => {
		localStorage.clear();
		call.mockReset();
		offline.pendingCount = 0;
	});

	it("keeps one closing per shift across restarts", () => {
		queueClosing({
			opening_shift: "S1",
			closing_details: [{ mode_of_payment: "Cash", closing_amount: 10 }],
		});
		queueClosing({
			opening_shift: "S1",
			closing_details: [{ mode_of_payment: "Cash", closing_amount: 20 }],
		});
		const list = getPendingClosings();
		expect(list).toHaveLength(1);
		expect(list[0].closing_details[0].closing_amount).toBe(20);
		expect(JSON.parse(localStorage.getItem("xpos_pending_closings") || "[]")).toHaveLength(1);
	});

	it("waits for offline sales, then sends once with its local id", async () => {
		const item = queueClosing({ opening_shift: "S1", closing_details: [] });
		offline.pendingCount = 2;
		await syncPendingClosings();
		expect(call).not.toHaveBeenCalled();
		expect(getPendingClosings()).toHaveLength(1);

		offline.pendingCount = 0;
		call.mockResolvedValue({ name: "CLOSE-1", total_difference: -5 });
		await syncPendingClosings();
		expect(call).toHaveBeenCalledWith("xpos.api.restaurant.close_shift_deferred", {
			opening_shift: "S1",
			closing_details: "[]",
			local_id: item.local_id,
		});
		expect(getPendingClosings()).toHaveLength(0);
	});

	it("keeps the closing when the server is still unreachable", async () => {
		queueClosing({ opening_shift: "S1", closing_details: [] });
		call.mockRejectedValue(new Error("__offline__"));
		await syncPendingClosings();
		expect(getPendingClosings()).toHaveLength(1);
	});
});
