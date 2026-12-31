<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">📦 {{ __("Stock") }}</div>
			<select v-if="ctx.branches.length > 1" v-model="branch" class="field w-auto" data-testid="stock-branch" @change="onBranch">
				<option v-for="b in ctx.branches" :key="b.branch" :value="b.branch">🏪 {{ b.branch }}</option>
			</select>
			<span v-else-if="branch" class="text-sm text-muted-foreground">🏪 {{ branch }}</span>
			<nav class="ms-auto flex flex-wrap gap-1 rounded-xl bg-muted p-1 text-sm">
				<button
					v-for="t in shownTabs"
					:key="t.id"
					class="rounded-lg px-3 py-1.5 font-semibold"
					:class="tab === t.id ? 'bg-card text-primary shadow' : 'text-muted-foreground'"
					:data-testid="`stock-tab-${t.id}`"
					@click="setTab(t.id)"
				>
					{{ t.icon }} {{ __(t.label) }}
				</button>
			</nav>
		</header>

		<main class="flex-1 overflow-y-auto p-4 pb-24">
			<p v-if="error" class="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">{{ error }}</p>
			<p v-if="okMsg" class="mb-3 rounded-lg bg-green-50 p-3 text-sm text-green-800 dark:bg-green-950/40 dark:text-green-300">{{ okMsg }}</p>
			<p v-if="!loading && !ctx.branches.length" class="text-sm text-amber-700">{{ __("No branch has a till with a store yet.") }}</p>

			<!-- Balance -->
			<section v-if="tab === 'balance'" class="mx-auto max-w-5xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<input v-model.trim="search" class="field w-56" :placeholder="__('Search')" />
					<label class="flex items-center gap-1 text-sm"><input v-model="onlyLow" type="checkbox" /> {{ __("Running low only") }}</label>
					<span v-if="!balance.hide_costs" class="ms-auto text-sm">{{ __("Stock value") }}: <b>{{ money(balance.total_value) }}</b></span>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Material") }}</th><th>{{ __("Group") }}</th><th>{{ __("In stock") }}</th><th>{{ __("Minimum") }}</th><th v-if="!balance.hide_costs">{{ __("Value") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in shownBalance" :key="r.item" :class="isLow(r) ? 'low' : ''">
							<td><b>{{ r.item_name }}</b></td>
							<td class="text-xs text-muted-foreground">{{ __(r.group) }}</td>
							<td :class="isLow(r) ? 'font-bold text-red-600' : 'font-semibold'">{{ num(r.qty) }} <span class="text-xs text-muted-foreground">{{ __(r.uom) }}</span></td>
							<td class="text-muted-foreground">{{ r.min ? num(r.min) : "—" }}</td>
							<td v-if="!balance.hide_costs">{{ money(r.value) }}</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!loading && !shownBalance.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Receive / transfer / waste / count: one simple form -->
			<section v-if="isForm" class="mx-auto max-w-4xl space-y-3">
				<div class="card space-y-1 text-sm text-muted-foreground">{{ __(FORM_HELP[tab]) }}</div>
				<div v-if="tab === 'transfer'" class="flex flex-wrap items-center gap-2">
					<span class="text-sm">{{ __("From") }} <b>🏪 {{ branch }}</b> {{ __("to") }}</span>
					<select v-model="toBranch" class="field w-auto">
						<option value="">— {{ __("Choose the branch") }} —</option>
						<option v-for="b in ctx.all_branches.filter((x) => x.branch !== branch)" :key="b.branch" :value="b.branch">🏪 {{ b.branch }}</option>
					</select>
				</div>
				<table class="tbl">
					<thead>
						<tr>
							<th>{{ __("Material") }}</th>
							<th v-if="tab === 'count'">{{ __("On the system") }}</th>
							<th>{{ tab === "count" ? __("Found") : __("Quantity") }}</th>
							<th v-if="tab === 'receive'">{{ __("Cost per unit") }}</th>
							<th v-if="tab === 'receive'">{{ __("Total") }}</th>
							<th></th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(r, i) in lines" :key="i">
							<td class="min-w-56">
								<input
									v-model="r.label"
									:list="`items-${tab}`"
									class="field w-full"
									:placeholder="__('Type to search')"
									@change="pickItem(r)"
								/>
								<span v-if="r.item" class="text-[11px] text-muted-foreground">{{ __(itemOf(r.item)?.uom || '') }}</span>
							</td>
							<td v-if="tab === 'count'" class="text-muted-foreground">{{ r.item ? num(stockOf(r.item)) : "" }}</td>
							<td><input v-model.number="r.qty" type="number" min="0" step="any" class="field w-28" /></td>
							<td v-if="tab === 'receive'"><input v-model.number="r.rate" type="number" min="0" step="any" class="field w-28" /></td>
							<td v-if="tab === 'receive'" class="font-semibold">{{ money((r.qty || 0) * (r.rate || 0)) }}</td>
							<td><button class="text-red-600" :title="__('Remove')" @click="lines.splice(i, 1)">✕</button></td>
						</tr>
					</tbody>
				</table>
				<datalist :id="`items-${tab}`">
					<option v-for="it in ctx.items" :key="it.item" :value="label(it)" />
				</datalist>
				<div class="flex flex-wrap items-center gap-2">
					<button class="btn-ghost" @click="addLine">＋ {{ __("Add a material") }}</button>
					<MaterialQuickAdd v-if="tab === 'receive' || tab === 'count'" @added="onNewMaterial" />
					<button v-if="tab === 'count'" class="btn-ghost" @click="fillCount">{{ __("Fill all materials of this branch") }}</button>
				</div>
				<input v-model.trim="note" class="field w-full" :placeholder="tab === 'waste' ? __('Reason (required)') : __('Note (optional)')" />
				<div class="flex items-center gap-3">
					<button class="btn-primary" :disabled="busy || !readyToSave" data-testid="stock-save" @click="save">
						{{ __(SAVE_LABEL[tab]) }}
					</button>
					<span v-if="tab === 'receive'" class="text-sm">{{ __("Total") }}: <b>{{ money(formTotal) }}</b></span>
				</div>

				<div v-if="recent.length" class="pt-4">
					<b class="text-sm">{{ __("Latest in this branch") }}</b>
					<div class="mt-2 space-y-1">
						<button
							v-for="d in recent"
							:key="d.name"
							class="flex w-full items-center gap-2 rounded-lg border bg-card p-2 text-start text-sm hover:bg-muted"
							@click="openDoc(d.name)"
						>
							<span class="chip">{{ __(d.kind) }}</span>
							<span class="text-xs text-muted-foreground" dir="ltr">{{ d.date }}</span>
							<span class="flex-1 truncate">{{ d.note }}</span>
							<span class="text-xs text-muted-foreground">{{ d.lines }} {{ __("lines") }} · {{ d.by }}</span>
							<b v-if="d.value">{{ money(d.value) }}</b>
						</button>
					</div>
				</div>
			</section>

			<!-- Movements -->
			<section v-if="tab === 'moves'" class="mx-auto max-w-5xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<label class="text-sm">{{ __("From") }} <input v-model="fromDate" type="date" class="field w-40" @change="load" /></label>
					<label class="text-sm">{{ __("To") }} <input v-model="toDate" type="date" class="field w-40" @change="load" /></label>
					<input v-model="moveItemLabel" list="items-moves" class="field w-56" :placeholder="__('All materials')" @change="pickMoveItem" />
					<datalist id="items-moves">
						<option v-for="it in ctx.items" :key="it.item" :value="label(it)" />
					</datalist>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Date") }}</th><th>{{ __("Material") }}</th><th>{{ __("Kind") }}</th><th>{{ __("In / out") }}</th><th>{{ __("Balance after") }}</th></tr></thead>
					<tbody>
						<tr v-for="(m, i) in moves" :key="i">
							<td dir="ltr" class="text-xs">{{ m.date }}</td>
							<td>{{ m.item_name }}</td>
							<td><span class="chip">{{ __(m.kind) }}</span></td>
							<td class="font-bold" :class="m.qty < 0 ? 'text-red-600' : 'text-green-700'" dir="ltr">{{ m.qty > 0 ? "+" : "" }}{{ num(m.qty) }}</td>
							<td>{{ num(m.after) }}</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!loading && !moves.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>
		</main>

		<!-- One document -->
		<div v-if="doc" class="fixed inset-0 z-20 flex items-center justify-center bg-black/40 p-4" @click.self="doc = null">
			<div class="max-h-[80vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-card p-4">
				<div class="mb-2 flex items-center gap-2">
					<b>{{ __(doc.kind) }}</b><span class="text-xs text-muted-foreground" dir="ltr">{{ doc.date }} · {{ doc.name }}</span>
					<button class="ms-auto" @click="doc = null">✕</button>
				</div>
				<p v-if="doc.note" class="mb-2 text-sm">{{ doc.note }}</p>
				<p v-if="doc.docstatus === 2" class="mb-2"><span class="chip bad">{{ __("Cancelled") }}</span></p>
				<div v-else-if="doc.part && powers[doc.part]" class="mb-2 flex items-center gap-2">
					<button type="button" class="btn-danger !py-1 text-xs" :disabled="busy" @click="cancelDoc(doc)">✖ {{ __("Cancel it") }}</button>
					<span class="text-xs text-muted-foreground">{{ __("To correct it: cancel it and enter it again.") }}</span>
				</div>
				<table class="tbl">
					<tbody>
						<tr v-for="(l, i) in doc.lines" :key="i">
							<td>{{ l.item_name }}</td>
							<td>{{ num(l.qty) }} {{ __(l.uom) }}</td>
							<td v-if="l.before !== undefined" class="text-xs text-muted-foreground">{{ __("was") }} {{ num(l.before) }}</td>
							<td v-else class="text-xs text-muted-foreground">{{ l.rate ? money(l.rate) : "" }}</td>
						</tr>
					</tbody>
				</table>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
