<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="no-print flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">🧾 {{ __("Shift reports") }}</div>
			<div class="ms-auto flex flex-wrap items-center gap-2 text-sm">
				<select v-if="data.branches.length > 1" v-model="f.branch" class="field w-auto" @change="load">
					<option value="">🏢 {{ __("All branches") }}</option>
					<option v-for="b in data.branches" :key="b" :value="b">🏪 {{ b }}</option>
				</select>
				<select v-model="f.cashier" class="field w-auto" @change="load">
					<option value="">👤 {{ __("All cashiers") }}</option>
					<option v-for="c in data.cashiers" :key="c.user" :value="c.user">{{ c.name }}</option>
				</select>
				<select v-model="f.status" class="field w-auto" @change="load">
					<option value="">{{ __("Open and closed") }}</option>
					<option value="Open">🟢 {{ __("Open now") }}</option>
					<option value="Closed">🔒 {{ __("Closed") }}</option>
				</select>
				<input v-model="f.from_date" type="date" class="field w-36" @change="load" />
				<input v-model="f.to_date" type="date" class="field w-36" @change="load" />
			</div>
		</header>

		<div class="flex min-h-0 flex-1">
			<!-- The shifts -->
			<aside class="no-print w-full max-w-sm flex-none overflow-y-auto border-e border-border p-3 pb-24" :class="shift ? 'hidden md:block' : ''">
				<p v-if="error" class="mb-2 rounded-lg bg-red-50 p-2 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">{{ error }}</p>
				<button
					v-for="s in data.rows"
					:key="s.name"
					class="mb-2 block w-full rounded-2xl border bg-card p-3 text-start"
					:class="shift?.name === s.name ? 'border-primary ring-1 ring-primary' : 'border-border'"
					@click="open(s.name)"
				>
					<div class="flex items-center gap-2">
						<b class="truncate">👤 {{ s.cashier }}</b>
						<span class="chip ms-auto" :class="s.status === 'Open' ? 'ok' : ''">{{ s.status === "Open" ? "🟢 " + __("Open now") : "🔒 " + __("Closed") }}</span>
					</div>
					<div class="text-xs text-muted-foreground">🏪 {{ s.branch }} · {{ s.till }}</div>
					<div class="text-xs text-muted-foreground" dir="ltr">{{ s.opened }}{{ s.closed ? ` → ${s.closed.slice(11)}` : "" }}</div>
					<div class="mt-1 flex items-center gap-3 text-sm">
						<b>{{ money(s.sales) }}</b>
						<span class="text-xs text-muted-foreground">{{ s.orders }} {{ __("orders") }}</span>
						<span v-if="s.difference" class="ms-auto text-xs font-bold" :class="s.difference < 0 ? 'text-red-600' : 'text-green-700'">
							{{ s.difference < 0 ? __("Short") : __("Over") }} {{ money(Math.abs(s.difference)) }}
						</span>
					</div>
				</button>
				<p v-if="!data.rows.length && !loading" class="text-sm text-muted-foreground">{{ __("No shifts in these days.") }}</p>
			</aside>

			<!-- One shift -->
			<main class="min-w-0 flex-1 overflow-y-auto p-4 pb-24" :class="shift ? '' : 'hidden md:block'">
				<p v-if="!shift" class="no-print text-sm text-muted-foreground">{{ __("Choose a shift to see its report.") }}</p>
				<template v-else>
					<div class="no-print mb-3 flex flex-wrap items-center gap-2">
						<button class="btn-ghost md:hidden" @click="shift = null">→ {{ __("Back") }}</button>
						<button class="btn-primary !py-1.5 text-sm" @click="printAs('roll')">🧾 {{ __("Print on the receipt printer") }}</button>
						<button class="btn-ghost" @click="printAs('a4')">🖨 {{ __("Print A4 / PDF") }}</button>
					</div>

					<article class="report mx-auto max-w-3xl space-y-3">
						<section class="card">
							<div class="flex flex-wrap items-center gap-2">
								<h2 class="text-lg font-extrabold">{{ __("Shift report") }}</h2>
								<span class="chip">{{ shift.status === "Open" ? __("Open now") : __("Closed") }}</span>
							</div>
							<table class="kv">
								<tr><td>{{ __("Cashier") }}</td><td><b>{{ shift.cashier }}</b></td></tr>
								<tr><td>{{ __("Branch") }}</td><td>{{ shift.branch }} · {{ shift.till }}</td></tr>
								<tr><td>{{ __("Opened") }}</td><td dir="ltr">{{ shift.opened }}</td></tr>
								<tr v-if="shift.closed"><td>{{ __("Closed") }}</td><td dir="ltr">{{ shift.closed }} · {{ shift.closed_by }}</td></tr>
								<tr><td>{{ __("Shift") }}</td><td dir="ltr">{{ shift.name }}</td></tr>
							</table>
						</section>

						<section class="card">
							<h3>💰 {{ __("Sales") }}</h3>
							<div class="stats">
								<div><span>{{ __("Sales") }}</span><b>{{ money(shift.totals.sales) }}</b></div>
								<div><span>{{ __("Orders") }}</span><b>{{ shift.totals.orders }}</b></div>
								<div><span>{{ __("Average order") }}</span><b>{{ money(shift.totals.average) }}</b></div>
								<div><span>{{ __("Discounts") }}</span><b>{{ money(shift.totals.discounts) }}</b></div>
								<div><span>{{ __("Returns") }} ({{ shift.totals.returns_count }})</span><b>{{ money(shift.totals.returns) }}</b></div>
								<div v-if="shift.totals.free_count"><span>{{ __("Free orders") }} ({{ shift.totals.free_count }})</span><b>{{ money(shift.totals.free) }}</b></div>
								<div><span>{{ __("Net") }}</span><b>{{ money(shift.totals.net) }}</b></div>
							</div>
						</section>

						<section class="card">
							<h3>💳 {{ __("By payment method") }}</h3>
							<table class="tbl">
								<tr v-for="p in shift.payments" :key="p.mode"><td>{{ p.mode }}</td><td class="num">{{ money(p.amount) }}</td></tr>
								<tr v-if="shift.totals.change"><td class="muted">{{ __("Change given back") }}</td><td class="num muted">− {{ money(shift.totals.change) }}</td></tr>
							</table>
							<p v-if="!shift.payments.length" class="muted">{{ __("Nothing yet.") }}</p>
						</section>

						<section v-if="shift.order_types.length" class="card">
							<h3>🛵 {{ __("By order type") }}</h3>
							<table class="tbl">
								<tr v-for="t in shift.order_types" :key="t.type"><td>{{ __(t.type) }}</td><td class="num">{{ t.orders }}</td><td class="num">{{ money(t.amount) }}</td></tr>
							</table>
						</section>

						<section class="card">
							<h3>🔒 {{ __("Closing") }}</h3>
							<table v-if="shift.closing.length" class="tbl">
								<thead><tr><th>{{ __("Method") }}</th><th class="num">{{ __("Opening") }}</th><th class="num">{{ __("Expected") }}</th><th class="num">{{ __("Counted") }}</th><th class="num">{{ __("Difference") }}</th></tr></thead>
								<tr v-for="c in shift.closing" :key="c.mode">
									<td>{{ c.mode }}</td>
									<td class="num">{{ money(c.opening) }}</td>
									<td class="num">{{ money(c.expected) }}</td>
									<td class="num">{{ money(c.counted) }}</td>
									<td class="num" :class="c.difference < 0 ? 'bad' : c.difference > 0 ? 'good' : ''"><b>{{ c.difference > 0 ? "+" : "" }}{{ money(c.difference) }}</b></td>
								</tr>
							</table>
							<p v-else class="muted">{{ __("The shift is still open.") }} <template v-if="shift.opening.some((o: Row) => o.amount)">{{ __("Opened with") }}: <span v-for="o in shift.opening.filter((x: Row) => x.amount)" :key="o.mode">{{ o.mode }} {{ money(o.amount) }} </span></template></p>
						</section>

						<section class="card">
							<h3>🍔 {{ __("Items sold") }} ({{ shift.items.reduce((a: number, i: Row) => a + i.qty, 0) }})</h3>
							<table class="tbl">
								<thead><tr><th>{{ __("Item") }}</th><th class="num">{{ __("Qty") }}</th><th class="num">{{ __("Amount") }}</th></tr></thead>
								<tr v-for="i in shift.items" :key="i.item"><td>{{ i.name }}</td><td class="num">{{ qty(i.qty) }}</td><td class="num">{{ money(i.amount) }}</td></tr>
							</table>
							<p v-if="!shift.items.length" class="muted">{{ __("Nothing yet.") }}</p>
						</section>

						<section v-if="shift.extras.length" class="card">
							<h3>➕ {{ __("Extras") }}</h3>
							<table class="tbl">
								<tr v-for="i in shift.extras" :key="i.item"><td>{{ i.name }}</td><td class="num">{{ qty(i.qty) }}</td><td class="num">{{ money(i.amount) }}</td></tr>
							</table>
						</section>

						<section v-if="shift.returned_items.length" class="card">
							<h3>↩️ {{ __("Returned items") }}</h3>
							<table class="tbl">
								<tr v-for="i in shift.returned_items" :key="i.item"><td>{{ i.name }}</td><td class="num">{{ qty(i.qty) }}</td><td class="num">{{ money(i.amount) }}</td></tr>
							</table>
						</section>

						<section v-if="shift.cash_moves.length" class="card">
							<h3>💸 {{ __("Expenses and deposits from the drawer") }}</h3>
							<table class="tbl">
								<tr v-for="(m, i) in shift.cash_moves" :key="i">
									<td>{{ m.type === "Expense" ? __("Expense") : __("Deposit") }} · {{ m.account }}<span v-if="m.note" class="muted"> · {{ m.note }}</span></td>
									<td class="num muted" dir="ltr">{{ m.time }}</td>
									<td class="num">{{ money(m.amount) }}</td>
								</tr>
							</table>
						</section>

						<section v-if="shift.drivers.length" class="card">
							<h3>🛵 {{ __("Orders out with drivers") }}</h3>
							<table class="tbl">
								<tr v-for="k in shift.driver_types || []" :key="k.type" class="font-semibold">
									<td>{{ k.type === "External" ? __("Outside drivers") : __("Shop drivers") }}</td>
									<td class="num">{{ k.orders }}</td>
									<td class="num">{{ money(k.amount) }}</td>
								</tr>
								<tr v-for="d in shift.drivers" :key="d.driver">
									<td>
										{{ d.name }}
										<span class="muted">({{ d.type === "External" ? __("Outside driver") : __("Shop driver") }})</span>
										<span v-if="d.out" class="muted"> · {{ __("{0} still out", [d.out]) }}</span>
									</td>
									<td class="num">{{ d.orders }}</td>
									<td class="num">{{ money(d.amount) }}</td>
								</tr>
							</table>
						</section>

						<section v-if="(shift.old_refunds || []).length" class="card">
							<h3>↩ {{ __("Money back for orders of earlier shifts") }}</h3>
							<p class="muted text-xs">{{ __("Paid from this shift's drawer; not taken off this shift's sales.") }}</p>
							<table class="tbl">
								<tr v-for="(f, i) in shift.old_refunds" :key="i">
									<td>{{ f.invoice }} <span class="muted">· {{ __("shift") }} {{ f.shift }}{{ f.kind === "Free" ? " · " + __("Free") : "" }}{{ f.mode ? " · " + f.mode : "" }}</span><div v-if="f.reason" class="muted">✎ {{ f.reason }}</div></td>
									<td class="num">{{ money(f.amount) }}</td>
								</tr>
							</table>
						</section>

						<section v-if="(shift.free_orders || []).length" class="card">
							<h3>🎁 {{ __("Free orders") }}</h3>
							<table class="tbl">
								<tr v-for="(f, i) in shift.free_orders" :key="i">
									<td>{{ f.invoice }} <span class="muted">{{ f.mode ? "· " + f.mode : "" }}</span><div v-if="f.reason" class="muted">✎ {{ f.reason }}</div></td>
									<td class="num">{{ money(f.amount) }}</td>
								</tr>
							</table>
						</section>

						<section v-if="(shift.returned_later || []).length" class="card">
							<h3>📌 {{ __("Returned later in another shift") }}</h3>
							<p class="muted text-xs">{{ __("This closing stays as it was; the money came out of the other shift's drawer.") }}</p>
							<table class="tbl">
								<tr v-for="(x, i) in shift.returned_later" :key="i">
									<td>{{ x.invoice }} <span class="muted">· {{ x.kind === "Free" ? __("Free") : __("Return") }} · {{ x.shift || __("Web") }} · <span dir="ltr">{{ x.at }}</span></span></td>
									<td class="num">{{ money(x.amount) }}</td>
								</tr>
							</table>
						</section>

						<section v-if="shift.meals.length" class="card">
							<h3>🍽️ {{ __("Staff meals") }}</h3>
							<table class="tbl">
								<tr v-for="(m, i) in shift.meals" :key="i"><td>{{ m.employee_name }}</td><td>{{ qty(m.qty) }} × {{ m.item_name }}</td><td class="num muted" dir="ltr">{{ m.given_at }}</td></tr>
							</table>
						</section>

						<p class="print-only muted text-center" dir="ltr">{{ printedAt }}</p>
					</article>
				</template>
			</main>
		</div>
	</div>
