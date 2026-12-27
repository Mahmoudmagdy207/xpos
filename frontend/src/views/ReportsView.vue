<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">📈 {{ __("Sales & profit") }}</div>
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

			<div class="mx-auto mb-3 flex max-w-6xl flex-wrap items-center gap-2">
				<select v-if="!['pl', 'trend'].includes(tab) && branches.length > 1" v-model="branch" class="field w-auto" @change="load">
					<option value="">🏢 {{ __("All branches") }}</option>
					<option v-for="b in branches" :key="b" :value="b">🏪 {{ b }}</option>
				</select>
				<div class="flex gap-1">
					<button v-for="p in PERIODS" :key="p.id" class="btn-ghost !py-1 text-xs" :class="period === p.id ? 'ring-1 ring-primary text-primary' : ''" @click="setPeriod(p.id)">
						{{ __(p.label) }}
					</button>
				</div>
				<label class="text-sm">{{ __("From") }} <input v-model="fromDate" type="date" class="field w-40" @change="period = ''; load()" /></label>
				<label class="text-sm">{{ __("To") }} <input v-model="toDate" type="date" class="field w-40" @change="period = ''; load()" /></label>
				<input v-if="tab === 'invoices'" v-model.trim="search" class="field w-48" :placeholder="__('Receipt no. or customer')" @keyup.enter="load" />
			</div>

			<!-- Invoices -->
			<section v-if="tab === 'invoices'" class="mx-auto max-w-6xl space-y-2">
				<div class="flex gap-4 text-sm">
					<span>{{ __("Invoices") }}: <b>{{ inv.count }}</b></span>
					<span>{{ __("Total") }}: <b>{{ money(inv.total) }}</b></span>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Receipt") }}</th><th>{{ __("Time") }}</th><th>{{ __("Customer") }}</th><th>{{ __("Type") }}</th><th>{{ __("Paid by") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Total") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in inv.rows" :key="r.name" class="cursor-pointer hover:bg-muted" @click="openInvoice(r.name)">
							<td dir="ltr" class="text-xs font-semibold">{{ r.receipt || r.name }}</td>
							<td dir="ltr" class="text-xs">{{ r.time }}</td>
							<td>{{ r.customer }}</td>
							<td class="text-xs">{{ r.type ? __(r.type) : "" }}</td>
							<td class="text-xs">{{ r.paid_by }}</td>
							<td class="text-xs">{{ r.branch }}</td>
							<td class="font-bold" :class="r.is_return ? 'text-red-600' : ''">{{ money(r.total) }}</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!inv.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Items: sales and profit -->
			<section v-if="tab === 'items'" class="mx-auto max-w-6xl space-y-2">
				<div class="grid gap-2 sm:grid-cols-3">
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Sales") }}</div><div class="text-xl font-extrabold">{{ money(items.total) }}</div></div>
					<div v-if="!items.hide_costs" class="card"><div class="text-xs text-muted-foreground">{{ __("Cost of materials") }}</div><div class="text-xl font-extrabold">{{ money(items.cost) }}</div></div>
					<div v-if="!items.hide_costs" class="card"><div class="text-xs text-muted-foreground">{{ __("Profit") }}</div><div class="text-xl font-extrabold text-green-700">{{ money(items.profit) }}</div></div>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Item") }}</th><th>{{ __("Category") }}</th><th>{{ __("Sold") }}</th><th>{{ __("Sales") }}</th><template v-if="!items.hide_costs"><th>{{ __("Cost") }}</th><th>{{ __("Profit") }}</th><th>%</th></template></tr></thead>
					<tbody>
						<tr v-for="r in items.rows" :key="r.item">
							<td><b>{{ r.item_name }}</b></td>
							<td class="text-xs text-muted-foreground">{{ r.group }}</td>
							<td>{{ r.qty }}</td>
							<td>{{ money(r.amount) }}</td>
							<template v-if="!items.hide_costs">
								<td>{{ money(r.cost) }}</td>
								<td class="font-semibold">{{ money(r.profit) }}</td>
								<td><span class="chip" :class="r.margin >= 60 ? 'ok' : r.margin >= 40 ? 'warn' : 'bad'">{{ r.margin }}%</span></td>
							</template>
						</tr>
					</tbody>
				</table>
				<p class="text-xs text-muted-foreground">{{ __("Cost is what the recipe materials taken from the store were worth. An item without a recipe shows no cost.") }}</p>
			</section>

			<!-- Profit and loss -->
			<section v-if="tab === 'pl'" class="mx-auto grid max-w-6xl gap-3" style="grid-template-columns: repeat(auto-fill, minmax(300px, 1fr))">
				<div v-for="b in pl.branches" :key="b.branch" class="card space-y-1 text-sm">
					<b class="text-base">🏪 {{ b.branch }}</b>
					<div class="flex justify-between"><span>{{ __("Sales") }}</span><b>{{ money(b.sales) }}</b></div>
					<div v-if="b.compensation?.count" class="flex justify-between text-xs text-violet-700"><span>🎁 {{ __("Of which customer compensation ({0} orders, already off the sales)", [b.compensation.count]) }}</span><span>{{ money(b.compensation.amount) }}</span></div>
					<div class="flex justify-between text-muted-foreground"><span>− {{ __("Cost of materials") }}</span><span>{{ money(b.cogs) }}</span></div>
					<div class="flex justify-between border-t pt-1"><span>{{ __("Gross profit") }}</span><b>{{ money(b.gross) }}</b></div>
					<div v-for="e in b.expenses" :key="e.name" class="flex justify-between text-muted-foreground"><span>− {{ e.name }}</span><span>{{ money(e.amount) }}</span></div>
					<div class="flex justify-between border-t pt-1 text-base">
						<span>{{ __("Net profit") }}</span><b :class="b.net < 0 ? 'text-red-600' : 'text-green-700'">{{ money(b.net) }}</b>
					</div>
				</div>
			</section>

			<!-- Trend -->
			<section v-if="tab === 'trend'" class="card mx-auto max-w-6xl">
				<svg :viewBox="`0 0 ${W} ${H}`" class="w-full" role="img">
					<line v-for="g in 4" :key="g" :x1="P" :x2="W - 8" :y1="y(g * maxV / 4)" :y2="y(g * maxV / 4)" stroke="currentColor" stroke-opacity=".08" />
					<text v-for="g in 4" :key="'t' + g" :x="P - 4" :y="y(g * maxV / 4) + 4" font-size="10" text-anchor="end" fill="currentColor" fill-opacity=".5">{{ short(g * maxV / 4) }}</text>
					<polyline v-for="(s, i) in trend.series" :key="s.branch" :points="s.values.map((v, j) => `${x(j)},${y(v)}`).join(' ')" fill="none" :stroke="COLORS[i % COLORS.length]" stroke-width="2.5" stroke-linejoin="round" />
					<text v-for="(d, j) in trend.days" v-show="j % labelEvery === 0" :key="d" :x="x(j)" :y="H - 4" font-size="10" text-anchor="middle" fill="currentColor" fill-opacity=".6">{{ d.slice(5) }}</text>
				</svg>
				<div class="mt-2 flex flex-wrap gap-4 text-sm">
					<span v-for="(s, i) in trend.series" :key="s.branch" class="flex items-center gap-1">
						<span class="inline-block h-2.5 w-2.5 rounded-full" :style="{ background: COLORS[i % COLORS.length] }" />{{ s.branch }}:
						<b>{{ money(s.values.reduce((a, v) => a + v, 0)) }}</b>
					</span>
				</div>
			</section>

			<!-- Customer copies and invoices opened by a manager on the cashier -->
			<section v-if="tab === 'copies'" class="mx-auto max-w-6xl space-y-2">
				<table class="tbl">
					<thead><tr><th>{{ __("Time") }}</th><th>{{ __("What") }}</th><th>{{ __("Cashier") }}</th><th>{{ __("Till") }}</th><th>{{ __("Invoice") }}</th><th>{{ __("Opened by (manager)") }}</th><th>{{ __("Details") }}</th></tr></thead>
					<tbody>
						<tr v-for="(r, i) in copies" :key="i">
							<td dir="ltr" class="text-xs">{{ r.at }}</td>
							<td><span class="chip" :class="r.kind !== 'Customer copy' ? 'warn' : ''">{{ __(r.kind) }}</span><span v-if="r.offline" class="ms-1 text-xs text-muted-foreground">📴</span></td>
							<td>{{ r.user_name }}</td>
							<td class="text-xs">{{ r.pos_profile }}</td>
							<td dir="ltr" class="text-xs">{{ r.invoice }}</td>
							<td>{{ r.manager_name }}</td>
							<td class="text-xs">{{ r.details }}</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!copies.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Discounts given on the cashier: who asked, who allowed it, how much, why -->
			<section v-if="tab === 'discounts'" class="mx-auto max-w-6xl space-y-2">
				<p class="text-sm">
					{{ __("Discounts") }}: <b>{{ discounts.length }}</b> · {{ __("Total") }}:
					<b>{{ money(discounts.reduce((a, r) => a + discountValue(r), 0)) }}</b>
				</p>
				<table class="tbl">
					<thead><tr><th>{{ __("Time") }}</th><th>{{ __("Cashier") }}</th><th>{{ __("Approved by") }}</th><th>{{ __("Till") }}</th><th>{{ __("Invoice") }}</th><th>{{ __("Details") }}</th></tr></thead>
					<tbody>
						<tr v-for="(r, i) in discounts" :key="i">
							<td dir="ltr" class="text-xs">{{ r.at }}<span v-if="r.offline" class="ms-1" :title="__('Without internet')">📴</span></td>
							<td>{{ r.user_name }}</td>
							<td>{{ r.manager_name }}<span v-if="r.manager && r.manager === r.user" class="ms-1 text-xs text-muted-foreground">({{ __("himself") }})</span></td>
							<td class="text-xs">{{ r.pos_profile }}</td>
							<td dir="ltr" class="text-xs">{{ r.invoice }}</td>
							<td class="text-xs">{{ r.details }}</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!discounts.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Delivery orders the customer did not take (brought back by the driver) -->
			<section v-if="tab === 'returned'" class="mx-auto max-w-4xl space-y-3">
				<label class="flex items-center gap-2 text-sm">
					<input v-model="returnedPending" type="checkbox" @change="load" /> {{ __("Only those still to decide") }}
				</label>
				<p v-if="!returned.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
				<div v-for="r in returned" :key="r.name" class="card space-y-2">
					<div class="flex flex-wrap items-center gap-2">
						<b>{{ r.customer_name }}</b>
						<span dir="ltr" class="text-xs text-muted-foreground">{{ r.phone }}</span>
						<span class="chip">🛵 {{ r.driver_name || "—" }}</span>
						<span class="chip warn">{{ r.reason }}</span>
						<span class="ms-auto text-xs text-muted-foreground" dir="ltr">{{ r.returned_at }}</span>
					</div>
					<div class="text-xs text-muted-foreground">{{ r.address }} · {{ r.returned_by }} · {{ r.pos_profile }} · <b>{{ r.grand_total }}</b></div>
					<div v-if="r.result" class="text-sm">
						<span class="chip" :class="r.result === 'Wasted' ? 'warn' : ''">{{ r.result === "Wasted" ? __("Wasted") : __("Sold to another customer") }}</span>
						<span v-if="r.waste_entry" class="ms-2 text-xs" dir="ltr">{{ r.waste_entry }}</span>
					</div>
					<template v-else>
						<table class="tbl">
							<thead><tr><th>{{ __("Item") }}</th><th>{{ __("Qty") }}</th><th>{{ __("Waste qty") }}</th></tr></thead>
							<tbody>
								<tr v-for="it in r.items" :key="it.row">
									<td>{{ it.item_name }}</td>
									<td>{{ it.qty }}</td>
									<td><input v-if="it.stock" v-model.number="wasteQty[`${r.name}|${it.row}`]" type="number" min="0" :max="it.qty" step="1" class="field w-24" placeholder="0" /><span v-else class="text-xs text-muted-foreground">—</span></td>
								</tr>
							</tbody>
						</table>
						<div class="flex flex-wrap gap-2">
							<button class="btn-ghost" :disabled="returnedBusy" @click="resolveReturned(r, 'Resold')">✅ {{ __("Sold to another customer") }}</button>
							<button class="btn-ghost text-red-600" :disabled="returnedBusy" @click="resolveReturned(r, 'Wasted')">🗑 {{ __("Write off the chosen quantities as waste") }}</button>
						</div>
						<p class="text-xs text-muted-foreground">{{ __("Only the quantities you write leave the stock (a recipe by its materials); the rest stays in stock.") }}</p>
					</template>
				</div>
			</section>

			<!-- Kitchen times (from the kitchen screen's Start / Ready buttons) -->
			<section v-if="tab === 'kitchen'" class="mx-auto max-w-6xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<label class="text-sm">{{ __("Late after (minutes)") }} <input v-model.number="lateMin" type="number" min="1" class="field w-20" @change="load" /></label>
					<div class="flex gap-1">
						<button v-for="v in KVIEWS" :key="v.id" class="btn-ghost !py-1 text-xs" :class="kview === v.id ? 'ring-1 ring-primary text-primary' : ''" @click="kview = v.id">{{ v.icon }} {{ __(v.label) }}</button>
					</div>
				</div>
				<p class="text-xs text-muted-foreground">{{ __("Times are counted only where the kitchen screen is used: from the order reaching the kitchen until the chef presses Ready.") }}</p>
				<div class="grid grid-cols-2 gap-2 sm:grid-cols-5">
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Orders") }}</div><b class="text-xl">{{ kt.summary.orders || 0 }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Average time") }}</div><b class="text-xl">{{ kt.summary.avg || 0 }} {{ __("min") }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Longest") }}</div><b class="text-xl">{{ kt.summary.max || 0 }} {{ __("min") }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Late") }}</div><b class="text-xl text-red-600">{{ kt.summary.late || 0 }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Not finished") }}</div><b class="text-xl">{{ kt.summary.open || 0 }}</b></div>
				</div>

				<table v-if="kview === 'orders' || kview === 'late'" class="tbl">
					<thead><tr><th>#</th><th>{{ __("Time") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Type") }}</th><th>{{ __("Sections") }}</th><th>{{ __("Waited") }}</th><th>{{ __("Total") }}</th></tr></thead>
					<tbody>
						<tr v-for="o in kview === 'late' ? kt.late : kt.orders" :key="`${o.day}-${o.ticket}-${o.branch}`" :class="o.late ? 'bg-red-50 dark:bg-red-950/30' : ''">
							<td class="font-bold">{{ o.ticket }}</td>
							<td dir="ltr" class="text-xs">{{ o.day.slice(5) }} {{ o.time }}</td>
							<td class="text-xs">{{ o.branch }}</td>
							<td class="text-xs">{{ o.type ? __(o.type) : "" }}{{ o.who ? ` · ${o.who}` : "" }}</td>
							<td class="text-xs"><span v-for="(sec, i) in o.sections" :key="i" class="me-2 inline-block">{{ sec.label }}: <b>{{ sec.minutes ?? "—" }}</b></span></td>
							<td class="text-xs">{{ o.wait != null ? `${o.wait} ${__("min")}` : "—" }}</td>
							<td class="font-bold" :class="o.late ? 'text-red-600' : ''">{{ o.total != null ? `${o.total} ${__("min")}` : __("Not finished") }}</td>
						</tr>
					</tbody>
				</table>

				<template v-if="kview === 'sections'">
					<table class="tbl">
						<thead><tr><th>{{ __("Section") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Average") }}</th><th>{{ __("Longest") }}</th><th>{{ __("Late") }}</th></tr></thead>
						<tbody>
							<tr v-for="r in kt.sections" :key="`${r.label}-${r.branch}`"><td class="font-bold">{{ r.label }}</td><td class="text-xs">{{ r.branch }}</td><td>{{ r.count }}</td><td class="font-bold">{{ r.avg }} {{ __("min") }}</td><td>{{ r.max }} {{ __("min") }}</td><td :class="r.late ? 'text-red-600 font-bold' : ''">{{ r.late }}</td></tr>
						</tbody>
					</table>
					<table class="tbl">
						<thead><tr><th>{{ __("Branch") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Average") }}</th><th>{{ __("Longest") }}</th><th>{{ __("Late") }}</th></tr></thead>
						<tbody>
							<tr v-for="r in kt.branches" :key="r.branch"><td class="font-bold">{{ r.branch }}</td><td>{{ r.count }}</td><td class="font-bold">{{ r.avg }} {{ __("min") }}</td><td>{{ r.max }} {{ __("min") }}</td><td :class="r.late ? 'text-red-600 font-bold' : ''">{{ r.late }}</td></tr>
						</tbody>
					</table>
				</template>

				<table v-if="kview === 'items'" class="tbl">
					<thead><tr><th>{{ __("Item") }}</th><th>{{ __("Qty") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Average") }}</th><th>{{ __("Longest") }}</th><th>{{ __("Late") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in kt.items" :key="r.item"><td class="font-bold" dir="auto">{{ r.item }}</td><td>{{ r.qty }}</td><td>{{ r.count }}</td><td class="font-bold">{{ r.avg }} {{ __("min") }}</td><td>{{ r.max }} {{ __("min") }}</td><td :class="r.late ? 'text-red-600 font-bold' : ''">{{ r.late }}</td></tr>
					</tbody>
				</table>
				<p v-if="!kt.orders.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>
		</main>

		<div v-if="sheet" class="fixed inset-0 z-20 flex items-center justify-center bg-black/40 p-4" @click.self="sheet = null">
			<div class="max-h-[85vh] w-full max-w-md overflow-y-auto rounded-2xl bg-card p-4 text-sm">
				<div class="mb-2 flex items-center gap-2">
					<b dir="ltr">{{ sheet.receipt || sheet.name }}</b><span class="text-xs text-muted-foreground" dir="ltr">{{ sheet.time }}</span>
					<button class="ms-auto" @click="sheet = null">✕</button>
				</div>
				<div class="mb-2">{{ sheet.customer }}</div>
				<div v-for="(l, i) in sheet.lines" :key="i" class="flex justify-between border-b py-1">
					<span>{{ l.qty }} × {{ l.item_name }}</span><span>{{ money(l.amount) }}</span>
				</div>
				<div v-for="t in sheet.taxes" :key="t.name" class="flex justify-between py-1 text-muted-foreground"><span>{{ t.name }}</span><span>{{ money(t.amount) }}</span></div>
				<div v-if="sheet.discount" class="flex justify-between py-1 text-muted-foreground"><span>{{ __("Discount") }}</span><span>−{{ money(sheet.discount) }}</span></div>
				<div class="flex justify-between py-1 text-base font-bold"><span>{{ __("Total") }}</span><span>{{ money(sheet.total) }}</span></div>
				<div v-for="p in sheet.payments" :key="p.mode" class="flex justify-between text-xs text-muted-foreground"><span>{{ p.mode }}</span><span>{{ money(p.amount) }}</span></div>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
// Sales & profit: invoices, items (sales, cost, profit), profit and loss by branch, trend, kitchen tickets.
import { computed, onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";
import { canDo, loadJobAccess } from "@/composables/useJobAccess";

type Row = Record<string, any>;
const TABS = [
	{ id: "invoices", label: "Invoices", icon: "🧾" },
	{ id: "items", label: "Items: sales & profit", icon: "🍔" },
	{ id: "pl", label: "Profit and loss", icon: "📊" },
	{ id: "trend", label: "Sales trend", icon: "📈" },
	{ id: "kitchen", label: "Kitchen times", icon: "⏱" },
	{ id: "copies", label: "Copies and opened invoices", icon: "📄" },
	{ id: "discounts", label: "Discounts", icon: "🏷" },
	{ id: "returned", label: "Returned delivery orders", icon: "↩" },
];
const KVIEWS = [
	{ id: "orders", label: "Each order", icon: "🧾" },
	{ id: "sections", label: "Sections and branches", icon: "🍳" },
	{ id: "items", label: "Items", icon: "🍔" },
	{ id: "late", label: "Late", icon: "🔴" },
];
const PERIODS = [
	{ id: "today", label: "Today" },
	{ id: "yesterday", label: "Yesterday" },
	{ id: "week", label: "7 days" },
	{ id: "month", label: "This month" },
];
const COLORS = ["#2563eb", "#16a34a", "#ea580c", "#9333ea", "#dc2626", "#0891b2"];
// The local day (after midnight "today" is the new day, not yesterday in UTC).
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const params = new URLSearchParams(location.search);
// Tabs a job (made by the owner) doesn't include are hidden; the server checks again.
const TAB_PART: Record<string, string | string[]> = { invoices: "sales_reports", items: "sales_reports", pl: "costs", trend: "sales_reports", kitchen: ["sales_reports", "kitchen_report"], copies: ["sales_reports", "shift_reports"], discounts: ["sales_reports", "shift_reports"], returned: ["sales_reports", "delivery"] };
const shownTabs = computed(() => TABS.filter((t) => canDo(TAB_PART[t.id])));

const tab = ref(TABS.some((t) => t.id === params.get("tab")) ? String(params.get("tab")) : "invoices");
const branches = ref<string[]>([]);
const branch = ref("");
const period = ref("today");
const fromDate = ref(iso(new Date()));
const toDate = ref(iso(new Date()));
const search = ref("");
const inv = ref<{ rows: Row[]; total: number; count: number }>({ rows: [], total: 0, count: 0 });
const items = ref<{ rows: Row[]; total: number; cost: number; profit: number; hide_costs?: number }>({ rows: [], total: 0, cost: 0, profit: 0 });
const pl = ref<{ branches: Row[] }>({ branches: [] });
const trend = ref<{ days: string[]; series: { branch: string; values: number[] }[] }>({ days: [], series: [] });
const kt = ref<Row>({ summary: {}, orders: [], late: [], sections: [], branches: [], items: [] });
const kview = ref("orders");
const copies = ref<Row[]>([]);
const discounts = ref<Row[]>([]);
// The amount is in the details ("…: 25 (10.0%) — …").
const discountValue = (r: Row) => Number(String(r.details || "").match(/:\s*([\d.]+)\s*\(/)?.[1] || 0);
const returned = ref<Row[]>([]);
const returnedPending = ref(true);
const returnedBusy = ref(false);
const wasteQty = ref<Record<string, number>>({});

async function resolveReturned(r: Row, action: "Resold" | "Wasted") {
	const waste = (r.items || [])
		.map((it: Row) => ({ row: it.row, qty: Number(wasteQty.value[`${r.name}|${it.row}`]) || 0 }))
		.filter((w: Row) => w.qty > 0);
	if (action === "Wasted" && !waste.length) {
		error.value = __("Write the waste quantity of at least one item.");
		return;
	}
	returnedBusy.value = true;
	try {
		await call("xpos.api.delivery.resolve_returned", { invoice: r.name, action, waste: JSON.stringify(waste) });
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		returnedBusy.value = false;
	}
}
const lateMin = ref<number | null>(null);
const sheet = ref<Row | null>(null);
const error = ref("");

const money = (v: number) => Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 2 });
const short = (v: number) => (v >= 1000 ? `${Math.round(v / 100) / 10}k` : String(Math.round(v)));

const W = 900;
const H = 240;
const P = 40;
const maxV = computed(() => Math.max(1, ...trend.value.series.flatMap((s) => s.values)) * 1.1);
const x = (j: number) => P + 8 + (j * (W - P - 24)) / Math.max(1, trend.value.days.length - 1);
const y = (v: number) => 8 + (1 - v / maxV.value) * (H - 30);
const labelEvery = computed(() => Math.max(1, Math.ceil(trend.value.days.length / 12)));

function setPeriod(p: string) {
	period.value = p;
	const now = new Date();
	if (p === "today") fromDate.value = toDate.value = iso(now);
	if (p === "yesterday") fromDate.value = toDate.value = iso(new Date(Date.now() - 864e5));
	if (p === "week") {
		fromDate.value = iso(new Date(Date.now() - 6 * 864e5));
		toDate.value = iso(now);
	}
	if (p === "month") {
		fromDate.value = iso(new Date(now.getFullYear(), now.getMonth(), 1, 12));
		toDate.value = iso(now);
	}
	void load();
}
function setTab(t: string) {
	tab.value = t;
	if (t === "trend" && period.value !== "month") setPeriod("month");
	else void load();
}

async function load() {
	error.value = "";
	const args = { branch: branch.value || null, from_date: fromDate.value, to_date: toDate.value };
	try {
		if (tab.value === "invoices") inv.value = (await call<typeof inv.value>("xpos.api.reports_simple.get_invoices", { ...args, search: search.value })) || inv.value;
		if (tab.value === "items") items.value = (await call<typeof items.value>("xpos.api.reports_simple.get_items", args)) || items.value;
		if (tab.value === "pl") pl.value = (await call<typeof pl.value>("xpos.api.reports_simple.get_profit_and_loss", { from_date: fromDate.value, to_date: toDate.value })) || pl.value;
		if (tab.value === "trend") trend.value = (await call<typeof trend.value>("xpos.api.reports_simple.get_trend", { from_date: fromDate.value, to_date: toDate.value })) || trend.value;
		if (tab.value === "copies") copies.value = (await call<Row[]>("xpos.api.cashier_invoices.print_log", args)) || [];
		if (tab.value === "discounts") discounts.value = (await call<Row[]>("xpos.api.cashier_invoices.print_log", { ...args, kind: "Discount" })) || [];
		if (tab.value === "returned")
			returned.value =
				(await call<Row[]>("xpos.api.delivery.get_returned_orders", {
					branch: branch.value || null,
					pending_only: returnedPending.value ? 1 : 0,
					from_date: returnedPending.value ? null : fromDate.value,
					to_date: returnedPending.value ? null : toDate.value,
				})) || [];
		if (tab.value === "kitchen") {
			kt.value = (await call<Row>("xpos.api.reports_simple.get_kitchen_times", { ...args, late_minutes: lateMin.value || null })) || kt.value;
			lateMin.value = kt.value.late_minutes || lateMin.value;
		}
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

async function openInvoice(name: string) {
	try {
		sheet.value = (await call<Row>("xpos.api.reports_simple.get_invoice", { name })) || null;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

onMounted(async () => {
	await loadJobAccess();
	if (!shownTabs.value.some((t) => t.id === tab.value) && shownTabs.value[0]) tab.value = shownTabs.value[0].id;
	try {
		branches.value = ((await call<Row>("xpos.api.reports_simple.get_report_context")) || {}).branches || [];
		if (tab.value === "trend") setPeriod("month");
		else await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
});
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 10px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; color: hsl(var(--foreground)); }
.btn-ghost { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; font-size: 13px; background: hsl(var(--card)); }
.card { border: 1px solid hsl(var(--border)); border-radius: 14px; background: hsl(var(--card)); padding: 10px 14px; }
.chip { border-radius: 999px; padding: 1px 8px; font-size: 12px; white-space: nowrap; background: hsl(var(--muted)); }
.chip.bad { background: rgb(254 226 226); color: rgb(153 27 27); }
.chip.ok { background: rgb(220 252 231); color: rgb(22 101 52); }
.chip.warn { background: rgb(254 243 199); color: rgb(146 64 14); }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; background: hsl(var(--card)); }
.tbl th { text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); padding: 8px; border-bottom: 1px solid hsl(var(--border)); }
.tbl td { padding: 6px 8px; border-bottom: 1px solid hsl(var(--border)); }
</style>