// The simple stock screen (each branch's store): balance, receive, transfer, waste, count, movements.
import { computed, onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";
import { canDo, loadJobAccess } from "@/composables/useJobAccess";
import MaterialQuickAdd, { type NewMaterial } from "@/components/MaterialQuickAdd.vue";

interface Item { item: string; item_name: string; uom: string; group: string; rate: number }
interface Line { label: string; item: string; qty: number | null; rate: number | null }
type Row = Record<string, any>;

const TABS = [
	{ id: "balance", label: "Balance", icon: "📊" },
	{ id: "receive", label: "Receive", icon: "📥" },
	{ id: "transfer", label: "Transfer", icon: "🔁" },
	{ id: "waste", label: "Waste", icon: "🗑" },
	{ id: "count", label: "Count", icon: "📋" },
	{ id: "moves", label: "Movements", icon: "📜" },
];
const FORM_HELP: Record<string, string> = {
	receive: "Goods that came into this branch's store: write the quantity and what one unit cost.",
	transfer: "Goods sent from this branch's store to another branch.",
	waste: "Goods thrown away or used outside sales (spoiled, broken, staff use). Write the reason.",
	count: "What you actually found on the shelves. The balance becomes these numbers; materials you don't write stay as they are.",
};
const SAVE_LABEL: Record<string, string> = { receive: "Save the receipt", transfer: "Send the goods", waste: "Save the waste", count: "Save the count" };

const params = new URLSearchParams(location.search);
// Tabs a job (made by the owner) doesn't include are hidden; the server checks again.
const TAB_PART: Record<string, string | string[]> = { balance: "stock_balance", receive: "stock_receive", transfer: "stock_transfer", waste: "stock_waste", count: "stock_count", moves: "stock_balance" };
const shownTabs = computed(() => TABS.filter((t) => canDo(TAB_PART[t.id])));

const tab = ref(TABS.some((t) => t.id === params.get("tab")) ? String(params.get("tab")) : "balance");
const ctx = ref<{ branches: Row[]; all_branches: Row[]; items: Item[] }>({ branches: [], all_branches: [], items: [] });
const branch = ref(localStorage.getItem("xpos_admin_branch") || "");
const balance = ref<{ rows: Row[]; total_value: number; hide_costs?: number }>({ rows: [], total_value: 0 });
const moves = ref<Row[]>([]);
const recent = ref<Row[]>([]);
const doc = ref<Row | null>(null);
const lines = ref<Line[]>([]);
const note = ref("");
const toBranch = ref("");
const search = ref("");
const onlyLow = ref(false);
const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const fromDate = ref(new Date(Date.now() - 6 * 864e5).toISOString().slice(0, 10));
const toDate = ref(today);
const moveItem = ref("");
const moveItemLabel = ref("");
const busy = ref(false);
const loading = ref(false);
const error = ref("");
const okMsg = ref("");

const isForm = computed(() => ["receive", "transfer", "waste", "count"].includes(tab.value));
const label = (it: Item) => `${it.item_name} — ${it.item}`;
const itemOf = (code: string) => ctx.value.items.find((i) => i.item === code);
const stockOf = (code: string) => balance.value.rows.find((r) => r.item === code)?.qty ?? 0;
const num = (v: number) => Math.round(Number(v || 0) * 1000) / 1000;
const money = (v: number) => Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 2 });
const isLow = (r: Row) => !!r.min && r.qty <= r.min;
const shownBalance = computed(() => {
	const q = search.value.toLowerCase();
	return balance.value.rows.filter((r) => (!q || String(r.item_name).toLowerCase().includes(q)) && (!onlyLow.value || isLow(r) || r.qty < 0));
});
const formTotal = computed(() => lines.value.reduce((a, r) => a + (r.qty || 0) * (r.rate || 0), 0));
const readyToSave = computed(
	() =>
		lines.value.some((r) => r.item && (tab.value === "count" ? r.qty !== null && r.qty !== undefined : (r.qty || 0) > 0)) &&
		(tab.value !== "transfer" || !!toBranch.value) &&
		(tab.value !== "waste" || !!note.value),
);

