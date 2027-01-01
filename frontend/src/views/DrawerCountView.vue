<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground antialiased">
		<header class="flex flex-none items-center gap-2 border-b border-border bg-card px-3 py-2 sm:px-5">
			<!-- In-app navigation: a real link to /xpos/pos opens an empty page on the desktop program. -->
			<router-link
				to="/pos"
				class="flex items-center gap-2 rounded-lg px-2 py-1 text-sm font-medium text-muted-foreground hover:bg-muted no-underline"
			>
				<ArrowLeft class="h-4 w-4 rtl:rotate-180" />
				{{ __("POS") }}
			</router-link>
			<div class="flex items-center gap-2 text-lg font-extrabold tracking-tight">
				<Calculator class="h-6 w-6 text-primary" />
				{{ __("Count the Drawer") }}
			</div>
			<button
				class="ms-auto rounded-lg border border-border bg-background px-2.5 py-1.5 text-sm hover:bg-muted"
				:title="__('Refresh')"
				@click="load"
			>
				<RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
			</button>
		</header>

		<main class="flex-1 overflow-y-auto p-3 sm:p-5">
			<p class="mx-auto mb-4 max-w-3xl text-sm text-muted-foreground">
				{{
					__(
						"Count the cash in the drawer and enter it. The cashier keeps selling; the shift stays open.",
					)
				}}
			</p>

			<!-- Drawer-count code: 6 digits a manager types on any cashier computer (works without internet). -->
			<div class="mx-auto mb-4 max-w-3xl space-y-2 rounded-xl border border-border bg-card p-3 text-sm" data-testid="count-code-card">
				<b>🔢 {{ __("Drawer count code") }}</b>
				<p class="text-xs text-muted-foreground">{{ __("6 digits you type on the cashier to count the drawer, even without internet. Different from your password.") }}</p>
				<div class="flex flex-wrap items-center gap-2">
					<select v-if="codeUsers.length" v-model="codeFor" class="rounded-lg border border-border bg-background px-2 py-1.5">
						<option value="">{{ __("Me") }}</option>
						<option v-for="u in codeUsers" :key="u.user" :value="u.user">{{ u.full_name }}{{ u.has_code ? " ✓" : "" }}</option>
					</select>
					<input v-model="newCode" type="password" inputmode="numeric" maxlength="6" dir="ltr" autocomplete="new-password" class="w-32 rounded-lg border border-border bg-background px-2 py-1.5 tracking-widest" :placeholder="__('6 digits')" />
					<button class="rounded-lg bg-primary px-3 py-1.5 text-primary-foreground disabled:opacity-50" :disabled="!/^\d{6}$/.test(newCode)" @click="saveCode">{{ __("Save") }}</button>
					<span v-if="codeMsg" class="text-xs">{{ codeMsg }}</span>
				</div>
			</div>

			<div v-if="loading && !shifts.length" class="flex justify-center py-16">
				<Loader2 class="h-8 w-8 animate-spin text-primary" />
			</div>
			<div v-else-if="error" class="mx-auto max-w-3xl rounded-lg bg-red-500/10 p-4 text-red-700">
				{{ error }}
			</div>
			<div
				v-else-if="!shifts.length"
				class="mx-auto max-w-3xl rounded-xl border border-dashed border-border p-10 text-center text-muted-foreground"
				data-testid="drawer-no-shifts"
			>
				{{ __("No open shift to count right now.") }}
			</div>

			<div class="mx-auto grid max-w-3xl gap-4">
				<section
					v-for="shift in shifts"
					:key="shift.name"
					class="rounded-xl border border-border bg-card p-4 shadow-sm"
					data-testid="drawer-shift"
				>
					<div class="mb-3 flex flex-wrap items-center gap-2">
						<User class="h-5 w-5 text-muted-foreground" />
						<span class="text-lg font-bold">{{ shift.cashier_name || shift.user }}</span>
						<span v-if="shift.branch" class="rounded bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">🏪 {{ shift.branch }}</span>
						<span class="rounded bg-muted px-2 py-0.5 text-xs">{{ shift.pos_profile }}</span>
						<span class="ms-auto text-xs text-muted-foreground" dir="ltr">
							{{ __("Since") }} {{ formatTime(shift.period_start_date) }}
						</span>
					</div>

					<div class="flex flex-wrap items-end gap-2">
						<label class="flex-1 min-w-40">
							<span class="mb-1 block text-sm font-medium">{{
								__("Cash counted in the drawer")
							}}</span>
							<input
								v-model.number="amounts[shift.name]"
								type="number"
								inputmode="decimal"
								min="0"
								step="0.01"
								class="w-full rounded-lg border border-border bg-background px-3 py-2.5 text-lg font-bold"
								data-testid="drawer-amount"
								@keyup.enter="count(shift)"
							/>
						</label>
						<button
							class="rounded-lg bg-primary px-5 py-3 font-bold text-primary-foreground disabled:opacity-50"
							:disabled="
								busy === shift.name ||
								amounts[shift.name] === undefined ||
								amounts[shift.name] === null
							"
							data-testid="drawer-count"
							@click="count(shift)"
						>
							<Loader2 v-if="busy === shift.name" class="h-4 w-4 animate-spin" />
							<span v-else>{{ __("Check") }}</span>
						</button>
					</div>

					<div
						v-if="results[shift.name]"
						class="mt-3 rounded-xl border p-4 text-center"
						:class="resultClass(results[shift.name].result)"
						data-testid="drawer-result"
						:data-result="results[shift.name].result"
					>
						<p class="text-2xl font-extrabold">{{ resultLabel(results[shift.name].result) }}</p>
						<p
							v-if="results[shift.name].result !== 'Balanced'"
							class="text-3xl font-black"
							dir="ltr"
						>
							{{ money(Math.abs(results[shift.name].difference)) }}
						</p>
						<p class="mt-1 text-sm opacity-80">
							{{ __("Should be") }}: {{ money(results[shift.name].expected_amount) }} ·
							{{ __("Counted") }}: {{ money(results[shift.name].counted_amount) }}
						</p>
					</div>

					<div v-if="shift.counts.length" class="mt-4">
						<p class="mb-1 text-xs font-semibold text-muted-foreground">
							{{ __("Earlier counts") }}
						</p>
						<table class="w-full text-sm">
							<tbody>
								<tr v-for="c in shift.counts" :key="c.name" class="border-t border-border">
									<td class="py-1.5" dir="ltr">{{ formatTime(c.count_time) }}</td>
									<td class="py-1.5">{{ money(c.counted_amount) }}</td>
									<td class="py-1.5 font-bold" :class="diffClass(c.difference)">
										{{ c.difference > 0 ? "+" : "" }}{{ money(c.difference) }}
									</td>
								</tr>
							</tbody>
						</table>
					</div>
				</section>
			</div>
		</main>
	</div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { ArrowLeft, Calculator, Loader2, RefreshCw, User } from "lucide-vue-next";
