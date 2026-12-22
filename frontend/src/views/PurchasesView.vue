<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">🚚 {{ __("Purchases") }}</div>
			<nav class="ms-auto flex flex-wrap gap-1 rounded-xl bg-muted p-1 text-sm">
				<button
					v-for="t in shownTabs"
					:key="t.id"
					class="rounded-lg px-3 py-1.5 font-semibold"
					:class="tab === t.id ? 'bg-card text-primary shadow' : 'text-muted-foreground'"
					@click="setTab(t.id)"
				>
					{{ t.icon }} {{ __(t.label) }}
				</button>
			</nav>
		</header>

		<main class="flex-1 overflow-y-auto p-4 pb-24">
			<p v-if="error" class="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">{{ error }}</p>
			<p v-if="okMsg" class="mb-3 rounded-lg bg-green-50 p-3 text-sm text-green-800 dark:bg-green-950/40 dark:text-green-300">{{ okMsg }}</p>

			<!-- Suppliers and what we owe -->
			<section v-if="tab === 'suppliers'" class="mx-auto max-w-4xl space-y-3">
				<div class="card flex flex-wrap items-center gap-3">
					<div class="text-sm text-muted-foreground">{{ __("We owe the suppliers in total") }}</div>
					<div class="text-2xl font-extrabold text-red-600">{{ money(ctx.total_owed) }}</div>
				</div>
				<div class="flex flex-wrap items-end gap-2">
					<input v-model.trim="search" class="field w-56" :placeholder="__('Search')" />
					<span class="flex-1" />
					<input v-model.trim="newSup.name" class="field w-48" :placeholder="__('New supplier name')" />
					<input v-model.trim="newSup.phone" class="field w-36" dir="ltr" :placeholder="__('Phone')" />
					<button class="btn-ghost" :disabled="busy || !newSup.name" @click="addSupplier">＋ {{ __("Add") }}</button>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Supplier") }}</th><th>{{ __("Phone") }}</th><th>{{ __("We owe") }}</th><th></th></tr></thead>
					<tbody>
						<tr v-for="s in shownSuppliers" :key="s.supplier">
							<td><b>{{ s.name }}</b></td>
							<td dir="ltr" class="text-xs">{{ s.phone }}</td>
							<td class="font-bold" :class="s.owed > 0 ? 'text-red-600' : s.owed < 0 ? 'text-green-700' : 'text-muted-foreground'">{{ money(s.owed) }}</td>
							<td class="whitespace-nowrap text-end">
								<button class="btn-ghost !py-1 text-xs" @click="openStatement(s.supplier)">📄 {{ __("Statement") }}</button>
								<button class="btn-ghost !py-1 text-xs" @click="startPay(s.supplier)">💵 {{ __("Pay") }}</button>
							</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!shownSuppliers.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Supplier invoice -->
			<section v-if="tab === 'invoice'" class="mx-auto max-w-4xl space-y-3">
				<div class="card text-sm text-muted-foreground">{{ __("The supplier's invoice: the goods go straight into the branch store at these prices. Write what you paid now, if anything; the rest is owed to the supplier.") }}</div>
				<div class="grid gap-2 sm:grid-cols-4">
					<label class="col sm:col-span-2">{{ __("Supplier") }}
						<select v-model="inv.supplier" class="field">
							<option value="">—</option>
							<option v-for="s in ctx.suppliers" :key="s.supplier" :value="s.supplier">{{ s.name }}</option>
						</select>
					</label>
					<label class="col">{{ __("Branch") }}
						<select v-model="inv.branch" class="field">
							<option v-for="b in ctx.branches" :key="b.branch" :value="b.branch">🏪 {{ b.branch }}</option>
						</select>
					</label>
					<label class="col">{{ __("Date") }}<input v-model="inv.date" type="date" class="field" /></label>
					<label class="col">{{ __("Supplier's invoice no.") }}<input v-model.trim="inv.bill_no" class="field" /></label>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Material") }}</th><th>{{ __("Quantity") }}</th><th>{{ __("Price per unit") }}</th><th>{{ __("Total") }}</th><th></th></tr></thead>
					<tbody>
						<tr v-for="(r, i) in inv.rows" :key="i">
							<td class="min-w-56">
								<input v-model="r.label" list="pur-materials" class="field w-full" :placeholder="__('Type to search')" @change="pickItem(r)" />
								<span v-if="r.item" class="text-[11px] text-muted-foreground">{{ itemOf(r.item)?.uom }}</span>
							</td>
							<td><input v-model.number="r.qty" type="number" min="0" step="any" class="field w-24" /></td>
							<td><input v-model.number="r.rate" type="number" min="0" step="any" class="field w-28" /></td>
							<td class="font-semibold">{{ money((r.qty || 0) * (r.rate || 0)) }}</td>
							<td><button class="text-red-600" @click="inv.rows.splice(i, 1)">✕</button></td>
						</tr>
					</tbody>
				</table>
				<datalist id="pur-materials"><option v-for="m in ctx.materials" :key="m.item" :value="label(m)" /></datalist>
				<div class="flex flex-wrap items-start gap-2">
					<button class="btn-ghost" @click="inv.rows.push(blankRow())">＋ {{ __("Add a material") }}</button>
					<MaterialQuickAdd @added="onNewMaterial" />
				</div>
				<div class="card grid items-end gap-2 sm:grid-cols-4">
					<div class="text-sm">{{ __("Invoice total") }}<div class="text-xl font-extrabold">{{ money(invTotal) }}</div></div>
					<label class="col">{{ __("Paid now") }}<input v-model.number="inv.paid" type="number" min="0" step="any" class="field" /></label>
					<label class="col">{{ __("Paid by") }}
						<select v-model="inv.mode" class="field">
							<option v-for="m in ctx.modes" :key="m.mode" :value="m.mode">{{ m.mode }}</option>
						</select>
					</label>
					<div class="text-sm">{{ __("Left to owe") }}<div class="text-xl font-extrabold text-red-600">{{ money(Math.max(invTotal - (inv.paid || 0), 0)) }}</div></div>
				</div>
				<input v-model.trim="inv.note" class="field w-full" :placeholder="__('Note (optional)')" />
				<button class="btn-primary" :disabled="busy || !inv.supplier || !inv.branch || !inv.rows.some((r) => r.item && r.qty)" @click="saveInvoice">
					{{ __("Save the invoice") }}
				</button>

				<div v-if="recent.length" class="pt-4">
					<b class="text-sm">{{ __("Latest invoices") }}</b>
					<div class="mt-2 space-y-1">
						<button v-for="d in recent" :key="d.name" class="flex w-full items-center gap-2 rounded-lg border bg-card p-2 text-start text-sm hover:bg-muted" @click="openInvoice(d.name)">
							<b class="flex-1 truncate">{{ d.supplier }}</b>
							<span class="text-xs text-muted-foreground" dir="ltr">{{ d.date }}</span>
							<span v-if="d.bill_no" class="text-xs">#{{ d.bill_no }}</span>
							<span v-if="d.branch" class="text-xs">🏪 {{ d.branch }}</span>
							<b>{{ money(d.total) }}</b>
							<span v-if="d.outstanding > 0" class="chip bad">{{ __("owed") }} {{ money(d.outstanding) }}</span>
							<span v-else class="chip ok">{{ __("paid") }}</span>
						</button>
					</div>
				</div>
			</section>

			<!-- Pay a supplier -->
			<section v-if="tab === 'pay'" class="mx-auto max-w-xl space-y-3">
				<div class="card grid gap-2">
					<label class="col">{{ __("Supplier") }}
						<select v-model="pay.supplier" class="field">
							<option value="">—</option>
							<option v-for="s in ctx.suppliers" :key="s.supplier" :value="s.supplier">{{ s.name }} · {{ __("we owe") }} {{ money(s.owed) }}</option>
						</select>
					</label>
					<label class="col">{{ __("Amount") }}<input v-model.number="pay.amount" type="number" min="0" step="any" class="field" /></label>
					<label class="col">{{ __("Paid by") }}
						<select v-model="pay.mode" class="field">
							<option v-for="m in ctx.modes" :key="m.mode" :value="m.mode">{{ m.mode }}</option>
						</select>
					</label>
					<label class="col">{{ __("Date") }}<input v-model="pay.date" type="date" class="field" /></label>
					<input v-model.trim="pay.note" class="field" :placeholder="__('Note (optional)')" />
					<p class="text-xs text-muted-foreground">{{ __("The payment is set against the supplier's oldest unpaid invoices.") }}</p>
					<button class="btn-primary" :disabled="busy || !pay.supplier || !(pay.amount > 0)" @click="savePay">{{ __("Save the payment") }}</button>
				</div>
			</section>
		</main>

		<!-- Statement / invoice -->
		<div v-if="sheet" class="fixed inset-0 z-20 flex items-center justify-center bg-black/40 p-4" @click.self="sheet = null">
			<div class="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-card p-4">
				<div class="mb-2 flex items-center gap-2">
					<b>{{ sheet.title }}</b>
					<span v-if="sheet.owed !== undefined" class="text-sm">· {{ __("We owe") }} <b class="text-red-600">{{ money(sheet.owed) }}</b></span>
					<button class="ms-auto" @click="sheet = null">✕</button>
				</div>
				<table class="tbl">
					<tbody>
						<tr v-for="(l, i) in sheet.rows" :key="i">
							<td v-for="(c, j) in l" :key="j" :class="j === l.length - 1 ? 'font-semibold' : ''">{{ c }}</td>
						</tr>
					</tbody>
				</table>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
