<template>
	<div class="flex h-full flex-col overflow-hidden bg-muted/30">
		<header
			class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-2.5"
		>
			<h1 class="flex items-center gap-2 text-lg font-extrabold">
				<LayoutGrid class="h-5 w-5 text-primary" /> {{ __("Tables") }}
			</h1>
			<div class="ms-3 flex gap-1 overflow-x-auto">
				<button
					v-if="floors.length > 1"
					class="whitespace-nowrap rounded-full px-3 py-1 text-sm font-semibold"
					:class="
						activeFloor === null
							? 'bg-primary text-primary-foreground'
							: 'bg-muted text-muted-foreground hover:bg-muted/70'
					"
					@click="activeFloor = null"
				>
					{{ __("All") }}
				</button>
				<button
					v-for="floor in floors.length > 1 ? floors : []"
					:key="floor"
					class="whitespace-nowrap rounded-full px-3 py-1 text-sm font-semibold"
					:class="
						activeFloor === floor
							? 'bg-primary text-primary-foreground'
							: 'bg-muted text-muted-foreground hover:bg-muted/70'
					"
					@click="activeFloor = floor"
				>
					{{ floor || __("Main") }}
				</button>
			</div>
			<div class="ms-auto flex items-center gap-3 text-xs font-medium text-muted-foreground">
				<span class="flex items-center gap-1"
					><span class="h-2.5 w-2.5 rounded-full bg-emerald-500" /> {{ __("Available") }}
					{{ counts.free }}</span
				>
				<span class="flex items-center gap-1"
					><span class="h-2.5 w-2.5 rounded-full bg-orange-500" /> {{ __("Occupied") }}
					{{ counts.busy }}</span
				>
				<button
					class="rounded-md border border-border p-1.5 hover:bg-muted"
					:title="__('Refresh')"
					@click="load"
				>
					<RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
				</button>
			</div>
		</header>

		<div
			v-if="picking"
			class="flex flex-none items-center justify-between gap-2 bg-blue-600 px-4 py-2 text-sm font-semibold text-white"
		>
			<span>{{ pickingText }}</span>
			<button class="rounded bg-white/20 px-2 py-0.5" @click="picking = null">
				{{ __("Cancel") }}
			</button>
		</div>

		<main class="min-h-0 flex-1 overflow-y-auto p-4">
			<p v-if="!loading && !tables.length" class="py-16 text-center text-muted-foreground">
				{{ __("No tables yet. Add them in Restaurant Table.") }}
			</p>
			<div class="grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-3">
				<button
					v-for="table in visibleTables"
					:key="table.name"
					class="relative flex aspect-[4/3] flex-col justify-between rounded-2xl border-2 p-3 text-start shadow-sm transition-transform active:scale-[0.98]"
					:class="cardClass(table)"
					:data-testid="`table-${table.name}`"
					@click="onTableClick(table)"
				>
					<div class="flex items-start justify-between">
						<span class="text-2xl font-black">{{ table.name }}</span>
						<span class="flex items-center gap-0.5 text-xs opacity-70"
							><Users class="h-3.5 w-3.5" />{{ table.seats }}</span
						>
					</div>
					<div v-if="table.status === 'Occupied'" class="space-y-0.5">
						<div class="text-lg font-bold">{{ money(table.grand_total) }}</div>
						<div class="flex items-center justify-between text-xs opacity-80">
							<span>{{ table.total_qty }} {{ __("items") }}</span>
							<span class="font-mono">{{ elapsed(table.since) }}</span>
						</div>
					</div>
					<div v-else class="text-sm font-semibold opacity-70">{{ __("Available") }}</div>
					<span
						v-if="table.name === cartStore.xposTable"
						class="absolute -top-2 end-2 rounded-full bg-primary px-2 py-0.5 text-[10px] font-bold text-primary-foreground"
						>{{ __("Current") }}</span
					>
				</button>
			</div>
		</main>

		<!-- actions for an occupied table -->
		<div
			v-if="selected"
			class="fixed inset-0 z-[70] flex items-end justify-center bg-black/40 sm:items-center"
			@click.self="selected = null"
		>
			<div
				class="w-full max-w-sm rounded-t-2xl bg-card p-4 shadow-2xl sm:rounded-2xl"
				data-testid="table-actions"
			>
				<div class="mb-3 flex items-baseline justify-between">
					<h2 class="text-xl font-black">{{ selected.name }}</h2>
					<span class="text-lg font-bold">{{ money(selected.grand_total) }}</span>
				</div>
				<div class="grid gap-2">
					<button
						class="flex items-center gap-2 rounded-xl border border-border px-4 py-3 font-semibold text-start hover:bg-muted"
						data-testid="table-open"
						@click="openTab(selected)"
					>
						<FolderOpen class="h-4 w-4" /> {{ __("Open order") }}
					</button>
					<button
						class="flex items-center gap-2 rounded-xl border border-border px-4 py-3 font-semibold text-start hover:bg-muted"
						data-testid="table-move"
						@click="startPicking('move', selected)"
					>
						<ArrowRightLeft class="h-4 w-4" /> {{ __("Move to another table") }}
					</button>
					<button
						class="flex items-center gap-2 rounded-xl border border-border px-4 py-3 font-semibold text-start hover:bg-muted"
						data-testid="table-merge"
						@click="startPicking('merge', selected)"
					>
						<Merge class="h-4 w-4" /> {{ __("Merge into another table") }}
					</button>
					<button
						class="flex items-center gap-2 rounded-xl border border-border px-4 py-3 font-semibold text-start hover:bg-muted justify-center text-muted-foreground"
						@click="selected = null"
					>
						{{ __("Cancel") }}
					</button>
				</div>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { ArrowRightLeft, FolderOpen, LayoutGrid, Merge, RefreshCw, Users } from "lucide-vue-next";
