<template>
	<div class="h-dvh overflow-y-auto overscroll-contain bg-background p-3 pb-24 text-foreground sm:p-5" dir="rtl">
		<div class="mx-auto max-w-6xl space-y-4">
			<div class="flex items-center gap-2">
				<h1 class="flex-1 text-xl font-extrabold">📊 {{ __("Dashboard") }}</h1>
				<span class="text-xs text-muted-foreground">{{ data.date }}</span>
				<button class="btn-ghost" :disabled="busy" @click="load">↻ {{ __("Refresh") }}</button>
			</div>
			<p v-if="error" class="rounded-lg bg-red-50 p-2 text-sm text-red-700">{{ error }}</p>

			<!-- Branch cards: pick one and everything below follows -->
			<div class="grid gap-2" style="grid-template-columns: repeat(auto-fill, minmax(170px, 1fr))" data-testid="branch-cards">
				<button
					v-if="data.branches.length > 1"
					class="card text-start"
					:class="!picked ? 'ring-2 ring-primary' : ''"
					@click="picked = ''"
				>
					<div class="text-sm font-bold">🏢 {{ __("All branches") }}</div>
					<div class="mt-1 text-lg font-extrabold">{{ money(total.sales) }}</div>
					<div class="text-xs text-muted-foreground">{{ total.orders }} {{ __("orders") }}</div>
				</button>
				<button
					v-for="(b, i) in data.branches"
					:key="b.branch"
					class="card text-start"
					:class="picked === b.branch || data.branches.length === 1 ? 'ring-2 ring-primary' : ''"
					@click="picked = b.branch"
				>
					<div class="flex items-center gap-1.5 text-sm font-bold">
						<span class="inline-block h-2.5 w-2.5 rounded-full" :style="{ background: color(i) }" />🏪 {{ b.branch }}
					</div>
					<div class="mt-1 text-lg font-extrabold">{{ money(b.sales) }}</div>
					<div class="text-xs text-muted-foreground">
						{{ b.orders }} {{ __("orders") }} · <span :class="trend(b.sales, b.compare.last_week).cls">{{ trend(b.sales, b.compare.last_week).text }}</span>
					</div>
				</button>
			</div>

			<!-- Today -->
			<section class="space-y-2">
				<h2 class="font-bold">{{ __("Today") }} — {{ picked || __("All branches") }}</h2>
				<div class="grid gap-2" style="grid-template-columns: repeat(auto-fill, minmax(200px, 1fr))">
					<div class="card">
						<div class="text-xs text-muted-foreground">{{ __("Sales today") }}</div>
						<div class="text-2xl font-extrabold text-green-600">{{ money(view.sales) }}</div>
						<div class="mt-1 space-y-0.5 text-xs">
							<div v-for="c in comparisons" :key="c.key" class="flex justify-between gap-2">
								<span class="text-muted-foreground">{{ c.label }}: {{ money(c.value) }}</span>
								<span :class="trend(view.sales, c.value).cls">{{ trend(view.sales, c.value).text }}</span>
							</div>
						</div>
					</div>
					<div class="card">
						<div class="text-xs text-muted-foreground">{{ __("Orders today") }}</div>
						<div class="text-2xl font-extrabold text-blue-600">{{ view.orders }}</div>
						<div class="mt-1 text-xs text-muted-foreground">{{ __("Average order") }}: {{ money(view.orders ? view.sales / view.orders : 0) }}</div>
					</div>
					<div v-if="!hideProfit" class="card">
						<div class="text-xs text-muted-foreground">{{ __("Rough profit today") }}</div>
						<div class="text-2xl font-extrabold" :class="(view.profit ?? 0) < 0 ? 'text-red-600' : 'text-emerald-700'">{{ money(view.profit ?? 0) }}</div>
						<div class="mt-1 text-xs text-muted-foreground">{{ __("Sales minus the cost of the materials in the recipes") }}</div>
					</div>
				</div>
			</section>

			<!-- Right now -->
			<section class="space-y-2">
				<h2 class="font-bold">{{ __("Right now") }}</h2>
				<div class="grid gap-2" style="grid-template-columns: repeat(auto-fill, minmax(150px, 1fr))">
					<div class="card"><div class="text-xs text-muted-foreground">🕒 {{ __("Open shifts") }}</div><div class="text-xl font-extrabold">{{ view.now.open_shifts }}</div></div>
					<div class="card">
						<div class="text-xs text-muted-foreground">🛵 {{ __("Out with drivers") }}</div>
						<div class="text-xl font-extrabold">{{ view.now.out_orders }}</div>
						<div class="text-xs text-muted-foreground">{{ money(view.now.out_total) }}</div>
					</div>
					<div class="card">
						<div class="text-xs text-muted-foreground">🍳 {{ __("In the kitchen") }}</div>
						<div class="text-xl font-extrabold text-orange-600">{{ view.now.kitchen }}</div>
						<button v-if="view.now.kitchen_old" type="button" class="mt-1 text-xs text-muted-foreground underline" :disabled="closing" @click="closeOld">
							{{ __("{0} old tickets left open: close them", [view.now.kitchen_old]) }}
						</button>
					</div>
					<div class="card"><div class="text-xs text-muted-foreground">👥 {{ __("Staff in now") }}</div><div class="text-xl font-extrabold">{{ view.now.staff_in }}</div></div>
					<div class="card"><div class="text-xs text-muted-foreground">⏰ {{ __("Late today") }}</div><div class="text-xl font-extrabold" :class="view.now.staff_late ? 'text-red-600' : ''">{{ view.now.staff_late }}</div></div>
					<div class="card"><div class="text-xs text-muted-foreground">📦 {{ __("Running low") }}</div><div class="text-xl font-extrabold" :class="view.now.low_stock.length ? 'text-red-600' : ''">{{ view.now.low_stock.length }}</div></div>
				</div>
				<div v-if="view.now.low_stock.length" class="card space-y-1 text-sm">
					<b>📦 {{ __("Materials at or under their minimum") }}</b>
					<div v-for="s in view.now.low_stock" :key="s.item + s.warehouse" class="flex justify-between gap-2">
						<span>{{ s.item_name }} <span class="text-xs text-muted-foreground">({{ s.warehouse }})</span></span>
						<span class="font-semibold text-red-600">{{ s.qty }} / {{ s.min }}</span>
					</div>
				</div>
			</section>

			<!-- Charts -->
			<section class="grid gap-3 lg:grid-cols-2">
				<div class="card">
					<b class="text-sm">{{ __("Sales, last 7 days") }}</b>
					<svg :viewBox="`0 0 ${W} ${H}`" class="mt-2 w-full" role="img">
						<line v-for="g in 4" :key="g" :x1="P" :x2="W - 8" :y1="yOf(g * daysMax / 4, daysMax)" :y2="yOf(g * daysMax / 4, daysMax)" stroke="currentColor" stroke-opacity=".08" />
						<text v-for="g in 4" :key="'t' + g" :x="P - 4" :y="yOf(g * daysMax / 4, daysMax) + 4" font-size="10" text-anchor="end" fill="currentColor" fill-opacity=".5">{{ short(g * daysMax / 4) }}</text>
						<g v-for="(b, i) in shownBranches" :key="b.branch">
							<polyline :points="b.days.map((v, j) => `${xOf(j, 7)},${yOf(v, daysMax)}`).join(' ')" fill="none" :stroke="color(indexOf(b))" stroke-width="2.5" stroke-linejoin="round" />
							<circle v-for="(v, j) in b.days" :key="j" :cx="xOf(j, 7)" :cy="yOf(v, daysMax)" r="3" :fill="color(indexOf(b))"><title>{{ b.branch }} · {{ data.days[j] }}: {{ money(v) }}</title></circle>
						</g>
						<text v-for="(d, j) in data.days" :key="d" :x="xOf(j, 7)" :y="H - 4" font-size="10" text-anchor="middle" fill="currentColor" fill-opacity=".6">{{ d.slice(5) }}</text>
					</svg>
					<div class="mt-1 flex flex-wrap gap-3 text-xs">
						<span v-for="b in shownBranches" :key="b.branch" class="flex items-center gap-1"><span class="inline-block h-2 w-2 rounded-full" :style="{ background: color(indexOf(b)) }" />{{ b.branch }}</span>
					</div>
				</div>
				<div class="card">
					<b class="text-sm">{{ __("Sales today by hour") }}</b>
					<svg :viewBox="`0 0 ${W} ${H}`" class="mt-2 w-full" role="img">
						<line v-for="g in 4" :key="g" :x1="P" :x2="W - 8" :y1="yOf(g * hoursMax / 4, hoursMax)" :y2="yOf(g * hoursMax / 4, hoursMax)" stroke="currentColor" stroke-opacity=".08" />
						<text v-for="g in 4" :key="'t' + g" :x="P - 4" :y="yOf(g * hoursMax / 4, hoursMax) + 4" font-size="10" text-anchor="end" fill="currentColor" fill-opacity=".5">{{ short(g * hoursMax / 4) }}</text>
						<rect
							v-for="(v, h) in view.hours"
							:key="h"
							:x="xOf(h, 24) - barW / 2"
							:y="yOf(v, hoursMax)"
							:width="barW"
							:height="Math.max(0, H - 18 - yOf(v, hoursMax))"
							rx="2"
							:fill="picked ? color(indexOf(shownBranches[0])) : '#3b82f6'"
						><title>{{ h }}:00 — {{ money(v) }}</title></rect>
						<text v-for="h in [0, 6, 12, 18, 23]" :key="'h' + h" :x="xOf(h, 24)" :y="H - 4" font-size="10" text-anchor="middle" fill="currentColor" fill-opacity=".6">{{ h }}</text>
					</svg>
				</div>
			</section>
		</div>
	</div>
