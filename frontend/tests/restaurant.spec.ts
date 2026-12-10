/**
 * @vitest-environment jsdom
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";

vi.mock("@/services/api", () => ({ call: vi.fn(), default: { call: vi.fn() } }));
vi.mock("@/stores/posStore", () => ({
	usePosStore: vi.fn(() => ({
		taxes: [],
		taxInclusiveMode: false,
		posProfile: { name: "Main", xpos_enable_tables: 1, xpos_default_order_type: "Takeaway" },
		profile: { name: "Main", warehouse: "Stores", currency: "EGP" },
		currency: "EGP",
		tenderModeFor: vi.fn(() => undefined),
	})),
}));

import { useCartStore } from "@/stores/cartStore";
import {
	choicesExtra,
	choicesFromSelection,
	choicesNote,
	defaultSelection,
	modifierGroupsFor,
	setModifierConfig,
	validateChoices,
	type ModifierGroup,
} from "@/services/restaurant";
import type { POSItem } from "@/types/pos.types";

const size: ModifierGroup = {
	name: "Size",
	label: "الحجم",
	min: 1,
	max: 1,
	sort: 1,
	options: [
		{ id: "s1", label: "عادي", price: 0, item: null, is_default: 1 },
		{ id: "s2", label: "كبير", price: 20, item: "MOD-L", is_default: 0 },
	],
};
const extras: ModifierGroup = {
	name: "Extras",
	label: "إضافات",
	min: 0,
	max: 0,
	sort: 2,
	options: [
		{ id: "e1", label: "جبنة", price: 15, item: "MOD-C", is_default: 0 },
		{ id: "e2", label: "من غير بصل", price: 0, item: null, is_default: 0 },
	],
};

const shawarma = {
	item_code: "shawarma",
	item_name: "شاورما",
	item_group: "Food",
	rate: 85,
	uom: "Nos",
	stock_uom: "Nos",
	is_stock_item: false,
} as POSItem;

beforeEach(() => {
	setActivePinia(createPinia());
	setModifierConfig({
		groups: { Size: size, Extras: extras },
		items: { shawarma: ["Extras", "Size"] },
		item_groups: { Drinks: ["Size"] },
	});
});

describe("modifier config", () => {
	it("uses the item's groups, sorted, else its item group's", () => {
		expect(modifierGroupsFor(shawarma).map((g) => g.name)).toEqual(["Size", "Extras"]);
		expect(modifierGroupsFor({ item_code: "cola", item_group: "Drinks" }).map((g) => g.name)).toEqual([
			"Size",
		]);
		expect(modifierGroupsFor({ item_code: "bread", item_group: "Bakery" })).toEqual([]);
	});

	it("validates required and maximum choices", () => {
		expect(validateChoices([size, extras], { Size: [], Extras: [] })).toEqual(["Size"]);
		expect(validateChoices([size], { Size: ["s1", "s2"] })).toEqual(["Size"]);
		expect(validateChoices([size, extras], { Size: ["s2"], Extras: ["e1", "e2"] })).toEqual([]);
	});

	it("starts from the defaults and prices only billed options", () => {
		const selected = defaultSelection([size, extras]);
		expect(selected).toEqual({ Size: ["s1"], Extras: [] });
		const choices = choicesFromSelection([size, extras], { Size: ["s2"], Extras: ["e1", "e2"] });
		expect(choicesNote(choices)).toBe("كبير، جبنة، من غير بصل");
		expect(choicesExtra(choices)).toBe(35);
	});
});

describe("cart with modifiers", () => {
	it("adds the item with its note and one line per priced option", () => {
		const cart = useCartStore();
		const choices = choicesFromSelection([size, extras], { Size: ["s2"], Extras: ["e1", "e2"] });
		expect(cart.addItemWithModifiers(shawarma, choices).success).toBe(true);
		expect(cart.items.map((i) => [i.item_code, i.qty, i.rate])).toEqual([
			["shawarma", 1, 85],
			["MOD-L", 1, 20],
			["MOD-C", 1, 15],
		]);
		const parent = cart.items[0];
		expect(parent.pos_notes).toBe("كبير، جبنة، من غير بصل");
		expect(cart.items[1].xpos_modifier_parent).toBe(parent.uid);
	});

	it("merges equal choices and keeps modifier quantities in step", () => {
		const cart = useCartStore();
		const choices = choicesFromSelection([size, extras], { Size: ["s2"], Extras: [] });
		cart.addItemWithModifiers(shawarma, choices);
		cart.addItemWithModifiers(shawarma, choices);
		expect(cart.items.length).toBe(2);
		expect(cart.items.map((i) => i.qty)).toEqual([2, 2]);

		cart.updateItemQty(0, 5);
		expect(cart.items.map((i) => i.qty)).toEqual([5, 5]);
		expect(cart.updateItemQty(1, 3).success).toBe(false);

		cart.addItemWithModifiers(shawarma, choicesFromSelection([size], { Size: ["s1"] }));
		expect(cart.items.length).toBe(3);
	});

	it("removes priced modifiers with their item", () => {
		const cart = useCartStore();
		cart.addItemWithModifiers(
			shawarma,
			choicesFromSelection([size, extras], { Size: ["s2"], Extras: ["e1"] }),
		);
		cart.removeItem(0);
		expect(cart.items).toEqual([]);
	});

	it("sends table, order type and line links with the invoice", () => {
		const cart = useCartStore();
		cart.addItemWithModifiers(shawarma, choicesFromSelection([size], { Size: ["s2"] }));
		cart.setTable("T4");
		const data = cart.getInvoiceData("Main", "SHIFT-1");
		expect(data.xpos_table).toBe("T4");
		expect(data.xpos_order_type).toBe("Dine In");
		expect(data.items[1].xpos_modifier_of).toBe(data.items[0].xpos_line_uid);

		cart.setOrderType("Delivery");
		expect(cart.xposTable).toBe("");
		cart.clearCart();
		expect(cart.xposOrderType).toBe("");
		expect(cart.effectiveOrderType).toBe("Takeaway");
	});
});
