<template>
	<div v-if="enabled" data-testid="drawer-payouts">
		<h3 class="mb-3 text-sm font-semibold text-foreground">{{ __("Paid out of the drawer") }}</h3>
		<div class="overflow-hidden rounded-lg border border-border">
			<ul v-if="payouts.length" class="divide-y divide-border text-sm">
				<li
					v-for="row in payouts"
					:key="row.name"
					class="flex items-center justify-between gap-3 px-4 py-2"
					data-testid="drawer-payout"
				>
					<span class="min-w-0">
						<span class="font-medium">{{ category(row.expense_account || row.target_account) }}</span>
						<span v-if="row.remarks" class="block truncate text-xs text-muted-foreground">{{
							row.remarks
						}}</span>
						<span v-if="row.pending" class="block text-xs text-amber-600">⏳ {{ __("Saved on this computer: goes up when the internet is back") }}</span>
					</span>
					<span class="font-semibold text-destructive">-{{ money(row.amount) }}</span>
				</li>
				<li class="flex items-center justify-between bg-muted/50 px-4 py-2 font-bold">
					<span>{{ __("Total paid out") }}</span>
					<span class="text-destructive" data-testid="drawer-payout-total">-{{ money(total) }}</span>
				</li>
			</ul>
			<p v-else class="px-4 py-3 text-sm text-muted-foreground">
				{{ __("Nothing paid out of the drawer this shift.") }}
			</p>

			<div class="grid grid-cols-1 gap-2 border-t border-border bg-muted/30 p-3 sm:grid-cols-[10rem_1fr_7rem_auto]">
				<select
					v-model="account"
					class="rounded-lg border border-border bg-background px-2 py-2 text-sm"
					data-testid="drawer-payout-category"
				>
					<option v-for="a in accounts" :key="a" :value="a">{{ category(a) }}</option>
				</select>
				<input
					v-model.trim="reason"
					class="rounded-lg border border-border bg-background px-3 py-2 text-sm"
					:placeholder="__('What was it for? (e.g. fixing the tap)')"
					data-testid="drawer-payout-reason"
				/>
				<input
					v-model.number="amount"
					type="number"
					min="0"
					step="any"
					inputmode="decimal"
					dir="ltr"
					class="rounded-lg border border-border bg-background px-3 py-2 text-sm"
					:placeholder="__('Amount')"
					data-testid="drawer-payout-amount"
				/>
				<button
					type="button"
					class="text-start text-sm font-semibold text-primary underline sm:col-span-4"
					data-testid="drawer-staff-cash"
					@click="openStaffCash()"
				>
					💵 {{ __("Advance / bonus for an employee") }}
				</button>
				<button
					class="rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground disabled:opacity-50"
					:disabled="saving || !account || !(amount > 0)"
					data-testid="drawer-payout-add"
					@click="add"
				>
					{{ saving ? __("Saving...") : __("Add") }}
				</button>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { call, showError, showSuccess } from "@/services/api";
import { __ } from "@/lib/translate";
import { usePosStore } from "@/stores/posStore";
import { useMoney } from "@/composables/useMoney";
import { isElectron } from "@/services/electronBridge";
import { isNetworkError } from "@/utils";
import { pendingActions, queueAction } from "@/services/offlineActions";
import { isStaffCashAccount, openStaffCash } from "@/services/staffCash";
import { notePayout, shiftPayouts } from "@/services/payoutLedger";

const CTX_KEY = "xpos_payout_context";

/** Payouts of this shift kept on this computer, not on the server yet. */
function queued(): Payout[] {
	const local = String(posStore.posOpeningShift?.name || "");
	return pendingActions("payout", local).map((a) => {
		const p = JSON.parse(String(a.args.payload || "{}"));
		const remarks = p.staff_cash ? [p.employee_name, p.reason].filter(Boolean).join(" — ") : p.reason;
		return { name: a.id, amount: Number(a.amount) || 0, remarks, expense_account: p.expense_account, pending: true };
	});
}

interface Payout {
	name: string;
	amount: number;
	remarks?: string;
	expense_account?: string;
	target_account?: string;
	pending?: boolean;
}

const emit = defineEmits<{ changed: [] }>();
const posStore = usePosStore();
const { money } = useMoney();

