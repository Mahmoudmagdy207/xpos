<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">↩ {{ __("Returns and free orders") }}</div>
			<span v-if="fromCopy" class="chip warn">📴 {{ __("No internet: the last copy") }}</span>
			<div class="ms-auto flex flex-wrap items-center gap-2 text-sm">
				<select v-if="data.branches.length > 1" v-model="f.branch" class="field w-auto" @change="load">
					<option value="">🏢 {{ __("All branches") }}</option>
					<option v-for="b in data.branches" :key="b" :value="b">🏪 {{ b }}</option>
				</select>
				<div class="seg">
					<button :class="f.kind === '' ? 'on' : ''" @click="setKind('')">{{ __("All") }}</button>
					<button :class="f.kind === 'Return' ? 'on' : ''" @click="setKind('Return')">↩ {{ __("Returns") }}</button>
					<button :class="f.kind === 'Free' ? 'on' : ''" @click="setKind('Free')">🎁 {{ __("Free") }}</button>
				</div>
				<input v-model="f.from_date" type="date" class="field w-36" @change="load" />
				<input v-model="f.to_date" type="date" class="field w-36" @change="load" />
				<button v-if="data.powers.return || data.powers.free" class="btn-primary !py-1.5 text-sm" @click="pickOpen = true">＋ {{ __("New return / free order") }}</button>
			</div>
		</header>

		<main class="min-h-0 flex-1 overflow-y-auto p-4 pb-24">
			<p v-if="error" class="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">{{ error }}</p>

			<!-- Totals -->
			<div class="mx-auto mb-4 grid max-w-5xl grid-cols-2 gap-3 md:grid-cols-4">
				<div class="stat"><span>↩ {{ __("Returns") }}</span><b>{{ data.summary.returns }}</b><small dir="ltr">{{ money(data.summary.returns_amount) }}</small></div>
				<div class="stat"><span>🎁 {{ __("Free orders") }}</span><b>{{ data.summary.free }}</b><small dir="ltr">{{ money(data.summary.free_amount) }}</small></div>
				<div class="stat"><span>💸 {{ __("Money back in all") }}</span><b dir="ltr">{{ money(data.summary.returns_amount + data.summary.free_amount) }}</b><small>{{ __("{0} orders", [String(data.rows.length)]) }}</small></div>
				<div class="stat"><span>🗑 {{ __("Lines thrown away") }}</span><b>{{ data.summary.waste_lines }}</b><small>{{ __("written off as waste") }}</small></div>
			</div>

			<div class="mx-auto max-w-5xl space-y-2">
				<p v-if="loading" class="py-10 text-center text-sm text-muted-foreground">{{ __("Loading...") }}</p>
				<p v-else-if="!data.rows.length" class="py-16 text-center text-sm text-muted-foreground">{{ __("No returns or free orders in these days.") }}</p>
				<article v-for="r in data.rows" :key="r.name" class="card" :class="r.kind === 'Free' ? 'free' : 'ret'">
					<div class="flex flex-wrap items-center gap-2">
						<span class="chip" :class="r.kind === 'Free' ? 'violet' : 'amber'">{{ r.kind === "Free" ? "🎁 " + __("Free") : "↩ " + __("Return") }}</span>
						<button class="font-bold underline-offset-2 hover:underline" dir="ltr" @click="openOrder(r.invoice)">{{ r.invoice }}</button>
						<span class="text-sm text-muted-foreground">👤 {{ r.customer_name || __("Unknown Customer") }}</span>
						<span class="ms-auto text-lg font-extrabold" dir="ltr">{{ money(r.refund_amount) }}</span>
					</div>
					<div class="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
						<span>🧑‍💼 {{ r.user_name }}<template v-if="r.cashier_name"> · {{ __("on the till of {0}", [r.cashier_name]) }}</template></span>
						<span dir="ltr">🕒 {{ r.at }}</span>
						<span v-if="r.branch">🏪 {{ r.branch }}<template v-if="r.pos_profile"> · {{ r.pos_profile }}</template></span>
						<span>{{ String(r.source || "").includes("safe") ? "🔐" : "💳" }} {{ r.refund_mode || __("No money back") }}</span>
						<span v-if="r.from_drawer" class="chip">💵 {{ __("From the drawer") }}</span>
						<span v-if="r.old_shift" class="chip">⏮ {{ __("Order from an earlier shift") }}</span>
						<span v-if="String(r.source || '').startsWith('web')" class="chip">🌐 {{ __("Web") }}</span>
						<span v-if="r.offline" class="chip">📴 {{ __("Done without internet") }}</span>
					</div>
					<div class="mt-2 flex flex-wrap gap-1">
						<template v-for="(it, i) in r.items" :key="i">
							<span v-if="!(it.parts || []).length" class="line" :class="it.action === 'waste' ? 'waste' : 'back'">
								{{ it.name }} × {{ qty(it.qty) }}
								<small>{{ it.action === "waste" ? "🗑 " + __("Waste") : "📦 " + __("Back to the store") }}</small>
							</span>
							<div v-else class="w-full rounded-lg border border-border p-1.5">
								<b class="text-sm">{{ it.name }} × {{ qty(it.qty) }}</b>
								<div class="mt-1 flex flex-wrap gap-1">
									<span v-for="(pt, j) in it.parts" :key="j" class="line" :class="pt.action === 'waste' ? 'waste' : 'back'">
										{{ pt.name }} <span dir="ltr">× {{ qty(pt.qty) }} {{ pt.uom }}</span>
										<small>{{ pt.action === "waste" ? "🗑" : "📦" }}</small>
									</span>
								</div>
							</div>
						</template>
					</div>
					<p v-if="r.reason" class="mt-2 rounded-lg bg-amber-50 px-2 py-1 text-sm text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">✎ {{ r.reason }}</p>
				</article>
			</div>
		</main>

		<!-- Choose an order -->
		<div v-if="pickOpen" class="fixed inset-0 z-40 flex items-center justify-center bg-black/40 p-3" @click.self="pickOpen = false">
			<div class="flex max-h-[90dvh] w-full max-w-lg flex-col overflow-hidden rounded-2xl bg-card shadow-xl">
				<div class="border-b border-border p-3">
					<b>{{ __("Which order?") }}</b>
					<div class="mt-2 flex gap-2">
						<input v-model.trim="pick.search" class="field flex-1" :placeholder="__('Order number or customer')" @keyup.enter="searchOrders" />
						<input v-model="pick.day" type="date" class="field w-36" @change="searchOrders" />
						<button class="btn-ghost" @click="searchOrders">🔎</button>
					</div>
				</div>
				<div class="min-h-0 flex-1 overflow-y-auto p-2">
					<p v-if="pick.busy" class="py-6 text-center text-sm text-muted-foreground">{{ __("Loading...") }}</p>
					<p v-else-if="!pick.rows.length" class="py-6 text-center text-sm text-muted-foreground">{{ __("No orders found") }}</p>
					<button v-for="o in pick.rows" :key="o.name" class="mb-1 flex w-full items-center gap-2 rounded-xl border border-border p-2 text-start hover:bg-muted" @click="openOrder(o.name)">
						<div class="min-w-0 flex-1">
							<b dir="ltr">{{ o.name }}</b>
							<div class="text-xs text-muted-foreground">{{ o.customer_name }} · <span dir="ltr">{{ o.posting_date }} {{ o.posting_time }}</span> · {{ o.pos_profile }}</div>
						</div>
						<b dir="ltr">{{ money(o.total) }}</b>
					</button>
				</div>
			</div>
		</div>

		<OrderDetailsDialog :open="!!orderName" :invoice="orderName" :modes="data.modes" web @close="orderName = ''" @done="afterDone" />
	</div>
