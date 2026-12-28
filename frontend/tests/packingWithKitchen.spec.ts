import { beforeEach, describe, expect, it, vi } from "vitest";

const printed = vi.hoisted(() => ({ cashier: [] as string[], network: [] as string[] }));

vi.mock("@/composables/usePrintInvoice", () => ({
	printHtml: vi.fn(),
	printReceiptHtml: vi.fn(async (html: string) => {
		printed.cashier.push(html);
	}),
}));
vi.mock("@/services/networkPrinter", () => ({
	canPrintToNetwork: () => true,
	printToNetwork: vi.fn(async (html: string) => {
		printed.network.push(html);
		return true;
	}),
}));
vi.mock("@/services/dbBridge", () => ({ getCachedReceiptContext: vi.fn() }));
vi.mock("@/services/receiptTemplate", () => ({ buildReceiptHtml: vi.fn(() => "") }));
vi.mock("@/services/lanScreens", () => ({ orderNumber: (n: number) => String(n) }));
vi.mock("@/lib/translate", () => ({ __: (s: string) => s }));

import { printPackingWithKitchen } from "@/services/packing";

const rows = [{ item_name: "Burger", qty: 2 }];
const order = { ticketNo: 7, orderType: "Delivery", notes: "no onions", first: true };

describe("packing paper with the kitchen ticket", () => {
	beforeEach(() => {
		printed.cashier.length = 0;
		printed.network.length = 0;
	});

	it("goes to the packing printer when it has an IP", async () => {
		await printPackingWithKitchen({ xpos_packing_copy: "Slip", xpos_packing_printer_ip: "10.0.0.5" }, order, rows);
		expect(printed.network).toHaveLength(1);
		expect(printed.cashier).toHaveLength(0);
		expect(printed.network[0]).toContain("no onions");
	});

	it("goes to the cashier only when the branch turned it on", async () => {
		await printPackingWithKitchen({ xpos_packing_copy: "Slip", xpos_packing_at_cashier: 1 }, order, rows);
		expect(printed.cashier).toHaveLength(1);
		await printPackingWithKitchen({ xpos_packing_copy: "Slip" }, order, rows);
		expect(printed.cashier).toHaveLength(1);
		expect(printed.network).toHaveLength(0);
	});

	it("prints nothing when the copy is off", async () => {
		await printPackingWithKitchen({ xpos_packing_copy: "", xpos_packing_printer_ip: "10.0.0.5" }, order, rows);
		expect(printed.network).toHaveLength(0);
	});

	it("a change prints only the change, cancellations marked, without the order notes", async () => {
		await printPackingWithKitchen(
			{ xpos_packing_copy: "Slip", xpos_packing_printer_ip: "10.0.0.5" },
			{ ...order, first: false },
			[{ item_name: "Fries", qty: -1 }],
		);
		expect(printed.network[0]).toContain("Cancelled");
		expect(printed.network[0]).toContain("Change");
		expect(printed.network[0]).not.toContain("no onions");
	});
});