// The simple purchases screen: suppliers and what we owe, a supplier invoice into a branch store, paying.
import { computed, onMounted, reactive, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";
import { canDo, loadJobAccess } from "@/composables/useJobAccess";
import MaterialQuickAdd, { type NewMaterial } from "@/components/MaterialQuickAdd.vue";

type Row = Record<string, any>;
interface Line { label: string; item: string; qty: number | null; rate: number | null }

const TABS = [
	{ id: "suppliers", label: "Suppliers", icon: "👥" },
	{ id: "invoice", label: "Supplier invoice", icon: "🧾" },
	{ id: "pay", label: "Pay a supplier", icon: "💵" },
];
const today = new Date().toISOString().slice(0, 10);
const params = new URLSearchParams(location.search);
// Tabs a job (made by the owner) doesn't include are hidden; the server checks again.
const TAB_PART: Record<string, string | string[]> = { suppliers: ["suppliers", "supplier_statement"], invoice: "purchase_invoices", pay: "supplier_pay" };
const shownTabs = computed(() => TABS.filter((t) => canDo(TAB_PART[t.id])));

const tab = ref(TABS.some((t) => t.id === params.get("tab")) ? String(params.get("tab")) : "suppliers");
const ctx = ref<{ suppliers: Row[]; branches: Row[]; materials: Row[]; modes: Row[]; total_owed: number }>({
	suppliers: [],
	branches: [],
	materials: [],
	modes: [],
	total_owed: 0,
});
const recent = ref<Row[]>([]);
const search = ref("");
const newSup = reactive({ name: "", phone: "" });
const blankRow = (): Line => ({ label: "", item: "", qty: null, rate: null });
const inv = reactive({ supplier: "", branch: "", date: today, bill_no: "", rows: [blankRow(), blankRow(), blankRow()] as Line[], paid: 0, mode: "", note: "" });
const pay = reactive({ supplier: "", amount: 0, mode: "", date: today, note: "" });
const sheet = ref<{ title: string; owed?: number; rows: string[][] } | null>(null);
const busy = ref(false);
const error = ref("");
const okMsg = ref("");

const money = (v: number) => Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 2 });
const label = (m: Row) => `${m.item_name} — ${m.item}`;
function onNewMaterial(m: NewMaterial) {
	ctx.value.materials.push({ ...m });
	let row = inv.rows.find((r) => !r.item);
	if (!row) {
		inv.rows.push(blankRow());
		row = inv.rows[inv.rows.length - 1];
	}
	row.item = m.item;
	row.label = label(m);
}
const itemOf = (code: string) => ctx.value.materials.find((m) => m.item === code);
const invTotal = computed(() => inv.rows.reduce((a, r) => a + (r.qty || 0) * (r.rate || 0), 0));
const shownSuppliers = computed(() => {
	const q = search.value.toLowerCase();
	return ctx.value.suppliers.filter((s) => !q || String(s.name).toLowerCase().includes(q)).sort((a, b) => b.owed - a.owed);
});