import { useCartStore } from "@/stores/cartStore";
import { usePosStore } from "@/stores/posStore";
import { showError, showSuccess } from "@/services/api";
import { useMoney } from "@/composables/useMoney";
import { __ } from "@/lib/translate";
import { fetchTables, mergeTabs, transferTable, type TableInfo } from "@/services/restaurant";
import { mergeSentRecords } from "@/services/kitchen";

const cartStore = useCartStore();
const posStore = usePosStore();
const router = useRouter();
const { money } = useMoney();

const tables = ref<TableInfo[]>([]);
const loading = ref(false);
const activeFloor = ref<string | null>(null);
const selected = ref<TableInfo | null>(null);
const picking = ref<{ mode: "move" | "merge"; from: TableInfo } | null>(null);
const now = ref(Date.now());
let clockOffset = 0;
let timer: ReturnType<typeof setInterval> | null = null;
let clock: ReturnType<typeof setInterval> | null = null;

const floors = computed(() => [...new Set(tables.value.map((t) => t.floor))]);
const visibleTables = computed(() =>
	tables.value.filter((t) => activeFloor.value === null || t.floor === activeFloor.value),
);
const counts = computed(() => ({
	free: tables.value.filter((t) => t.status === "Free").length,
	busy: tables.value.filter((t) => t.status === "Occupied").length,
}));
const pickingText = computed(() =>
	picking.value?.mode === "move"
		? __("Choose a free table to move {0} to", [picking.value.from.name])
		: __("Choose the table to merge {0} into", [picking.value?.from.name || ""]),
);

function parse(value: string | null): number {
	if (!value) return Date.now();
	const t = new Date(value.includes("T") ? value : value.replace(" ", "T")).getTime();
	return Number.isNaN(t) ? Date.now() : t;
}
function elapsed(since: string | null): string {
	const minutes = Math.max(0, Math.floor((now.value - clockOffset - parse(since)) / 60000));
	return minutes >= 60 ? `${Math.floor(minutes / 60)}h ${minutes % 60}m` : `${minutes}m`;
}
function cardClass(table: TableInfo): string {
	if (picking.value) {
		const ok =
			table.name !== picking.value.from.name &&
			(picking.value.mode === "move" ? table.status === "Free" : table.status === "Occupied");
		if (!ok) return "border-border bg-card opacity-40";
	}
	return table.status === "Occupied"
		? "border-orange-400 bg-orange-50 text-orange-900 dark:bg-orange-900/20 dark:text-orange-100"
		: "border-emerald-300 bg-emerald-50 text-emerald-900 dark:bg-emerald-900/20 dark:text-emerald-100";
}

async function load() {
	if (!posStore.profileName) return;
	loading.value = true;
	try {
		const result = await fetchTables(posStore.profileName);
		tables.value = result.tables || [];
		if (result.server_time) clockOffset = Date.now() - parse(result.server_time);
		if (activeFloor.value !== null && !floors.value.includes(activeFloor.value)) activeFloor.value = null;
	} catch (e) {
		showError(__("Could not load tables: {0}", [String((e as Error)?.message || e)]));
	} finally {
		loading.value = false;
	}
}