</template>

<script setup lang="ts">
// Every return and free order (who, when, what came back to the store and what was thrown away,
// why, how the money went back), and making one from here with the same powers as the cashier.
import { onMounted, reactive, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";
import { isOnline } from "@/utils";
import OrderDetailsDialog from "@/components/orders/OrderDetailsDialog.vue";

type Row = Record<string, any>;
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const today = new Date();
const f = ref({ branch: "", kind: "", from_date: iso(new Date(today.getTime() - 6 * 86400000)), to_date: iso(today) });
const data = ref<{ rows: Row[]; summary: Row; branches: string[]; powers: Row; modes: string[] }>({
	rows: [],
	summary: { returns: 0, returns_amount: 0, free: 0, free_amount: 0, waste_lines: 0 },
	branches: [],
	powers: {},
	modes: [],
});
const loading = ref(false);
const error = ref("");
const fromCopy = ref(false);
const pickOpen = ref(false);
const pick = reactive({ search: "", day: iso(today), rows: [] as Row[], busy: false });
const orderName = ref("");

function money(v: number): string {
	return (Math.round((Number(v) || 0) * 100) / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function qty(v: number): string {
	const n = Number(v) || 0;
	return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

async function load() {
	loading.value = true;
	error.value = "";
	try {
		data.value = (await call<typeof data.value>("xpos.api.order_returns.list_returns", { ...f.value, branch: f.value.branch || undefined, kind: f.value.kind || undefined })) || data.value;
		fromCopy.value = !isOnline();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		loading.value = false;
	}
}
function setKind(k: string) {
	f.value.kind = k;
	void load();
}

async function searchOrders() {
	pick.busy = true;
	try {
		pick.rows = (await call<Row[]>("xpos.api.order_returns.search_orders", { search: pick.search, day: pick.search ? undefined : pick.day, branch: f.value.branch || undefined })) || [];
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		pick.busy = false;
	}
}
function openOrder(name: string) {
	pickOpen.value = false;
	orderName.value = name;
}
function afterDone() {
	orderName.value = "";
	void load();
}

onMounted(() => {
	void load();
	void searchOrders();
});
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 10px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; color: hsl(var(--foreground)); }
.btn-primary { border-radius: 12px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 9px 18px; font-weight: 700; font-size: 15px; }
.btn-ghost { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; font-size: 13px; background: hsl(var(--card)); }
.card { border: 1px solid hsl(var(--border)); border-radius: 16px; background: hsl(var(--card)); padding: 12px 14px; border-inline-start-width: 4px; }
.card.ret { border-inline-start-color: rgb(217 119 6); }
.card.free { border-inline-start-color: rgb(124 58 237); }
.chip { border-radius: 999px; padding: 1px 8px; font-size: 12px; white-space: nowrap; background: hsl(var(--muted)); }
.chip.amber { background: rgb(254 243 199); color: rgb(146 64 14); font-weight: 700; }
.chip.violet { background: rgb(237 233 254); color: rgb(91 33 182); font-weight: 700; }
.chip.warn { background: rgb(254 243 199); color: rgb(146 64 14); }
.stat { display: flex; flex-direction: column; border: 1px solid hsl(var(--border)); border-radius: 16px; background: hsl(var(--card)); padding: 12px 14px; }
.stat span { font-size: 13px; color: hsl(var(--muted-foreground)); }
.stat b { font-size: 24px; font-weight: 800; }
.stat small { font-size: 12px; color: hsl(var(--muted-foreground)); }
.line { display: inline-flex; align-items: center; gap: 6px; border-radius: 10px; padding: 2px 8px; font-size: 13px; border: 1px solid hsl(var(--border)); }
.line small { font-size: 11px; }
.line.waste { border-color: rgb(252 165 165); background: rgb(254 242 242); color: rgb(153 27 27); }
.line.back { border-color: rgb(134 239 172); background: rgb(240 253 244); color: rgb(22 101 52); }
.seg { display: inline-flex; border: 1px solid hsl(var(--border)); border-radius: 10px; overflow: hidden; }
.seg button { padding: 5px 10px; font-size: 13px; }
.seg button.on { background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); font-weight: 700; }
</style>