function fail(e: unknown) {
	error.value = e instanceof Error ? e.message : String(e);
}
function pickItem(r: Line) {
	const m = ctx.value.materials.find((x) => label(x) === r.label || x.item === r.label || x.item_name === r.label);
	r.item = m?.item || "";
	if (m) {
		r.label = label(m);
		if (!r.rate) r.rate = m.rate || null;
	}
}
function setTab(t: string) {
	tab.value = t;
	error.value = "";
	okMsg.value = "";
	void load();
}
function startPay(supplier: string) {
	pay.supplier = supplier;
	pay.amount = Math.max(ctx.value.suppliers.find((s) => s.supplier === supplier)?.owed || 0, 0);
	setTab("pay");
}

async function load() {
	try {
		ctx.value = (await call<typeof ctx.value>("xpos.api.purchases_simple.get_purchase_context")) || ctx.value;
		if (!inv.branch) inv.branch = localStorage.getItem("xpos_admin_branch") || ctx.value.branches[0]?.branch || "";
		if (!ctx.value.branches.some((b) => b.branch === inv.branch)) inv.branch = ctx.value.branches[0]?.branch || "";
		const cash = ctx.value.modes.find((m) => m.type === "Cash")?.mode || ctx.value.modes[0]?.mode || "";
		inv.mode = inv.mode || cash;
		pay.mode = pay.mode || cash;
		if (tab.value === "invoice") recent.value = (await call<Row[]>("xpos.api.purchases_simple.get_recent_invoices")) || [];
	} catch (e) {
		fail(e);
	}
}

