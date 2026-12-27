import { beforeEach, describe, expect, it } from "vitest";
import { addDriverOffline, cachedDrivers, driverInfo, keepDrivers, sendOutOffline, serverDriver } from "@/services/offlineDrivers";

describe("drivers without internet", () => {
	beforeEach(() => localStorage.clear());
	it("a driver added offline is usable at once and survives the server's list", () => {
		const d = addDriverOffline("P1", "سيد", "0100", "External");
		expect(cachedDrivers("P1")[0].name).toBe(d.name);
		keepDrivers("P1", [{ name: "DRV-1", driver_name: "علي" }]);
		expect(cachedDrivers("P1").map((x) => x.name)).toEqual([d.name, "DRV-1"]);
		expect(serverDriver(d.name)).toBeNull();
		expect(driverInfo(d.name)).toEqual({ name: "سيد", phone: "0100", type: "External" });
	});
	it("an outside driver takes the delivery fee off the bill", () => {
		const d = addDriverOffline("P1", "سيد", "", "External");
		const out = sendOutOffline({ data: { pos_delivery_charges: "Z1", pos_delivery_charges_rate: 25 }, driver: d, phone: "1", address: "a", customer_name: "c", grand_total: 185, shift: "1" });
		expect(out.grand_total).toBe(160);
		expect(out.driver_fee).toBe(25);
	});
	it("a shop driver hands in the whole bill", () => {
		const out = sendOutOffline({ data: { pos_delivery_charges: "Z1", pos_delivery_charges_rate: 25 }, driver: { name: "DRV-1", driver_name: "علي", driver_type: "Shop" }, phone: "1", address: "a", customer_name: "c", grand_total: 185, shift: "1" });
		expect(out.grand_total).toBe(185);
	});
});

describe("orders settled without internet", () => {
	beforeEach(() => localStorage.clear());
	it("keep the order (amount and driver) for the shift report until the server settles it", async () => {
		const { settleOffline, pendingSettledOrders, pendingSettlementTotals } = await import("@/services/offlineDrivers");
		await settleOffline([{ name: "SINV-9", customer_name: "c", driver: "DRV-2", driver_name: "طيار بره", driver_fee: 25, grand_total: 165 }], () => "Cash", "SH-1", "P1");
		expect(pendingSettlementTotals("SH-1")).toEqual({ Cash: 165 });
		expect(pendingSettledOrders("SH-1")).toEqual([{ name: "SINV-9", amount: 165, driver: "DRV-2", driver_name: "طيار بره", customer: "c" }]);
	});
});
