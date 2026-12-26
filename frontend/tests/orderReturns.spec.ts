import { describe, expect, it } from "vitest";
import { refundFor, type OrderDetails } from "@/services/orderReturns";

const line = (row: string, qty: number, amount: number, returned = 0) => ({
	row, uid: row, item_code: row, item_name: row, qty, rate: amount / qty, amount, returned, modifier_of: "", notes: "", recipe: false, stock: 0,
});
const order = (over: Partial<OrderDetails> = {}): OrderDetails => ({
	name: "SINV-1", customer_name: "", order_type: "", table: "", till: "", cashier: "", posting_date: "", posting_time: "", shift: "",
	items: [line("a", 2, 100), line("b", 1, 50)], taxes: [], discount: 0, items_total: 150, grand_total: 165, payments: [], change: 0,
	contact: {}, history: [], refunded: 0, age_hours: 1, ...over,
});

describe("refundFor", () => {
	it("pays back the whole order (charges included) when everything comes back", () => {
		expect(refundFor(order(), { a: 2, b: 1 })).toBe(165);
	});
	it("gives a part its share of the order's charges", () => {
		expect(refundFor(order(), { a: 1 })).toBe(55);
	});
	it("never pays back more than what is left after earlier returns", () => {
		const o = order({ items: [line("a", 2, 100, 1), line("b", 1, 50)], refunded: 55 });
		expect(refundFor(o, { a: 1, b: 1 })).toBe(110);
	});
	it("is zero with nothing chosen", () => {
		expect(refundFor(order(), {})).toBe(0);
	});
});