async function run(fn: () => Promise<string>) {
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		okMsg.value = await fn();
		await load();
	} catch (e) {
		fail(e);
	} finally {
		busy.value = false;
	}
}
const addSupplier = () =>
	run(async () => {
		await call("xpos.api.purchases_simple.save_supplier", { name: newSup.name, phone: newSup.phone });
		const n = newSup.name;
		newSup.name = "";
		newSup.phone = "";
		return `✓ ${__("Added")}: ${n}`;
	});
const saveInvoice = () =>
	run(async () => {
		const r = await call<Row>("xpos.api.purchases_simple.save_invoice", {
			supplier: inv.supplier,
			branch: inv.branch,
			rows: JSON.stringify(inv.rows.filter((x) => x.item).map((x) => ({ item: x.item, qty: x.qty || 0, rate: x.rate || 0 }))),
			bill_no: inv.bill_no,
			date: inv.date,
			paid: inv.paid || 0,
			mode: inv.mode,
			note: inv.note,
		});
		Object.assign(inv, { supplier: "", bill_no: "", rows: [blankRow(), blankRow(), blankRow()], paid: 0, note: "" });
		return r?.pending ? `⏳ ${r.message}` : `✓ ${__("Saved")} (${r.name}) · ${money(r.total)}`;
	});
const savePay = () =>
	run(async () => {
		const r = await call<Row>("xpos.api.purchases_simple.pay_supplier", { ...pay });
		Object.assign(pay, { supplier: "", amount: 0, note: "" });
		return `✓ ${__("Saved")} (${r.name})`;
	});

async function openStatement(supplier: string) {
	try {
		const s = await call<Row>("xpos.api.purchases_simple.get_statement", { supplier });
		sheet.value = {
			title: `📄 ${s.name}`,
			owed: s.owed,
			rows: [[__("Date"), __("Kind"), __("Invoice no."), __("Amount"), __("Balance")]].concat(
				s.rows.map((r: Row) => [r.date, __(r.kind), r.bill_no || r.doc, money(r.amount), money(r.balance)]),
			),
		};
	} catch (e) {
		fail(e);
	}
}
async function openInvoice(name: string) {
	try {
		const d = await call<Row>("xpos.api.purchases_simple.get_invoice", { name });
		sheet.value = {
			title: `🧾 ${d.supplier} · ${d.date}${d.bill_no ? " · #" + d.bill_no : ""}`,
			owed: d.outstanding,
			rows: d.lines.map((l: Row) => [l.item_name, `${l.qty} ${l.uom}`, money(l.rate), money(l.amount)]).concat([["", "", __("Total"), money(d.total)]]),
		};
	} catch (e) {
		fail(e);
	}
}

onMounted(async () => {
	await loadJobAccess();
	if (!shownTabs.value.some((t) => t.id === tab.value) && shownTabs.value[0]) tab.value = shownTabs.value[0].id;
	await load();
});
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 10px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; color: hsl(var(--foreground)); }
.col { display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: hsl(var(--muted-foreground)); }
.btn-primary { border-radius: 12px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 9px 18px; font-weight: 700; font-size: 15px; }
.btn-primary:disabled { opacity: 0.45; }
.btn-ghost { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; font-size: 13px; background: hsl(var(--card)); }
.btn-ghost:disabled { opacity: 0.45; }
.card { border: 1px solid hsl(var(--border)); border-radius: 14px; background: hsl(var(--card)); padding: 12px 14px; }
.chip { border-radius: 999px; padding: 1px 8px; font-size: 12px; white-space: nowrap; }
.chip.bad { background: rgb(254 226 226); color: rgb(153 27 27); }
.chip.ok { background: rgb(220 252 231); color: rgb(22 101 52); }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; background: hsl(var(--card)); }
.tbl th { text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); padding: 8px; border-bottom: 1px solid hsl(var(--border)); }
.tbl td { padding: 6px 8px; border-bottom: 1px solid hsl(var(--border)); }
</style>