import { call } from "@/services/api";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import __ from "@/lib/translate";
import { usePosStore } from "@/stores/posStore";
import { useAuthStore } from "@/stores/authStore";

interface CountRow {
	name: string;
	count_time: string;
	counted_amount: number;
	expected_amount: number;
	difference: number;
	result: string;
}
interface ShiftRow {
	name: string;
	user: string;
	cashier_name?: string;
	branch?: string;
	pos_profile: string;
	period_start_date: string;
	counts: CountRow[];
	/** This till's own shift, counted on this computer (no internet). */
	local?: boolean;
}
interface CountResult {
	expected_amount: number;
	counted_amount: number;
	difference: number;
	result: "Balanced" | "Short" | "Over";
}

const shifts = ref<ShiftRow[]>([]);
const currency = ref("EGP");
const symbol = ref("");
const symbolOnRight = ref(0);
const loading = ref(false);
const error = ref("");
const busy = ref("");
const amounts = reactive<Record<string, number | undefined>>({});
const results = reactive<Record<string, CountResult>>({});

const money = (value: number) =>
	formatWithGivenSymbol(currency.value, Number(value || 0), symbol.value, symbolOnRight.value);

function formatTime(value: string) {
	if (!value) return "";
	const d = new Date(value.replace(" ", "T"));
	return Number.isNaN(d.getTime())
		? value
		: d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function resultLabel(result: string) {
	return result === "Balanced" ? __("Drawer is balanced") : result === "Short" ? __("Short") : __("Over");
}
function resultClass(result: string) {
	return result === "Balanced"
		? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
		: result === "Short"
			? "bg-red-500/10 border-red-500/30 text-red-700 dark:text-red-300"
			: "bg-amber-500/10 border-amber-500/30 text-amber-700 dark:text-amber-300";
}
function diffClass(value: number) {
	if (Math.abs(value) < 0.01) return "text-emerald-600";
	return value < 0 ? "text-destructive" : "text-amber-600";
}

async function load() {
	loading.value = true;
	error.value = "";
	try {
		// No internet: not the last list read online (old shifts), this till's own shift.
		if (!navigator.onLine) throw new Error("__offline__");
		const data = (await call("xpos.api.restaurant.get_drawer_count_shifts")) as {
			shifts: ShiftRow[];
			currency?: string;
			symbol?: string;
			symbol_on_right?: number;
		};
		shifts.value = data?.shifts || [];
		if (data?.currency) currency.value = data.currency;
		symbol.value = data?.symbol || "";
		symbolOnRight.value = data?.symbol_on_right || 0;
	} catch (e) {
		const msg = (e as Error)?.message || "";
		const offline = msg === "__offline__" || /network|fetch|ERR_INTERNET/i.test(msg) || !navigator.onLine;
		// No internet on a till: this till's own shift is counted here (as with the manager's code),
		// and the count goes to the server when the internet is back.
		const pos = usePosStore();
		const own = pos.posOpeningShift as { name?: string; period_start_date?: string } | null;
		if (offline && own?.name && (window as unknown as { electronAPI?: unknown }).electronAPI) {
			shifts.value = [
				{
					name: String(own.name),
					user: "",
					cashier_name: useAuthStore().userFullName || "",
					pos_profile: pos.profileName || "",
					period_start_date: String(own.period_start_date || ""),
					counts: [],
					local: true,
				},
			];
			error.value = "";
		} else
			error.value = offline
				? __("Counting the drawer needs the internet. Without it, close the shift from the menu (it is counted and sent when the internet is back).")
				: msg || __("Only a manager can count the drawer.");
	} finally {
		loading.value = false;
	}
}

async function count(shift: ShiftRow) {
	const amount = amounts[shift.name];
	if (amount === undefined || amount === null || busy.value) return;
	busy.value = shift.name;
	if (shift.local) {
		try {
			results[shift.name] = await countHere(shift.name, Number(amount) || 0);
			amounts[shift.name] = undefined;
		} catch (e) {
			error.value = (e as Error)?.message || String(e);
		} finally {
			busy.value = "";
		}
		return;
	}
	try {
		const res = (await call("xpos.api.restaurant.count_drawer", {
			opening_shift: shift.name,
			counted_amount: amount,
		})) as CountResult;
		results[shift.name] = res;
		amounts[shift.name] = undefined;
		void printCountReport(shift.name, res as CountResult & { mode_of_payment?: string });
		await load();
	} catch (e) {
		const msg = (e as Error)?.message || String(e);
		// The internet dropped and this is this till's own shift: counted here instead.
		const pos = usePosStore();
		const own = String(pos.posOpeningShift?.name || "");
		const ownServer = own ? await pos.knownServerShift().catch(() => "") : "";
		if ((msg === "__offline__" || /network|fetch|ERR_INTERNET/i.test(msg) || !navigator.onLine) && own && (shift.name === own || shift.name === ownServer)) {
			results[shift.name] = await countHere(own, Number(amount) || 0);
			amounts[shift.name] = undefined;
		} else error.value = msg;
	} finally {
		busy.value = "";
	}
}

/** Without internet: worked out on this computer (the last server figures plus what was done
 * here since), kept, and recorded on the server when the internet is back. */
async function countHere(shiftName: string, counted: number): Promise<CountResult> {
	const pos = usePosStore();
	const { getActingUser } = await import("@/services/electronBridge");
	const { queueAction, localNow } = await import("@/services/offlineActions");
	const summary = await pos.localShiftSummary();
	const cash = pos.cashModeOfPayment;
	const expected = Math.round((Number(summary?.expected_amounts?.[cash]?.amount) || 0) * 100) / 100;
	const difference = Math.round((counted - expected) * 100) / 100;
	const me = String(getActingUser() || useAuthStore().userName || "");
	queueAction({
		kind: "drawer_count",
		method: "xpos.api.restaurant.record_offline_drawer_count",
		local_shift: shiftName,
		args: { pos_opening_shift: shiftName, manager: me, counted_amount: counted, expected_amount: expected, at: localNow(), client_id: crypto.randomUUID() },
		label: useAuthStore().userFullName || me,
	});
	return { expected_amount: expected, counted_amount: counted, difference, result: Math.abs(difference) < 0.01 ? "Balanced" : difference < 0 ? "Short" : "Over" };
}

/** The branch asks for the full shift report at a drawer count: print it with this count. */
async function printCountReport(name: string, res: CountResult & { mode_of_payment?: string }) {
	try {
		const { serverShiftReport, printShiftReport } = await import("@/services/shiftReportPrint");
		const rep = (await serverShiftReport(name)) as Awaited<ReturnType<typeof serverShiftReport>> & {
			full_close?: number;
			opening?: { mode: string; amount: number }[];
		};
		if (!rep?.full_close) return;
		const mode = res.mode_of_payment || "Cash";
		rep.closing = [
			{
				mode,
				opening: rep.opening?.find((o) => o.mode === mode)?.amount || 0,
				expected: res.expected_amount,
				counted: res.counted_amount,
				difference: res.difference,
			},
		];
		await printShiftReport(rep, { title: __("Drawer count") });
	} catch (e) {
		console.error("Drawer count report failed", e);
	}
}

const newCode = ref("");
const codeFor = ref("");
const codeMsg = ref("");
const codeUsers = ref<{ user: string; full_name: string; has_code: boolean }[]>([]);
async function loadCodeUsers() {
	// Only the owner gets the list (to set others' codes); others set their own.
	codeUsers.value = ((await call("xpos.api.restaurant.count_code_users").catch(() => [])) || []) as typeof codeUsers.value;
}
async function saveCode() {
	codeMsg.value = "";
	try {
		await call("xpos.api.restaurant.set_count_code", { code: newCode.value, user: codeFor.value || null });
		codeMsg.value = "✓ " + __("Saved");
		newCode.value = "";
		void loadCodeUsers();
	} catch (e) {
		codeMsg.value = (e as Error)?.message || String(e);
	}
}

onMounted(() => {
	void load();
	void loadCodeUsers();
});
</script>