</template>

<script setup lang="ts">
// Every shift (open or closed): sales, payment methods, closing, items, extras, returns,
// drawer expenses, drivers and staff meals — readable and printable (receipt roll or A4).
import { onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";

type Row = Record<string, any>;
const today = new Date();
// The local day (after midnight "today" is the new day, not yesterday in UTC).
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const weekAgo = new Date(today.getTime() - 6 * 86400000);
const f = ref({ branch: "", cashier: "", status: "", from_date: iso(weekAgo), to_date: iso(today) });
const data = ref<{ rows: Row[]; branches: string[]; cashiers: Row[] }>({ rows: [], branches: [], cashiers: [] });
const shift = ref<Row | null>(null);
const loading = ref(false);
const error = ref("");
const printedAt = ref("");

const money = (v: number) => Number(v || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const qty = (v: number) => Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 3 });

async function load() {
	loading.value = true;
	error.value = "";
	try {
		data.value = (await call<typeof data.value>("xpos.api.shift_reports.get_shifts", { ...f.value })) || data.value;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		loading.value = false;
	}
}
async function open(name: string) {
	error.value = "";
	try {
		shift.value = await call<Row>("xpos.api.shift_reports.get_shift", { name });
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

/** Print the report on a receipt roll (80 mm) or an A4 page (the browser's print / save as PDF). */
function printAs(kind: "roll" | "a4") {
	printedAt.value = new Date().toLocaleString("en-GB");
	const style = document.createElement("style");
	style.id = "xpos-print-size";
	style.textContent =
		kind === "roll"
			? "@page { size: 80mm auto; margin: 3mm; } .report { max-width: 74mm !important; font-size: 11px; } .report .card { border: 0; padding: 4px 0; border-bottom: 1px dashed #000; border-radius: 0; } .report .stats { grid-template-columns: 1fr 1fr; }"
			: "@page { size: A4; margin: 12mm; } .report { max-width: none !important; font-size: 12px; }";
	style.textContent += " html, body, #xpos-app, .h-dvh, .flex-1 { height: auto !important; overflow: visible !important; }";
	document.getElementById("xpos-print-size")?.remove();
	document.head.appendChild(style);
	setTimeout(() => {
		window.print();
		setTimeout(() => style.remove(), 500);
	}, 50);
}

onMounted(load);
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 10px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; color: hsl(var(--foreground)); }
.btn-primary { border-radius: 12px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 9px 18px; font-weight: 700; font-size: 15px; }
.btn-ghost { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; font-size: 13px; background: hsl(var(--card)); }
.card { border: 1px solid hsl(var(--border)); border-radius: 14px; background: hsl(var(--card)); padding: 12px 14px; }
.card h3 { font-weight: 800; margin-bottom: 6px; }
.chip { border-radius: 999px; padding: 1px 8px; font-size: 12px; white-space: nowrap; background: hsl(var(--muted)); }
.chip.ok { background: rgb(220 252 231); color: rgb(22 101 52); }
.stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.stats div { display: flex; flex-direction: column; }
.stats span { font-size: 12px; color: hsl(var(--muted-foreground)); }
.stats b { font-size: 18px; }
.tbl, .kv { width: 100%; border-collapse: collapse; font-size: 14px; }
.tbl th { text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); padding: 4px 6px; border-bottom: 1px solid hsl(var(--border)); }
.tbl td, .kv td { padding: 4px 6px; border-bottom: 1px solid hsl(var(--border)); }
.kv td:first-child { color: hsl(var(--muted-foreground)); width: 35%; }
.num { text-align: end; white-space: nowrap; }
.muted { color: hsl(var(--muted-foreground)); font-size: 12px; }
.bad { color: rgb(185 28 28); }
.good { color: rgb(21 128 61); }
.print-only { display: none; }
@media print {
	.no-print { display: none !important; }
	.print-only { display: block; }
	main { overflow: visible !important; padding: 0 !important; }
	.card { break-inside: avoid; background: #fff; color: #000; }
	.stats b { font-size: 14px; }
	.tbl td, .kv td, .tbl th { border-color: #999; color: #000; }
}
</style>