</template>

<script setup lang="ts">
// Restaurant dashboard, branch by branch (owner and managers; a branch manager sees theirs only).
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";
import { symbolFor } from "@/composables/useCurrency";

interface Now {
	open_shifts: number;
	out_orders: number;
	out_total: number;
	kitchen: number;
	kitchen_old?: number;
	staff_in: number;
	staff_late: number;
	low_stock: { item: string; item_name: string; qty: number; min: number; warehouse: string }[];
}
interface Branch {
	branch: string;
	sales: number;
	orders: number;
	avg_order: number;
	profit: number | null;
	compare: { yesterday: number; last_week: number; avg4: number };
	now: Now;
	days: number[];
	hours: number[];
}
interface Dash {
	date: string;
	days: string[];
	currency: string;
	branches: Branch[];
}

const data = ref<Dash>({ date: "", days: [], currency: "", branches: [] });
const picked = ref("");
const busy = ref(false);
const error = ref("");
let timer: ReturnType<typeof setInterval> | undefined;

const COLORS = ["#2563eb", "#16a34a", "#ea580c", "#9333ea", "#dc2626", "#0891b2", "#ca8a04", "#db2777"];
const color = (i: number) => COLORS[i % COLORS.length];
const indexOf = (b?: Branch) => (b ? data.value.branches.findIndex((x) => x.branch === b.branch) : 0);
const money = (v: number) =>
	`${Math.round(Number(v || 0)).toLocaleString("en-US")} ${symbolFor(data.value.currency) || data.value.currency}`;
