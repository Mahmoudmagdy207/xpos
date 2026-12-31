/**
 * Restaurant helpers: item modifiers (cached for offline use), order types and tables.
 */
import { call } from "@/services/api";
import __ from "@/lib/translate";
import type { POSItem } from "@/types/pos.types";
import { dbStamp } from "@/utils/dbTime";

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
	/** Busy on another cashier computer of the branch (shared over the shop network offline). */
	elsewhere?: string;
}

export async function fetchTables(posProfile: string): Promise<{ tables: TableInfo[]; server_time: string }> {
	const result = await call<{ tables: TableInfo[]; server_time: string }>("xpos.api.restaurant.get_tables", {
		pos_profile: posProfile,
	});
	const { isOnline } = await import("@/utils");
	if (isOnline()) return result;
	// No internet: the tables as last seen, plus the orders held on this computer and (when the
	// branch links its tills) the tables busy on the other cashier computers.
	const tables = (result?.tables || []).map((t) => ({ ...t }));
	// A server order paid on this computer since the list was saved: the table is free.
	const paid = await paidHereServerNames();
	for (const t of tables) {
		if (t.invoice && paid.has(t.invoice)) {
			Object.assign(t, { status: "Free", invoice: null, grand_total: 0, total_qty: 0, customer_name: null, since: null });
		}
	}
	for (const held of await localTableOrders(posProfile)) {
		const t = tables.find((x) => x.name === held.table);
		if (!t) continue;
		Object.assign(t, {
			status: "Occupied",
			invoice: held.invoice,
			grand_total: held.grand_total,
			total_qty: held.total_qty,
			customer_name: held.customer_name,
			since: held.since,
			elsewhere: undefined,
		});
	}
	try {
		const { lanTableStates } = await import("@/services/lanTables");
		for (const st of await lanTableStates()) {
			const t = tables.find((x) => x.name === st.table);
			if (!t || (t.invoice && t.invoice.startsWith("LOCAL-HELD-"))) continue;
			if (st.status === "Occupied") {
				Object.assign(t, {
					status: "Occupied",
					invoice: null,
					grand_total: st.grand_total,
					total_qty: st.total_qty || 0,
					customer_name: st.customer_name || null,
					since: st.since || null,
					elsewhere: st.device || "?",
				});
			} else if (t.elsewhere || !t.invoice || t.invoice === st.invoice) {
				Object.assign(t, { status: "Free", invoice: null, grand_total: 0, total_qty: 0, customer_name: null, since: null, elsewhere: undefined });
			}
		}
	} catch {
		/* not linked */
	}
	return { ...result, tables };
}

export interface LocalTableOrder {
	table: string;
	invoice: string;
	grand_total: number;
	total_qty: number;
	customer_name: string | null;
	since: string | null;
}

/**
 * Server orders (drafts) that were paid on this computer: a paid sale kept here carries the
 * server name of the order it closed, whether it already went up or not.
 */
export async function paidHereServerNames(): Promise<Set<string>> {
	const out = new Set<string>();
	const desk = (window as unknown as { electronAPI?: { db?: { getPendingInvoices?: (s?: string) => Promise<unknown[]> } } })
		.electronAPI;
	if (!desk?.db?.getPendingInvoices) return out;
	const rows = ((await desk.db.getPendingInvoices().catch(() => [])) || []) as Record<string, any>[];
	for (const row of rows) {
		if (["deleted", "cancelled"].includes(String(row.status))) continue;
		let data: any = row.data;
		try {
			while (typeof data === "string") data = JSON.parse(data);
		} catch {
			continue;
		}
		if (!data || data.is_draft || data.is_return) continue;
		const name = typeof data.name === "string" ? data.name : "";
		if (name && !name.startsWith("LOCAL")) out.add(name);
	}
	return out;
}

