/**
 * @vitest-environment jsdom
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CartItem } from "@/types/pos.types";

const { call, showInfo, showSuccess, showError } = vi.hoisted(() => ({
	call: vi.fn(),
	showInfo: vi.fn(),
	showSuccess: vi.fn(),
	showError: vi.fn(),
}));

vi.mock("@/services/api", () => ({
	call,
	showInfo,
	showSuccess,
	showError,
	isNetworkError: (e: unknown) => e instanceof TypeError,
}));
vi.mock("@/composables/usePrintInvoice", () => ({ printHtml: vi.fn() }));

import {
	adoptSessionForDraft,
	buildKitchenDelta,
	buildKitchenTicketsHtml,
	currentOrderRef,
	flushKitchenQueue,
	pendingKitchenCount,
	resetKitchenSession,
	sendToKitchen,
	type KitchenTicket,
} from "@/services/kitchen";

function item(code: string, qty: number, notes = ""): CartItem {
	return {
		item_code: code,
		item_name: code.toUpperCase(),
		qty,
		rate: 10,
		uom: "Nos",
		stock_uom: "Nos",
		discount_percentage: 0,
		discount_amount: 0,
		pos_notes: notes,
	} as CartItem;
}

const profile = { name: "Main", xpos_enable_kitchen: 1, customer: "Walk-In Customer" };

function cart(items: CartItem[], draft = "") {
	return { items, currentDraftName: draft, customerName: "Walk-In Customer", orderNotes: "" };
}

function setOnline(value: boolean) {
	Object.defineProperty(navigator, "onLine", { configurable: true, get: () => value });
}

beforeEach(() => {
	localStorage.clear();
	vi.clearAllMocks();
	setOnline(true);
});

describe("buildKitchenDelta", () => {
	it("sends everything the first time and groups equal lines", () => {
		const delta = buildKitchenDelta([item("a", 1), item("a", 2), item("b", 1, "no onion")], {});
		expect(delta).toEqual([
			expect.objectContaining({ item_code: "a", qty: 3, notes: null }),
			expect.objectContaining({ item_code: "b", qty: 1, notes: "no onion" }),
		]);
	});

	it("sends only the difference and cancels removed lines", () => {
		const delta = buildKitchenDelta([item("a", 3)], { "a|": 1, "b|no onion": 2 });
		expect(delta).toEqual([
			expect.objectContaining({ item_code: "a", qty: 2 }),
			expect.objectContaining({ item_code: "b", qty: -2, notes: "no onion" }),
		]);
	});

	it("skips gift cards and empty quantities", () => {
		const gift = { ...item("gc", 1), gift_card_issue: true } as CartItem;
		expect(buildKitchenDelta([gift, item("a", 0)], {})).toEqual([]);
	});
});

describe("sendToKitchen", () => {
	it("does nothing when the kitchen is disabled", async () => {
		const result = await sendToKitchen({ profile: { name: "Main" }, cart: cart([item("a", 1)]) });
		expect(result).toBeNull();
		expect(call).not.toHaveBeenCalled();
	});

	it("sends once, then reports nothing new", async () => {
		call.mockResolvedValue([{ ticket_no: 7, print_mode: "Print Station" }]);
		await sendToKitchen({ profile, cart: cart([item("a", 2)]) });
		expect(call).toHaveBeenCalledTimes(1);
		const payload = JSON.parse(call.mock.calls[0][1].data);
		expect(payload.items).toEqual([expect.objectContaining({ item_code: "a", qty: 2 })]);
		expect(payload.customer_name).toBe("");

		const again = await sendToKitchen({ profile, cart: cart([item("a", 2)]) });
		expect(again).toBeNull();
		expect(showInfo).toHaveBeenCalledWith("Nothing new to send to the kitchen");
	});

	it("queues offline and flushes when back online", async () => {
		setOnline(false);
		const result = await sendToKitchen({ profile, cart: cart([item("a", 1)]) });
		expect(result).toBe("queued");
		expect(pendingKitchenCount()).toBe(1);

		setOnline(true);
		call.mockResolvedValue([]);
		await flushKitchenQueue();
		expect(pendingKitchenCount()).toBe(0);
		expect(call).toHaveBeenCalledWith("xpos.api.kitchen.submit_kitchen_order", expect.any(Object));
	});

	it("rolls back the sent record when the server rejects the ticket", async () => {
		call.mockRejectedValueOnce(new Error("bad profile"));
		await sendToKitchen({ profile, cart: cart([item("a", 1)]) });
		expect(showError).toHaveBeenCalled();
		call.mockResolvedValue([]);
		await sendToKitchen({ profile, cart: cart([item("a", 1)]) });
		const payload = JSON.parse(call.mock.calls[1][1].data);
		expect(payload.items[0].qty).toBe(1);
	});
});

describe("order references", () => {
	it("keeps a session until reset, and moves sent quantities to a saved draft", async () => {
		const ref = currentOrderRef(cart([]));
		expect(ref).toMatch(/^cart-/);
		expect(currentOrderRef(cart([]))).toBe(ref);

		call.mockResolvedValue([]);
		await sendToKitchen({ profile, cart: cart([item("a", 2)]) });
		adoptSessionForDraft("SINV-0001");

		// Recalled draft: the server reports nothing extra, local record says 2 were sent.
		call.mockResolvedValueOnce([{ item_code: "a", notes: "", qty: 2 }]);
		const result = await sendToKitchen({ profile, cart: cart([item("a", 3)], "SINV-0001") });
		void result;
		const payload = JSON.parse(call.mock.calls[call.mock.calls.length - 1][1].data);
		expect(payload.order_ref).toBe("SINV-0001");
		expect(payload.items).toEqual([expect.objectContaining({ item_code: "a", qty: 1 })]);

		resetKitchenSession();
		expect(currentOrderRef(cart([]))).not.toBe(ref);
	});
});

describe("ticket printing", () => {
	it("prints the ticket number, notes and cancellations, escaped", () => {
		const ticket: KitchenTicket = {
			name: "KOT-1",
			ticket_no: 12,
			status: "New",
			kitchen_station: "Grill",
			print_mode: "Cashier Device",
			copies: 2,
			order_type: "Takeaway",
			is_cancellation: 0,
			printed: 0,
			creation: "2026-12-10 13:05:00",
			items: [
				{ item_code: "a", item_name: "<b>Shawarma</b>", qty: 2, notes: "no onion" },
				{ item_code: "c", item_name: "Cola", qty: -1 },
			],
		};
		const html = buildKitchenTicketsHtml([ticket]);
		expect(html).toContain("#12");
		expect(html).toContain("&lt;b&gt;Shawarma&lt;/b&gt;");
		expect(html).toContain("no onion");
		expect(html).toContain("CANCEL");
		expect(html.match(/class="ticket"/g)?.length).toBe(2);
	});
});