const short = (v: number) => (v >= 1000 ? `${Math.round(v / 100) / 10}k` : String(Math.round(v)));

// A job without "costs and profit" gets no profit from the server.
const hideProfit = computed(() => (data.value.branches || []).some((b: Branch) => b.profit === null));

function sum(list: Branch[]): Branch {
	const z = (k: (b: Branch) => number) => list.reduce((a, b) => a + k(b), 0);
	return {
		branch: "",
		sales: z((b) => b.sales),
		orders: z((b) => b.orders),
		avg_order: 0,
		profit: z((b) => b.profit || 0),
		compare: {
			yesterday: z((b) => b.compare.yesterday),
			last_week: z((b) => b.compare.last_week),
			avg4: z((b) => b.compare.avg4),
		},
		now: {
			open_shifts: z((b) => b.now.open_shifts),
			out_orders: z((b) => b.now.out_orders),
			out_total: z((b) => b.now.out_total),
			kitchen: z((b) => b.now.kitchen),
			kitchen_old: z((b) => b.now.kitchen_old || 0),
			staff_in: z((b) => b.now.staff_in),
			staff_late: z((b) => b.now.staff_late),
			low_stock: list.flatMap((b) => b.now.low_stock),
		},
		days: Array.from({ length: 7 }, (_, j) => z((b) => b.days[j] || 0)),
		hours: Array.from({ length: 24 }, (_, h) => z((b) => b.hours[h] || 0)),
	};
}