/** Orders held on this computer (not on the server yet) that sit on a table. */
export async function localTableOrders(posProfile: string): Promise<LocalTableOrder[]> {
	const desk = (window as unknown as { electronAPI?: { db?: { getPendingInvoices?: (s?: string) => Promise<unknown[]> } } })
		.electronAPI;
	if (!desk?.db?.getPendingInvoices) return [];
	const rows = ((await desk.db.getPendingInvoices().catch(() => [])) || []) as Record<string, any>[];
	const out: LocalTableOrder[] = [];
	for (const row of rows) {
		if (!["pending", "failed"].includes(String(row.status))) continue;
		let data: any = row.data;
		try {
			while (typeof data === "string") data = JSON.parse(data);
		} catch {
			continue;
		}
		if (!data?.is_draft || !data.xpos_table) continue;
		if (data.pos_profile && data.pos_profile !== posProfile) continue;
		out.push({
			table: String(data.xpos_table),
			invoice: `LOCAL-HELD-${row.id}`,
			grand_total: Number(row.grand_total) || 0,
			total_qty: (data.items || []).reduce((n: number, i: any) => n + (Number(i.qty) || 0), 0),
			customer_name: data.customer_name || row.customer_name || null,
			since: dbStamp(row.created_at) || null,
		});
	}
	return out;
}

type DeskDb = {
	getPendingInvoice: (id: number) => Promise<{ data: Record<string, any>; grand_total: number } | null>;
	updatePendingInvoice: (id: number, updates: Record<string, unknown>) => Promise<boolean>;
	deletePendingInvoice: (id: number) => Promise<boolean>;
};
const deskDb = (): DeskDb | null =>
	((window as unknown as { electronAPI?: { db?: DeskDb } }).electronAPI?.db as DeskDb) || null;
const localHeldId = (name: string) => (name.startsWith("LOCAL-HELD-") ? Number(name.slice(11)) : 0);

export async function transferTable(posProfile: string, invoice: string, table: string) {
	// An order held on this computer (no internet): moved here, it goes up on its new table.
	const id = localHeldId(invoice);
	const db = deskDb();
	if (id && db) {
		const row = await db.getPendingInvoice(id);
		if (!row) throw new Error(__("Order not found"));
		await db.updatePendingInvoice(id, { data: JSON.stringify({ ...row.data, xpos_table: table, xpos_order_type: "Dine In" }) });
		void import("@/services/lanTables").then(({ announceTable }) => {
			announceTable(String(row.data.xpos_table || ""), "Free", invoice);
			announceTable(table, "Occupied", invoice, row.grand_total, row.data.customer_name);
		});
		return { invoice, table, modified: "" };
	}
	return call<{ invoice: string; table: string; modified: string }>("xpos.api.restaurant.transfer_table", {
		pos_profile: posProfile,
		invoice,
		table,
	});
}

export async function mergeTabs(posProfile: string, sourceInvoice: string, targetInvoice: string) {
	const src = localHeldId(sourceInvoice);
	const dst = localHeldId(targetInvoice);
	const db = deskDb();
	if ((src || dst) && db) {
		if (!src || !dst) throw new Error(__("Merging an order held on this computer with a server order needs the internet."));
		const a = await db.getPendingInvoice(src);
		const b = await db.getPendingInvoice(dst);
		if (!a || !b) throw new Error(__("Order not found"));
		const items = [...(b.data.items || []), ...(a.data.items || [])];
		const total = (Number(a.grand_total) || 0) + (Number(b.grand_total) || 0);
		await db.updatePendingInvoice(dst, { data: JSON.stringify({ ...b.data, items }), grand_total: total });
		await db.deletePendingInvoice(src);
		void import("@/services/lanTables").then(({ announceTable }) => {
			announceTable(String(a.data.xpos_table || ""), "Free", sourceInvoice);
			announceTable(String(b.data.xpos_table || ""), "Occupied", targetInvoice, total, b.data.customer_name);
		});
		return { invoice: targetInvoice, grand_total: total, modified: "" };
	}
	return call<{ invoice: string; grand_total: number; modified: string }>(
		"xpos.api.restaurant.merge_tabs",
		{
			pos_profile: posProfile,
			source_invoice: sourceInvoice,
			target_invoice: targetInvoice,
		},
	);
}
