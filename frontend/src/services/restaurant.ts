/**
 * Restaurant helpers: item modifiers (cached for offline use), order types and tables.
 */
import { call } from "@/services/api";
import type { POSItem } from "@/types/pos.types";

export type OrderType = "Takeaway" | "Delivery" | "Dine In";
/** Item group of the billing items created for priced modifiers (see Item Modifier Group). */
export const MODIFIER_ITEM_GROUP = "Modifiers";
export const ORDER_TYPES: OrderType[] = ["Takeaway", "Delivery", "Dine In"];

export interface ModifierOption {
	id: string;
	label: string;
	price: number;
	item?: string | null;
	is_default: number;
}

export interface ModifierGroup {
	name: string;
	label: string;
	/** Minimum number of choices; 1 or more makes the group required. */
	min: number;
	/** Maximum number of choices; 0 means no limit. */
	max: number;
	sort: number;
	options: ModifierOption[];
}

export interface ModifierConfig {
	groups: Record<string, ModifierGroup>;
	items: Record<string, string[]>;
	item_groups: Record<string, string[]>;
}

export interface ModifierChoice {
	group: string;
	groupLabel: string;
	option: ModifierOption;
}

const CONFIG_KEY = "xpos_modifier_config";
const EMPTY: ModifierConfig = { groups: {}, items: {}, item_groups: {} };

let config: ModifierConfig = readCached();

function readCached(): ModifierConfig {
	try {
		const raw = localStorage.getItem(CONFIG_KEY);
		return raw ? { ...EMPTY, ...JSON.parse(raw) } : EMPTY;
	} catch {
		return EMPTY;
	}
}

/** Fetch the modifier setup; on failure (offline) the last cached copy stays in use. */
export async function refreshModifierConfig(posProfile?: string): Promise<ModifierConfig> {
	try {
		const fresh = await call<ModifierConfig>("xpos.api.restaurant.get_modifier_config", {
			pos_profile: posProfile || null,
		});
		if (fresh && typeof fresh === "object") {
			config = { ...EMPTY, ...fresh };
			try {
				localStorage.setItem(CONFIG_KEY, JSON.stringify(config));
			} catch {
				/* storage full: keep the in-memory copy */
			}
		}
	} catch {
		/* offline: cached copy */
	}
	return config;
}

export function setModifierConfig(value: ModifierConfig): void {
	config = { ...EMPTY, ...value };
}

/** Modifier groups for an item: its own, else its item group's (inherited down the tree). */
export function modifierGroupsFor(item: Pick<POSItem, "item_code" | "item_group">): ModifierGroup[] {
	const names =
		config.items[item.item_code] || (item.item_group ? config.item_groups[item.item_group] : null) || [];
	return names
		.map((name) => config.groups[name])
		.filter((g): g is ModifierGroup => !!g && g.options.length > 0)
		.sort((a, b) => a.sort - b.sort);
}

/** Problems with a selection, one message per group; empty when the selection is valid. */
export function validateChoices(groups: ModifierGroup[], selected: Record<string, string[]>): string[] {
	const problems: string[] = [];
	for (const group of groups) {
		const count = (selected[group.name] || []).length;
		if (group.min && count < group.min) problems.push(group.name);
		else if (group.max && count > group.max) problems.push(group.name);
	}
	return problems;
}

export function defaultSelection(groups: ModifierGroup[]): Record<string, string[]> {
	const selected: Record<string, string[]> = {};
	for (const group of groups) {
		let ids = group.options.filter((o) => o.is_default).map((o) => o.id);
		if (group.max) ids = ids.slice(0, group.max);
		if (!ids.length && group.min === 1 && group.max === 1 && group.options.length)
			ids = [group.options[0].id];
		selected[group.name] = ids;
	}
	return selected;
}

export function choicesFromSelection(
	groups: ModifierGroup[],
	selected: Record<string, string[]>,
): ModifierChoice[] {
	const choices: ModifierChoice[] = [];
	for (const group of groups) {
		for (const option of group.options) {
			if ((selected[group.name] || []).includes(option.id)) {
				choices.push({ group: group.name, groupLabel: group.label, option });
			}
		}
	}
	return choices;
}

/** The note the kitchen and the receipt show for the chosen options. */
export function choicesNote(choices: ModifierChoice[]): string {
	return choices.map((c) => c.option.label).join("، ");
}

export function choicesSignature(choices: ModifierChoice[]): string {
	return choices
		.map((c) => c.option.id)
		.sort()
		.join(",");
}

export function choicesExtra(choices: ModifierChoice[]): number {
	return choices.reduce((sum, c) => sum + (c.option.item ? Number(c.option.price) || 0 : 0), 0);
}

// ------------------------------------------------------------------ tables

export interface TableInfo {
	name: string;
	floor: string;
	seats: number;
	status: "Free" | "Occupied";
	invoice: string | null;
	grand_total: number;
	total_qty: number;
	customer_name: string | null;
	since: string | null;
}

export async function fetchTables(posProfile: string): Promise<{ tables: TableInfo[]; server_time: string }> {
	return call("xpos.api.restaurant.get_tables", { pos_profile: posProfile });
}

export async function transferTable(posProfile: string, invoice: string, table: string) {
	return call<{ invoice: string; table: string; modified: string }>("xpos.api.restaurant.transfer_table", {
		pos_profile: posProfile,
		invoice,
		table,
	});
}

export async function mergeTabs(posProfile: string, sourceInvoice: string, targetInvoice: string) {
	return call<{ invoice: string; grand_total: number; modified: string }>(
		"xpos.api.restaurant.merge_tabs",
		{
			pos_profile: posProfile,
			source_invoice: sourceInvoice,
			target_invoice: targetInvoice,
		},
	);
}