/** An unsaved cart would be lost by opening another tab. */
function hasUnsavedCart(): boolean {
	return !cartStore.isEmpty && !cartStore.currentDraftName;
}

async function onTableClick(table: TableInfo) {
	if (picking.value) return finishPicking(table);
	if (table.status === "Occupied") {
		selected.value = table;
		return;
	}
	// Free table: seat the current order there.
	if (cartStore.currentDraftName && cartStore.xposTable && cartStore.xposTable !== table.name) {
		try {
			await transferTable(posStore.profileName, cartStore.currentDraftName, table.name);
			cartStore.setTable(table.name);
			showSuccess(__("Moved to table {0}", [table.name]));
		} catch (e) {
			showError(String((e as Error)?.message || e));
			return;
		}
	} else {
		cartStore.setTable(table.name);
	}
	void router.push("/pos");
}

async function openTab(table: TableInfo) {
	selected.value = null;
	if (table.elsewhere) {
		showError(__("Table {0} is open on cashier {1}. Add to it from there.", [table.name, table.elsewhere]));
		return;
	}
	if (!table.invoice) return;
	if (cartStore.currentDraftName === table.invoice) {
		void router.push("/pos");
		return;
	}
	if (hasUnsavedCart()) {
		showError(__("Save the current order as draft (or clear it) before opening another table"));
		return;
	}
	const ok = await cartStore.loadDraftInvoice(table.invoice);
	if (!ok) {
		const { isOnline } = await import("@/utils");
		showError(
			!isOnline() && !table.invoice.startsWith("LOCAL-HELD-")
				? __("The order of table {0} was opened before the internet dropped; it opens when it is back.", [table.name])
				: __("Could not open the order of table {0}", [table.name]),
		);
		return;
	}
	void router.push("/pos");
}

/** The order already went to the kitchen: the packing station gets a paper with the new table. */
async function tellPacking(kind: "move" | "merge", from: TableInfo, to: TableInfo) {
	try {
		const { kitchenEnabled, kotOnPayment } = await import("@/services/kitchen");
		const profile = posStore.posProfile as never;
		if (!kitchenEnabled(profile) || kotOnPayment(profile)) return;
		const { printTableMoveSlip, receiptNumber } = await import("@/services/packing");
		const { useAuthStore } = await import("@/stores/authStore");
		const order = from.invoice ? await receiptNumber(from.invoice, posStore.profileName || "") : "";
		const ok = await printTableMoveSlip(profile, { kind, from: from.name, to: to.name, order, cashier: useAuthStore().userFullName || "" });
		if (!ok && (posStore.posProfile as { xpos_packing_printer_ip?: string } | null)?.xpos_packing_printer_ip) {
			showError(__("The packing printer did not answer: tell the packing station the table changed."));
		}
	} catch {
		/* a paper is a help: the move itself is done */
	}
}

function startPicking(mode: "move" | "merge", table: TableInfo) {
	selected.value = null;
	picking.value = { mode, from: table };
}

async function finishPicking(target: TableInfo) {
	const pick = picking.value;
	if (!pick || target.name === pick.from.name || !pick.from.invoice) return;
	try {
		if (pick.mode === "move") {
			if (target.status !== "Free") return;
			await transferTable(posStore.profileName, pick.from.invoice, target.name);
			if (cartStore.currentDraftName === pick.from.invoice) cartStore.setTable(target.name);
			showSuccess(__("Table {0} moved to {1}", [pick.from.name, target.name]));
			void tellPacking("move", pick.from, target);
		} else {
			if (target.status !== "Occupied" || !target.invoice) return;
			if (
				cartStore.currentDraftName === pick.from.invoice ||
				cartStore.currentDraftName === target.invoice
			) {
				showError(__("Close the open order on the cart before merging it"));
				return;
			}
			await mergeTabs(posStore.profileName, pick.from.invoice, target.invoice);
			mergeSentRecords(pick.from.invoice, target.invoice);
			showSuccess(__("Table {0} merged into {1}", [pick.from.name, target.name]));
			void tellPacking("merge", pick.from, target);
		}
	} catch (e) {
		showError(String((e as Error)?.message || e));
	} finally {
		picking.value = null;
		await load();
	}
}

onMounted(() => {
	void load();
	timer = setInterval(() => void load(), 15000);
	clock = setInterval(() => (now.value = Date.now()), 30000);
});
onBeforeUnmount(() => {
	if (timer) clearInterval(timer);
	if (clock) clearInterval(clock);
});
</script>
