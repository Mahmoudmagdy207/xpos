<template>
	<Dialog :open="staffCashGate.open" @update:open="(v: boolean) => !v && close()">
		<DialogContent class="max-w-md" data-testid="staff-cash-dialog">
			<DialogHeader>
				<DialogTitle>💵 {{ __("Advance / bonus for an employee") }}</DialogTitle>
				<DialogDescription>{{ __("Paid from the drawer. Someone with the power (Jobs) approves it.") }}</DialogDescription>
			</DialogHeader>
			<div class="space-y-3">
				<div class="grid grid-cols-2 gap-2">
					<Button :variant="kind === 'Advance' ? 'default' : 'outline'" @click="kind = 'Advance'">{{ __("Employee advance") }}</Button>
					<Button :variant="kind === 'Bonus' ? 'default' : 'outline'" @click="kind = 'Bonus'">{{ __("Employee bonus") }}</Button>
				</div>
				<p class="text-xs text-muted-foreground">
					{{ kind === "Advance" ? __("Taken off the salary. At most what the employee earned this month so far.") : __("Handed over now: not taken off the salary, not paid again.") }}
				</p>
				<div>
					<label class="mb-1 block text-sm font-semibold">{{ __("Employee") }}</label>
					<select v-model="employee" class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm" data-testid="staff-cash-employee">
						<option value="">—</option>
						<option v-for="e in list.employees" :key="e.employee" :value="e.employee">{{ e.employee_name }}</option>
					</select>
					<p v-if="loading" class="mt-1 text-xs text-muted-foreground">{{ __("Loading...") }}</p>
					<p v-else-if="!list.employees.length" class="mt-1 text-xs text-muted-foreground">{{ __("No employees in this branch.") }}</p>
					<!-- The cashier never sees what the employee earns or has left: only whether this amount is allowed. -->
					<p v-if="emp && kind === 'Advance' && amount > 0 && amount > left + 0.005" class="mt-1 text-xs text-red-600" data-testid="staff-cash-over">
						{{ __("This amount is more than this employee can take now.") }}
					</p>
				</div>
				<div>
					<label class="mb-1 block text-sm font-semibold">{{ __("Amount") }}</label>
					<input v-model.number="amount" type="number" min="0" step="any" dir="ltr" class="w-full rounded-md border border-border bg-background px-3 py-2 text-lg font-bold" data-testid="staff-cash-amount" />
				</div>
				<div>
					<label class="mb-1 block text-sm font-semibold">{{ __("Reason") }}</label>
					<input v-model.trim="reason" class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm" />
				</div>
				<p v-if="error" class="rounded bg-red-50 p-2 text-xs text-red-700">{{ error }}</p>
			</div>
			<DialogFooter class="gap-2">
				<Button variant="outline" @click="close">{{ __("Cancel") }}</Button>
				<Button :disabled="busy || !emp || !(amount > 0) || (kind === 'Advance' && amount > left + 0.005)" data-testid="staff-cash-pay" @click="pay">
					<Loader2 v-if="busy" class="h-4 w-4 animate-spin" />
					{{ __("Pay") }}
				</Button>
			</DialogFooter>
		</DialogContent>
	</Dialog>
	<ApprovalDialog
		:open="asking"
		action="staff_cash"
		invoice=""
		:title="kind === 'Advance' ? __('Approve an advance') : __('Approve a bonus')"
		@close="answer(null)"
		@approved="answer"
	/>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Loader2 } from "lucide-vue-next";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import ApprovalDialog from "@/components/dialogs/ApprovalDialog.vue";
import { call, showSuccess } from "@/services/api";
import { isOnline } from "@/utils";
import { localNow } from "@/services/offlineActions";
import type { Approval } from "@/services/activeApproval";
import { fetchStaffCash, payStaff, queuedAdvances, staffCashGate, staffCashRule, type StaffCashKind, type StaffCashList } from "@/services/staffCash";
import { usePosStore } from "@/stores/posStore";
import { useAuthStore } from "@/stores/authStore";
import { useMoney } from "@/composables/useMoney";
import __ from "@/lib/translate";

const posStore = usePosStore();
const auth = useAuthStore();
const { money } = useMoney();

const list = ref<StaffCashList>({ employees: [], advance_account: "", bonus_account: "" });
const loading = ref(false);
const kind = ref<StaffCashKind>("Advance");
const employee = ref("");
const amount = ref(0);
const reason = ref("");
const error = ref("");
const busy = ref(false);
const asking = ref(false);
let resolveAsk: ((a: Approval | null) => void) | null = null;

const emp = computed(() => list.value.employees.find((e) => e.employee === employee.value) || null);
const queued = computed(() => (emp.value ? queuedAdvances(emp.value.employee) : 0));
const left = computed(() => (emp.value ? Math.max(0, Math.round((emp.value.room - queued.value) * 100) / 100) : 0));

watch(
	() => staffCashGate.open,
	async (o) => {
		if (!o) return;
		kind.value = "Advance";
		employee.value = "";
		amount.value = 0;
		reason.value = error.value = "";
		loading.value = true;
		try {
			list.value = await fetchStaffCash(posStore.profileName || "");
		} catch (e) {
			error.value = e instanceof Error ? e.message : String(e);
		} finally {
			loading.value = false;
		}
	},
);

function close() {
	staffCashGate.open = false;
}

function answer(a: Approval | null) {
	asking.value = false;
	const r = resolveAsk;
	resolveAsk = null;
	r?.(a);
}

async function myPowers(): Promise<{ staff_cash?: boolean; owner?: boolean }> {
	const res = await call<{ staff_cash?: boolean; owner?: boolean }>("xpos.api.active_orders.get_my_powers", {
		pos_profile: posStore.profileName || "",
		for_user: auth.userName,
	}).catch(() => null);
	return res || {};
}

async function getApproval(): Promise<Approval | null> {
	const e = emp.value!;
	const me = auth.userName;
	const p = await myPowers();
	// The signed-in user allows it themselves, unless it is for them or for another with the power.
	if (p.staff_cash && (p.owner || (!e.power && e.user_id !== me))) {
		return { approver: me, approver_name: auth.userFullName || me, reason: reason.value, self: true, owner: !!p.owner, offline: !isOnline(), at: localNow() };
	}
	return new Promise((resolve) => {
		resolveAsk = resolve;
		asking.value = true;
	});
}

async function pay() {
	if (!emp.value || !(amount.value > 0)) return;
	error.value = "";
	busy.value = true;
	try {
		const a = await getApproval();
		if (!a) return;
		const broken = staffCashRule(emp.value, kind.value, amount.value, a, (s, args) => __(s, args as never));
		if (broken) {
			error.value = broken;
			return;
		}
		const localShift = String(posStore.posOpeningShift?.name || "");
		const shift = await posStore.knownServerShift();
		const res = await payStaff({
			profile: posStore.profileName || "",
			shift,
			localShift,
			account: kind.value === "Advance" ? list.value.advance_account : list.value.bonus_account,
			emp: emp.value,
			kind: kind.value,
			amount: amount.value,
			reason: reason.value || a.reason || "",
			approval: a,
		});
		showSuccess(
			(kind.value === "Advance" ? __("Advance paid: {0} to {1}", [money(amount.value), emp.value.employee_name]) : __("Bonus paid: {0} to {1}", [money(amount.value), emp.value.employee_name])) +
				(res.queued ? ` (${__("saved on this computer")})` : ""),
		);
		window.dispatchEvent(new Event("xpos:drawer-changed"));
		void fetchStaffCash(posStore.profileName || "").catch(() => undefined); // keep the list fresh
		close();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}
</script>