const total = computed(() => sum(data.value.branches));
const shownBranches = computed(() =>
	picked.value ? data.value.branches.filter((b) => b.branch === picked.value) : data.value.branches,
);
const view = computed(() => (picked.value ? sum(shownBranches.value) : total.value));
const comparisons = computed(() => [
	{ key: "lw", label: __("Same day last week"), value: view.value.compare.last_week },
	{ key: "y", label: __("Yesterday"), value: view.value.compare.yesterday },
	{ key: "a4", label: __("Average of the last 4 weeks"), value: view.value.compare.avg4 },
]);

function trend(now: number, before: number) {
	if (!before) return { text: now ? "—" : "", cls: "text-muted-foreground" };
	const pct = Math.round(((now - before) / before) * 100);
	return { text: `${pct > 0 ? "▲" : pct < 0 ? "▼" : ""}${Math.abs(pct)}%`, cls: pct >= 0 ? "text-green-600" : "text-red-600" };
}

// Simple SVG charts (no chart library in the app).
const W = 520;
const H = 190;
const P = 36;
const barW = 14;
/** A round top for the chart, so its 4 lines read 25 / 50 / 75 / 100 (never 1, 1, 1). */
function niceTop(v: number): number {
	const top = Math.max(4, v * 1.05);
	const step = top / 4;
	const mag = 10 ** Math.floor(Math.log10(step));
	const nice = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((n) => n >= step) || 10 * mag;
	return nice * 4;
}
const daysMax = computed(() => niceTop(Math.max(0, ...shownBranches.value.flatMap((b) => b.days))));
const hoursMax = computed(() => niceTop(Math.max(0, ...view.value.hours)));
const xOf = (i: number, n: number) => P + 8 + (i * (W - P - 24)) / Math.max(1, n - 1);
const yOf = (v: number, max: number) => 8 + (1 - v / max) * (H - 30);

const closing = ref(false);
/** Tickets left open for hours (never served on the screen): marked served. */
async function closeOld() {
	if (!confirm(__("Close the kitchen tickets left open for more than 12 hours? The orders and invoices don't change."))) return;
	closing.value = true;
	try {
		await call("xpos.api.dashboard.close_old_tickets");
		await load();
	} finally {
		closing.value = false;
	}
}

async function load() {
	busy.value = true;
	error.value = "";
	try {
		data.value = (await call<Dash>("xpos.api.dashboard.get_dashboard")) || data.value;
		if (picked.value && !data.value.branches.some((b) => b.branch === picked.value)) picked.value = "";
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

onMounted(() => {
	void load();
	timer = setInterval(() => void load(), 120_000);
});
onBeforeUnmount(() => {
	if (timer) clearInterval(timer);
});
</script>

<style scoped>
</style>