function blank(): Line {
	return { label: "", item: "", qty: null, rate: null };
}
function addLine() {
	lines.value.push(blank());
}
function onNewMaterial(m: NewMaterial) {
	const it: Item = { item: m.item, item_name: m.item_name, uom: m.uom, group: "", rate: 0 };
	ctx.value.items.push(it);
	let row = lines.value.find((l) => !l.item);
	if (!row) {
		addLine();
		row = lines.value[lines.value.length - 1];
	}
	row.item = it.item;
	row.label = label(it);
}
function pickItem(r: Line) {
	const it = ctx.value.items.find((i) => label(i) === r.label || i.item === r.label || i.item_name === r.label);
	r.item = it?.item || "";
	if (it) {
		r.label = label(it);
		if (tab.value === "receive" && !r.rate) r.rate = it.rate || null;
	}
}
function pickMoveItem() {
	const it = ctx.value.items.find((i) => label(i) === moveItemLabel.value);
	moveItem.value = it?.item || "";
	if (!moveItemLabel.value) moveItem.value = "";
	void load();
}
function fillCount() {
	lines.value = balance.value.rows.map((r) => ({ label: `${r.item_name} — ${r.item}`, item: r.item, qty: null, rate: null }));
}
function resetForm() {
	lines.value = [blank(), blank(), blank()];
	note.value = "";
	toBranch.value = "";
}
function setTab(t: string) {
	tab.value = t;
	error.value = "";
	okMsg.value = "";
	resetForm();
	void load();
}
function onBranch() {
	localStorage.setItem("xpos_admin_branch", branch.value);
	resetForm();
	void load();
}

