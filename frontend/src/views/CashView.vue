<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">💰 {{ __("Expenses & cash") }}</div>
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

			<!-- Filters shared by the lists -->
			<div v-if="tab !== 'add'" class="mx-auto mb-3 flex max-w-5xl flex-wrap items-center gap-2">
				<select v-if="tab !== 'book' && ctx.branches.length > 1" v-model="branch" class="field w-auto" @change="load">
					<option value="">🏢 {{ __("All branches") }}</option>
					<option v-for="b in ctx.branches" :key="b" :value="b">🏪 {{ b }}</option>
				</select>
				<select v-if="tab === 'book'" v-model="mode" class="field w-auto" @change="load">
					<option v-for="m in ctx.modes" :key="m.mode" :value="m.mode">{{ __(m.mode) }}</option>
				</select>
				<label class="text-sm">{{ __("From") }} <input v-model="fromDate" type="date" class="field w-40" @change="load" /></label>
				<label class="text-sm">{{ __("To") }} <input v-model="toDate" type="date" class="field w-40" @change="load" /></label>
			</div>

			<!-- Record an expense -->
			<section v-if="tab === 'add'" class="mx-auto max-w-xl space-y-3">
				<div v-if="replaces" class="flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2 text-sm text-amber-800 dark:bg-amber-900/20 dark:text-amber-300">
					✏️ {{ __("Correcting the expense {0}: when you save, the old one is cancelled.", [replaces]) }}
					<button type="button" class="btn-ghost ms-auto !py-0.5 text-xs" @click="stopEditing">{{ __("Cancel") }}</button>
				</div>
				<div class="card grid gap-2">
					<label class="col">{{ __("Branch") }}
						<select v-model="exp.branch" class="field">
							<option v-for="b in ctx.branches" :key="b" :value="b">🏪 {{ b }}</option>
						</select>
					</label>
					<label class="col">{{ __("Kind of expense") }}
						<input v-model.trim="exp.kind" list="cash-kinds" class="field" :placeholder="__('Rent, electricity, gas... or write a new one')" />
						<datalist id="cash-kinds"><option v-for="a in ctx.expense_accounts" :key="a.account" :value="a.name" /></datalist>
					</label>
					<label class="col">{{ __("Amount") }}<input v-model.number="exp.amount" type="number" min="0" step="any" class="field" /></label>
					<label class="col">{{ __("Paid from") }}
						<select v-model="exp.mode" class="field">
							<option v-for="m in ctx.modes" :key="m.mode" :value="m.mode">{{ __(m.mode) }}</option>
						</select>
					</label>
					<label class="col">{{ __("Date") }}<input v-model="exp.date" type="date" class="field" /></label>
					<input v-model.trim="exp.note" class="field" :placeholder="__('Note (optional)')" />
					<p class="text-xs text-muted-foreground">{{ __("A drawer expense during a shift is recorded by the cashier from the till; this is for the other expenses.") }}</p>
					<button class="btn-primary" :disabled="busy || !exp.branch || !exp.kind || !(exp.amount > 0)" @click="saveExpense">{{ __("Save the expense") }}</button>
				</div>
			</section>

			<!-- Expenses list -->
			<section v-if="tab === 'expenses'" class="mx-auto max-w-5xl space-y-2">
				<div class="text-sm">{{ __("Total") }}: <b class="text-red-600">{{ money(expenses.reduce((a, r) => a + r.amount, 0)) }}</b></div>
				<table class="tbl">
					<thead><tr><th>{{ __("Date") }}</th><th>{{ __("Kind") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Note") }}</th><th>{{ __("Amount") }}</th><th v-if="powers.expenses"></th></tr></thead>
					<tbody>
						<tr v-for="r in expenses" :key="r.name + r.kind">
							<td dir="ltr" class="text-xs">{{ r.date }}</td>
							<td>{{ r.kind }} <span v-if="r.from_drawer" class="chip">🧾 {{ __("from the drawer") }}</span></td>
							<td class="text-xs">{{ r.branch }}</td>
							<td class="text-xs text-muted-foreground">{{ r.note }} · {{ r.by }}</td>
							<td class="font-bold">{{ money(r.amount) }}</td>
							<td v-if="powers.expenses" class="whitespace-nowrap">
								<button v-if="!r.from_drawer" type="button" class="btn-ghost !px-2 !py-0.5 text-xs" :title="__('Correct')" @click="editExpense(r)">✏️</button>
								<button type="button" class="btn-danger ms-1 !px-2 !py-0.5 text-xs" :title="__('Cancel it')" @click="cancelExpense(r)">✖</button>
							</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!expenses.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Cash book -->
			<section v-if="tab === 'book'" class="mx-auto max-w-5xl space-y-2">
				<!-- Money into a branch's returns safe -->
				<div v-if="canDo('cash_book')" class="card grid gap-2 text-sm">
					<b>🔐 {{ __("Put money in the returns safe") }}</b>
					<div class="flex flex-wrap items-end gap-2">
						<label class="col">{{ __("Branch") }}
							<select v-model="fund.branch" class="field w-auto"><option v-for="b in ctx.branches" :key="b" :value="b">🏪 {{ b }}</option></select>
						</label>
						<label class="col">{{ __("From") }}
							<select v-model="fund.mode" class="field w-auto"><option v-for="m in ctx.modes.filter((x) => !String(x.mode).startsWith('خزنة المرتجعات'))" :key="m.mode" :value="m.mode">{{ __(m.mode) }}</option></select>
						</label>
						<label class="col">{{ __("Amount") }} <input v-model.number="fund.amount" type="number" min="0" class="field w-32" /></label>
						<label class="col">{{ __("Note") }} <input v-model="fund.note" class="field w-48" /></label>
						<button class="btn-primary" :disabled="busy || !fund.amount || !fund.branch || !fund.mode" @click="fundSafe">{{ __("Put in") }}</button>
					</div>
				</div>
				<div class="flex flex-wrap gap-3 text-sm">
					<span>{{ __("Balance at the start") }}: <b>{{ money(book.opening) }}</b></span>
					<span>{{ __("Balance now") }}: <b class="text-lg">{{ money(book.closing) }}</b></span>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Date") }}</th><th>{{ __("Kind") }}</th><th>{{ __("In") }}</th><th>{{ __("Out") }}</th><th>{{ __("Balance") }}</th></tr></thead>
					<tbody>
						<tr v-for="(r, i) in book.rows" :key="i">
							<td dir="ltr" class="text-xs">{{ r.date }}</td>
							<td>{{ __(r.kind) }} <span class="text-xs text-muted-foreground">{{ r.party }}</span></td>
							<td class="text-green-700">{{ r.in ? money(r.in) : "" }}</td>
							<td class="text-red-600">{{ r.out ? money(r.out) : "" }}</td>
							<td class="font-semibold">{{ money(r.balance) }}</td>
						</tr>
					</tbody>
				</table>
			</section>

			<!-- Shift closings with over / short -->
			<section v-if="tab === 'closings'" class="mx-auto max-w-5xl space-y-2">
				<div class="text-sm">
					{{ __("Total over / short") }}:
					<b :class="totalDiff < 0 ? 'text-red-600' : totalDiff > 0 ? 'text-amber-600' : 'text-green-700'">{{ money(totalDiff) }}</b>
				</div>
				<div v-for="c in closings" :key="c.name" class="card space-y-1">
					<div class="flex flex-wrap items-center gap-2 text-sm">
						<b>{{ c.cashier }}</b><span class="text-xs text-muted-foreground" dir="ltr">{{ c.date }}</span>
						<span class="chip">🏪 {{ c.branch || c.till }}</span>
						<span class="ms-auto">{{ __("Sales") }}: <b>{{ money(c.sales) }}</b></span>
						<span class="chip" :class="Math.abs(c.difference) < 0.01 ? 'ok' : c.difference < 0 ? 'bad' : 'warn'">
							{{ Math.abs(c.difference) < 0.01 ? __("Balanced") : (c.difference < 0 ? __("Short") : __("Over")) + " " + money(Math.abs(c.difference)) }}
						</span>
					</div>
					<div class="flex flex-wrap gap-3 text-xs text-muted-foreground">
						<span v-for="l in c.lines" :key="l.mode">{{ l.mode }}: {{ __("expected") }} {{ money(l.expected) }} · {{ __("counted") }} {{ money(l.counted) }}</span>
					</div>
				</div>
				<p v-if="!closings.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Drawer counts -->
			<section v-if="tab === 'counts'" class="mx-auto max-w-5xl">
				<table class="tbl">
					<thead><tr><th>{{ __("Time") }}</th><th>{{ __("Cashier") }}</th><th>{{ __("Counted by") }}</th><th>{{ __("Expected") }}</th><th>{{ __("Counted") }}</th><th>{{ __("Result") }}</th></tr></thead>
					<tbody>
						<tr v-for="d in counts" :key="d.name">
							<td dir="ltr" class="text-xs">{{ d.time }}</td>
							<td>{{ d.cashier }} <span class="text-xs text-muted-foreground">{{ d.till }}</span></td>
							<td class="text-xs">{{ d.counted_by }}</td>
							<td>{{ money(d.expected) }}</td>
							<td>{{ money(d.counted) }}</td>
							<td><span class="chip" :class="d.result === 'Balanced' ? 'ok' : d.result === 'Short' ? 'bad' : 'warn'">{{ __(d.result === "Balanced" ? "Balanced" : d.result) }} {{ d.difference ? money(d.difference) : "" }}</span></td>
						</tr>
					</tbody>
				</table>
				<p v-if="!counts.length" class="mt-2 text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>
		</main>
	</div>
</template>

<script setup lang="ts">
// Expenses & cash: record an expense, expenses list, cash book, shift closings (over/short), drawer counts.
import { computed, onMounted, reactive, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";
import { canDo, loadJobAccess } from "@/composables/useJobAccess";

type Row = Record<string, any>;
const TABS = [
	{ id: "add", label: "Record an expense", icon: "➕" },
	{ id: "expenses", label: "Expenses", icon: "🧾" },
	{ id: "book", label: "Cash book", icon: "📒" },
	{ id: "closings", label: "Shift closings", icon: "🔒" },
	{ id: "counts", label: "Drawer counts", icon: "🧮" },
];
const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const params = new URLSearchParams(location.search);
// Tabs a job (made by the owner) doesn't include are hidden; the server checks again.
const TAB_PART: Record<string, string | string[]> = { add: "expenses", expenses: "expenses", book: "cash_book", closings: "closings", counts: "closings" };
const shownTabs = computed(() => TABS.filter((t) => canDo(TAB_PART[t.id])));

const tab = ref(TABS.some((t) => t.id === params.get("tab")) ? String(params.get("tab")) : "add");
const ctx = ref<{ branches: string[]; modes: Row[]; expense_accounts: Row[] }>({ branches: [], modes: [], expense_accounts: [] });
const branch = ref("");
const mode = ref("");
const fromDate = ref(new Date(Date.now() - 6 * 864e5).toISOString().slice(0, 10));
const toDate = ref(today);
const exp = reactive({ branch: "", kind: "", amount: 0, mode: "", date: today, note: "" });
const expenses = ref<Row[]>([]);
const book = ref<{ opening: number; closing: number; rows: Row[] }>({ opening: 0, closing: 0, rows: [] });
const closings = ref<Row[]>([]);
const counts = ref<Row[]>([]);
const busy = ref(false);
const error = ref("");
const okMsg = ref("");

const money = (v: number) => Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 2 });
const totalDiff = computed(() => closings.value.reduce((a, c) => a + c.difference, 0));

function setTab(t: string) {
	tab.value = t;
	error.value = "";
	okMsg.value = "";
	void load();
}

async function load() {
	error.value = "";
	const range = { from_date: fromDate.value, to_date: toDate.value };
	try {
		if (tab.value === "expenses") expenses.value = (await call<Row[]>("xpos.api.cash_simple.get_expenses", { branch: branch.value || null, ...range })) || [];
		if (tab.value === "book" && mode.value) book.value = (await call<typeof book.value>("xpos.api.cash_simple.get_cash_book", { mode: mode.value, ...range })) || book.value;
		if (tab.value === "closings") closings.value = (await call<Row[]>("xpos.api.cash_simple.get_closings", { branch: branch.value || null, ...range })) || [];
		if (tab.value === "counts") counts.value = (await call<Row[]>("xpos.api.cash_simple.get_drawer_counts", { branch: branch.value || null, ...range })) || [];
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

const fund = reactive({ branch: "", mode: "", amount: 0, note: "" });
async function fundSafe() {
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		const r = await call<{ safe: string; balance: number }>("xpos.api.cash_simple.fund_returns_safe", { ...fund });
		okMsg.value = `✓ ${r.safe}: ${__("balance now {0}", [money(r.balance)])}`;
		fund.amount = 0;
		fund.note = "";
		ctx.value = (await call<typeof ctx.value>("xpos.api.cash_simple.get_cash_context")) || ctx.value;
		mode.value = r.safe;
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

// ---- correcting / cancelling an expense (owner, or a job with the power to cancel)
const powers = ref<Record<string, boolean>>({});
const replaces = ref("");
function stopEditing() {
	replaces.value = "";
	Object.assign(exp, { kind: "", amount: 0, note: "", date: today });
}
async function editExpense(r: Row) {
	error.value = "";
	try {
		const d = await call<Row>("xpos.api.cash_simple.get_expense", { name: r.name });
		if (!d) return;
		Object.assign(exp, { branch: d.branch || exp.branch, kind: d.kind, amount: d.amount, mode: d.mode || exp.mode, date: d.date, note: d.note });
		replaces.value = d.name;
		tab.value = "add";
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}
async function cancelExpense(r: Row) {
	const reason = window.prompt(__("Cancel the expense {0} ({1})? Write why:", [r.kind, money(r.amount)]));
	if (!reason || !reason.trim()) return;
	busy.value = true;
	error.value = "";
	try {
		await call("xpos.api.undo.cancel_expense", { name: r.name, reason });
		okMsg.value = `✓ ${__("Cancelled")}`;
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

async function saveExpense() {
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		const known = ctx.value.expense_accounts.find((a) => a.name === exp.kind);
		const r = await call<Row>("xpos.api.cash_simple.add_expense", {
			branch: exp.branch,
			account: known?.account || exp.kind,
			amount: exp.amount,
			mode: exp.mode,
			date: exp.date,
			note: exp.note,
			replaces: replaces.value || null,
		});
		okMsg.value = r?.pending ? `⏳ ${r.message}` : `✓ ${__("Saved")} (${r.name}) · ${money(exp.amount)}`;
		Object.assign(exp, { kind: "", amount: 0, note: "" });
		if (replaces.value) {
			replaces.value = "";
			tab.value = "expenses";
			await load();
		}
		ctx.value = (await call<typeof ctx.value>("xpos.api.cash_simple.get_cash_context")) || ctx.value;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

onMounted(async () => {
	await loadJobAccess();
	if (!shownTabs.value.some((t) => t.id === tab.value) && shownTabs.value[0]) tab.value = shownTabs.value[0].id;
	try {
		ctx.value = (await call<typeof ctx.value>("xpos.api.cash_simple.get_cash_context")) || ctx.value;
		powers.value = (await call<Record<string, boolean>>("xpos.api.undo.powers").catch(() => ({}))) || {};
		const saved = localStorage.getItem("xpos_admin_branch") || "";
		exp.branch = ctx.value.branches.includes(saved) ? saved : ctx.value.branches[0] || "";
		const cash = ctx.value.modes.find((m) => m.type === "Cash")?.mode || ctx.value.modes[0]?.mode || "";
		exp.mode = cash;
		mode.value = cash;
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
});
</script>

<style scoped>
.col { display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: hsl(var(--muted-foreground)); }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; background: hsl(var(--card)); }
</style>
