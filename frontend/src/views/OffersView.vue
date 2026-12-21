<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">🎁 {{ __("Offers") }}</div>
			<nav class="ms-auto flex flex-wrap gap-1 rounded-xl bg-muted p-1 text-sm">
				<button
					v-for="f in FILTERS"
					:key="f.id"
					class="rounded-lg px-3 py-1.5 font-semibold"
					:class="filter === f.id ? 'bg-card text-primary shadow' : 'text-muted-foreground'"
					@click="filter = f.id"
				>
					{{ __(f.label) }}
				</button>
			</nav>
		</header>

		<main class="flex-1 overflow-y-auto p-4 pb-24">
			<p v-if="error" class="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">{{ error }}</p>
			<p v-if="okMsg" class="mb-3 rounded-lg bg-green-50 p-3 text-sm text-green-800 dark:bg-green-950/40 dark:text-green-300">{{ okMsg }}</p>

			<section class="mx-auto max-w-3xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<select v-if="data.branches.length > 1" v-model="branchFilter" class="field w-auto">
						<option value="">🏢 {{ __("All branches") }}</option>
						<option v-for="b in data.branches" :key="b" :value="b">🏪 {{ b }}</option>
					</select>
					<button v-if="data.can_edit" class="btn-primary ms-auto !py-1.5 text-sm" @click="newOffer">＋ {{ __("New offer") }}</button>
				</div>
				<p v-if="!data.can_edit" class="text-xs text-muted-foreground">👁 {{ __("Only the owner changes the offers.") }}</p>

				<div v-for="o in shown" :key="o.name" class="card flex flex-wrap items-center gap-2" :class="o.status === 'on' ? '' : 'opacity-60'">
					<span class="text-xl">{{ KIND_ICON[o.kind] }}</span>
					<div class="min-w-0 flex-1">
						<b>{{ o.name }}</b>
						<span class="chip ms-1" :class="STATUS_CLASS[o.status]">{{ __(STATUS_LABEL[o.status]) }}</span>
						<div class="text-xs text-muted-foreground">{{ summary(o) }}</div>
						<div class="text-xs text-muted-foreground">
							🏪 {{ o.branch || __("Every branch") }}
							<span v-if="o.from_date || o.to_date" dir="ltr"> · {{ o.from_date }} → {{ o.to_date || "…" }}</span>
							<span v-if="!o.auto"> · {{ __("The cashier picks it") }}</span>
						</div>
					</div>
					<div v-if="data.can_edit" class="flex gap-1">
						<button class="btn-ghost !py-1 text-xs" @click="toggle(o)">{{ o.active ? "⏸ " + __("Stop") : "▶ " + __("Start") }}</button>
						<button class="btn-ghost !py-1 text-xs" @click="editOffer(o)">✏️</button>
						<button class="btn-ghost !py-1 text-xs text-red-600" @click="remove(o)">🗑</button>
					</div>
				</div>
				<p v-if="!shown.length" class="text-sm text-muted-foreground">{{ __("No offers.") }}</p>
			</section>

			<!-- One offer -->
			<div v-if="form" class="fixed inset-0 z-20 flex items-center justify-center bg-black/40 p-4" @click.self="form = null">
				<div class="max-h-[92vh] w-full max-w-lg space-y-3 overflow-y-auto rounded-2xl bg-card p-4">
					<div class="flex items-center"><b>{{ form.old_name ? form.old_name : __("New offer") }}</b><button class="ms-auto" @click="form = null">✕</button></div>
					<label class="col">{{ __("Offer name") }}<input v-model.trim="form.name" class="field" :placeholder="__('e.g. Wings week, Friday 10%')" /></label>

					<div class="grid grid-cols-3 gap-1">
						<button
							v-for="k in KINDS"
							:key="k"
							type="button"
							class="rounded-lg border px-2 py-2 text-sm"
							:class="form.kind === k ? 'border-primary bg-primary/10 font-bold text-primary' : 'border-border'"
							@click="form.kind = k"
						>
							{{ KIND_ICON[k] }} {{ __(KIND_LABEL[k]) }}
						</button>
					</div>

					<template v-if="form.kind !== 'bill'">
						<div class="flex gap-3 text-sm">
							<label class="flex items-center gap-1"><input v-model="form.on" type="radio" value="item" /> {{ __("On an item") }}</label>
							<label class="flex items-center gap-1"><input v-model="form.on" type="radio" value="group" /> {{ __("On a whole menu group") }}</label>
						</div>
						<label v-if="form.on === 'item'" class="col">{{ __("Item") }}
							<select v-model="form.item" class="field"><option v-for="i in data.items" :key="i.item" :value="i.item">{{ i.item_name }}</option></select>
						</label>
						<label v-else class="col">{{ __("Menu group") }}
							<select v-model="form.group" class="field"><option v-for="g in data.groups" :key="g" :value="g">{{ g }}</option></select>
						</label>
					</template>

					<template v-if="form.kind === 'discount'">
						<div class="flex flex-wrap gap-3 text-sm">
							<label class="flex items-center gap-1"><input v-model="form.discount_type" type="radio" value="percent" /> {{ __("Percent off") }}</label>
							<label class="flex items-center gap-1"><input v-model="form.discount_type" type="radio" value="amount" /> {{ __("Amount off each") }}</label>
							<label class="flex items-center gap-1"><input v-model="form.discount_type" type="radio" value="price" /> {{ __("Offer price") }}</label>
						</div>
						<label class="row">{{ form.discount_type === "percent" ? __("Percent") : form.discount_type === "amount" ? __("Amount off") : __("New price") }}<input v-model.number="form.value" type="number" min="0" step="any" class="field w-28" /></label>
						<label class="row">{{ __("From a quantity of (optional)") }}<input v-model.number="form.min_qty" type="number" min="0" class="field w-24" /></label>
					</template>

					<template v-if="form.kind === 'free'">
						<label class="row">{{ __("When the customer buys") }}<input v-model.number="form.min_qty" type="number" min="1" class="field w-24" /></label>
						<label class="col">{{ __("They get free") }}
							<select v-model="form.free_item" class="field"><option v-for="i in data.items" :key="i.item" :value="i.item">{{ i.item_name }}</option></select>
						</label>
						<label class="row">{{ __("How many free") }}<input v-model.number="form.free_qty" type="number" min="1" class="field w-24" /></label>
					</template>

					<template v-if="form.kind === 'bill'">
						<label class="row">{{ __("Percent off the bill") }}<input v-model.number="form.value" type="number" min="1" max="100" class="field w-24" /></label>
						<label class="row">{{ __("When the bill reaches (optional)") }}<input v-model.number="form.min_amt" type="number" min="0" class="field w-28" /></label>
					</template>

					<label class="col">{{ __("Branch") }}
						<select v-model="form.branch" class="field">
							<option v-if="data.all_branches !== false" value="">🏢 {{ __("Every branch") }}</option>
							<option v-for="b in data.branches" :key="b" :value="b">🏪 {{ b }}</option>
						</select>
					</label>
					<div class="grid grid-cols-2 gap-2">
						<label class="col">{{ __("From day") }}<input v-model="form.from_date" type="date" class="field" /></label>
						<label class="col">{{ __("To day (optional)") }}<input v-model="form.to_date" type="date" class="field" /></label>
					</div>
					<label class="flex items-center gap-2 text-sm"><input v-model="form.auto" type="checkbox" :true-value="1" :false-value="0" /> {{ __("Applies by itself (otherwise the cashier picks it)") }}</label>
					<p class="rounded-lg bg-muted p-2 text-sm">📝 {{ summary(form) }}</p>
					<button class="btn-primary w-full" :disabled="busy || !form.name" @click="save">{{ __("Save") }}</button>
				</div>
			</div>
		</main>
	</div>