async function load() {
	if (!branch.value) return;
	loading.value = true;
	error.value = "";
	try {
		if (tab.value === "moves") {
			moves.value =
				(await call<Row[]>("xpos.api.stock_simple.get_movements", {
					branch: branch.value,
					from_date: fromDate.value,
					to_date: toDate.value,
					item: moveItem.value || null,
				})) || [];
		} else {
			balance.value = (await call<typeof balance.value>("xpos.api.stock_simple.get_balance", { branch: branch.value })) || balance.value;
			if (isForm.value) recent.value = (await call<Row[]>("xpos.api.stock_simple.get_recent", { branch: branch.value })) || [];
		}
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		loading.value = false;
	}
}

async function save() {
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		const rows = JSON.stringify(lines.value.filter((r) => r.item).map((r) => ({ item: r.item, qty: r.qty ?? 0, rate: r.rate || 0 })));
		const args: Record<string, unknown> = { rows, note: note.value || null };
		let method = "";
		if (tab.value === "transfer") {
			method = "transfer";
			Object.assign(args, { from_branch: branch.value, to_branch: toBranch.value });
		} else {
			method = tab.value;
			args.branch = branch.value;
		}
		const r = await call<Row>(`xpos.api.stock_simple.${method}`, args);
		okMsg.value = r?.pending
			? `⏳ ${r.message}`
			: tab.value === "count" && !r?.name
				? __("Everything matched: nothing changed.")
				: `✓ ${__("Saved")} (${r?.name || ""})`;
		resetForm();
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

const powers = ref<Record<string, boolean>>({});
async function cancelDoc(d: Row) {
	const reason = window.prompt(__("Cancel {0}? Write why:", [`${__(d.kind)} · ${d.date}`]));
	if (!reason || !reason.trim()) return;
	busy.value = true;
	error.value = "";
	try {
		await call("xpos.api.undo.cancel_stock_document", { name: d.name, reason });
		doc.value = null;
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

async function openDoc(name: string) {
	try {
		doc.value = (await call<Row>("xpos.api.stock_simple.get_document", { name })) || null;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

onMounted(async () => {
	await loadJobAccess();
	if (!shownTabs.value.some((t) => t.id === tab.value) && shownTabs.value[0]) tab.value = shownTabs.value[0].id;
	loading.value = true;
	try {
		ctx.value = (await call<typeof ctx.value>("xpos.api.stock_simple.get_stock_context")) || ctx.value;
		powers.value = (await call<Record<string, boolean>>("xpos.api.undo.powers").catch(() => ({}))) || {};
		if (!ctx.value.branches.some((b) => b.branch === branch.value)) branch.value = ctx.value.branches[0]?.branch || "";
		resetForm();
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		loading.value = false;
	}
});
</script>

<style scoped>
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; background: hsl(var(--card)); border-radius: 12px; overflow: hidden; }
.low { background: rgb(254 242 242 / 0.6); }
</style>