const enabled = ref(false);
const accounts = ref<string[]>([]);
const payouts = ref<Payout[]>([]);
const account = ref("");
const reason = ref("");
const amount = ref<number>(0);
const saving = ref(false);
let shiftName = "";

const total = computed(() => payouts.value.reduce((sum, row) => sum + (Number(row.amount) || 0), 0));

/** "صيانة - KAK" → "صيانة" */
function category(acc?: string): string {
	return (acc || "").replace(/\s+-\s+[^-]+$/, "");
}

async function loadPayouts() {
	let server: Payout[] = [];
	try {
		const res = await call<{ data: Payout[] }>("xpos.api.cash_movements.get_shift_cash_movements", {
			pos_opening_shift: shiftName,
			movement_type: "Expense",
			limit_page_length: 100,
		});
		server = res?.data || [];
	} catch (error) {
		if (!isNetworkError(error)) throw error;
		// No internet: every payout made here this shift (also the ones already sent).
		payouts.value = shiftPayouts(String(posStore.posOpeningShift?.name || "")).map((r) => ({
			name: r.cid,
			amount: r.amount,
			remarks: r.label,
			expense_account: r.account,
			pending: r.pending,
		}));
		return;
	}
	payouts.value = [...server, ...queued()];
}

async function load() {
	const profile = posStore.posProfile?.name;
	if (!profile) return;
	try {
		type Ctx = { enable_cash_movement?: number; allow_pos_expense?: number; expense_accounts?: { account: string }[] };
		let ctx: Ctx | null = null;
		try {
			ctx = await call<Ctx>("xpos.api.cash_movements.get_cash_movement_context", { pos_profile: profile });
			localStorage.setItem(`${CTX_KEY}:${profile}`, JSON.stringify(ctx || {}));
		} catch (error) {
			// No internet: what this computer last knew.
			if (!isNetworkError(error) || !isElectron()) throw error;
			ctx = JSON.parse(localStorage.getItem(`${CTX_KEY}:${profile}`) || "null");
		}
		accounts.value = (ctx?.expense_accounts || []).map((r) => r.account).filter((a) => !isStaffCashAccount(a));
		enabled.value = !!(ctx?.enable_cash_movement && ctx?.allow_pos_expense && accounts.value.length);
		if (!enabled.value) return;
		account.value = accounts.value[0];
		shiftName = (await posStore.knownServerShift()) || String(posStore.posOpeningShift?.name || "");
		await loadPayouts();
	} catch {
		enabled.value = false;
	}
}

async function add() {
	if (!(amount.value > 0) || !account.value) return;
	saving.value = true;
	try {
		const clientId = crypto.randomUUID();
		const payload = {
			pos_profile: posStore.posProfile?.name,
			pos_opening_shift: shiftName,
			expense_account: account.value,
			amount: amount.value,
			reason: reason.value || category(account.value),
			client_request_id: clientId,
		};
		const note = () => notePayout(String(posStore.posOpeningShift?.name || ""), { cid: clientId, amount: amount.value, label: payload.reason, account: account.value });
		try {
			// The shift not on the server yet: kept here and sent with it (never on a wrong shift).
			if (isElectron() && !(await posStore.knownServerShift())) throw new Error("__offline__");
			await call("xpos.api.cash_movements.create_pos_expense", { payload: JSON.stringify(payload) });
			note();
		} catch (error) {
			if (!isNetworkError(error) || !isElectron()) throw error;
			note();
			// No internet: kept on this computer, sent (once) when the server answers.
			queueAction({
				kind: "payout",
				method: "xpos.api.cash_movements.create_pos_expense",
				args: { payload: JSON.stringify(payload) },
				local_shift: String(posStore.posOpeningShift?.name || ""),
				amount: amount.value,
				label: payload.reason,
			});
		}
		showSuccess(__("Recorded: {0} paid out", [money(amount.value)]));
		reason.value = "";
		amount.value = 0;
		await loadPayouts();
		emit("changed");
	} catch (err) {
		showError(err instanceof Error ? err.message : __("Could not record the payout."));
	} finally {
		saving.value = false;
	}
}

onMounted(load);
// An advance / bonus paid from its own screen: show it here and recount the drawer.
const onDrawer = () => {
	void loadPayouts().then(() => emit("changed"));
};
onMounted(() => window.addEventListener("xpos:drawer-changed", onDrawer));
onBeforeUnmount(() => window.removeEventListener("xpos:drawer-changed", onDrawer));
</script>