</template>

<script setup lang="ts">
// Offers per branch or for all: a discount on an item / group, a free item, or a bill discount.
import { computed, onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";

type Row = Record<string, any>;
const KINDS = ["discount", "free", "bill"];
const KIND_LABEL: Record<string, string> = { discount: "Discount", free: "Free item", bill: "Bill discount" };
const KIND_ICON: Record<string, string> = { discount: "🏷", free: "🎁", bill: "🧾" };
const STATUS_LABEL: Record<string, string> = { on: "Running", later: "Starts later", ended: "Ended", off: "Stopped" };
const STATUS_CLASS: Record<string, string> = { on: "ok", later: "warn", ended: "", off: "bad" };
const FILTERS = [
	{ id: "now", label: "Running and coming" },
	{ id: "all", label: "All" },
];

const data = ref<{ rows: Row[]; branches: string[]; items: Row[]; groups: string[]; can_edit: boolean; all_branches?: boolean }>({
	rows: [],
	branches: [],
	items: [],
	groups: [],
	can_edit: false,
});
const filter = ref("now");
const branchFilter = ref("");
const form = ref<Row | null>(null);
const busy = ref(false);
const error = ref("");
const okMsg = ref("");

const shown = computed(() =>
	data.value.rows.filter(
		(o) => (filter.value === "all" || o.status === "on" || o.status === "later") && (!branchFilter.value || !o.branch || o.branch === branchFilter.value),
	),
);
const itemName = (code: string) => data.value.items.find((i) => i.item === code)?.item_name || code;

function summary(o: Row): string {
	const target = o.on === "group" ? `${__("group")} ${o.group || "…"}` : itemName(o.item) || "…";
	if (o.kind === "bill") {
		return o.min_amt ? __("{0}% off the bill when it reaches {1}", [o.value || 0, o.min_amt]) : __("{0}% off every bill", [o.value || 0]);
	}
	if (o.kind === "free") {
		return __("Buy {0} {1} → get {2} {3} free", [o.min_qty || 1, target, o.free_qty || 1, itemName(o.free_item) || "…"]);
	}
	const from = o.min_qty > 1 ? " " + __("(from {0})", [o.min_qty]) : "";
	if (o.discount_type === "price") return __("{0} at {1}", [target, o.value || 0]) + from;
	if (o.discount_type === "amount") return __("{0} off {1}", [o.value || 0, target]) + from;
	return __("{0}% off {1}", [o.value || 0, target]) + from;
}

function newOffer() {
	form.value = {
		old_name: "",
		name: "",
		kind: "discount",
		on: "item",
		item: data.value.items[0]?.item || "",
		group: data.value.groups[0] || "",
		discount_type: "percent",
		value: 10,
		min_qty: 0,
		min_amt: 0,
		free_item: data.value.items[0]?.item || "",
		free_qty: 1,
		branch: branchFilter.value || (data.value.all_branches === false ? data.value.branches[0] : ""),
		from_date: new Date().toISOString().slice(0, 10),
		to_date: "",
		auto: 1,
		active: 1,
	};
}
function editOffer(o: Row) {
	form.value = { ...o, old_name: o.name };
}

async function run(fn: () => Promise<void>, msg: string) {
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		await fn();
		okMsg.value = `✓ ${__(msg)}`;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}
async function load() {
	try {
		data.value = (await call<typeof data.value>("xpos.api.offers_simple.get_offers")) || data.value;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}
async function save() {
	await run(async () => {
		await call("xpos.api.offers_simple.save_offer", { data: JSON.stringify(form.value) });
		form.value = null;
		await load();
	}, "Saved");
}
async function toggle(o: Row) {
	await run(async () => {
		await call("xpos.api.offers_simple.set_offer_active", { name: o.name, active: o.active ? 0 : 1 });
		await load();
	}, o.active ? "Stopped" : "Started");
}
async function remove(o: Row) {
	if (!confirm(__("Delete the offer {0}?", [o.name]))) return;
	await run(async () => {
		const r = await call<Row>("xpos.api.offers_simple.delete_offer", { name: o.name });
		if (r?.stopped) okMsg.value = __("It was used in invoices, so it was stopped instead.");
		await load();
	}, "Deleted");
}

onMounted(load);
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 10px; background: hsl(var(--background)); padding: 7px 10px; font-size: 14px; color: hsl(var(--foreground)); }
.col { display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: hsl(var(--muted-foreground)); }
.row { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 14px; }
.btn-primary { border-radius: 12px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 9px 18px; font-weight: 700; font-size: 15px; }
.btn-primary:disabled { opacity: 0.45; }
.btn-ghost { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; font-size: 13px; background: hsl(var(--card)); }
.card { border: 1px solid hsl(var(--border)); border-radius: 14px; background: hsl(var(--card)); padding: 12px 14px; }
.chip { border-radius: 999px; padding: 1px 8px; font-size: 12px; white-space: nowrap; background: hsl(var(--muted)); }
.chip.bad { background: rgb(254 226 226); color: rgb(153 27 27); }
.chip.ok { background: rgb(220 252 231); color: rgb(22 101 52); }
.chip.warn { background: rgb(254 243 199); color: rgb(146 64 14); }
</style>
