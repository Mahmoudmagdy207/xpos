<template>
	<Dialog :open="open" @update:open="(val: boolean) => !val && emit('close')">
		<DialogScrollContent class="max-w-md p-0 gap-0 overflow-hidden" data-testid="manager-count-dialog">
			<DialogHeader class="px-5 pt-5 pb-3 border-b border-border">
				<DialogTitle class="flex items-center gap-2">
					<Calculator class="h-5 w-5 text-primary" />
					{{ __("Count the Drawer") }}
				</DialogTitle>
				<DialogDescription>
					{{
						__(
							"The manager signs in here to count. The cashier stays signed in and the shift stays open.",
						)
					}}
				</DialogDescription>
			</DialogHeader>

			<form v-if="!result" class="p-5 space-y-3" @submit.prevent="submit">
				<label class="block">
					<span class="mb-1 block text-sm font-medium">{{ __("Manager login") }}</span>
					<input
						v-model="manager"
						autocomplete="off"
						dir="ltr"
						class="w-full rounded-lg border border-border bg-background px-3 py-2.5"
						data-testid="manager-login"
					/>
				</label>
				<label class="block">
					<span class="mb-1 block text-sm font-medium">{{ __("Manager password") }}</span>
					<input
						v-model="password"
						type="password"
						autocomplete="new-password"
						dir="ltr"
						class="w-full rounded-lg border border-border bg-background px-3 py-2.5"
						data-testid="manager-password"
					/>
				</label>
				<label class="block">
					<span class="mb-1 block text-sm font-medium">{{ __("Cash counted in the drawer") }}</span>
					<input
						v-model.number="amount"
						type="number"
						inputmode="decimal"
						min="0"
						step="0.01"
						class="w-full rounded-lg border border-border bg-background px-3 py-2.5 text-lg font-bold"
						data-testid="manager-count-amount"
					/>
				</label>
				<p
					v-if="error"
					class="rounded-lg bg-red-500/10 px-3 py-2 text-sm text-red-700"
					data-testid="manager-count-error"
				>
					{{ error }}
				</p>
				<div class="flex justify-end gap-2 pt-2">
					<Button type="button" variant="outline" @click="emit('close')">{{ __("Cancel") }}</Button>
					<Button
						type="submit"
						:disabled="busy || !manager || !password || amount === null || amount === undefined"
					>
						<Loader2 v-if="busy" class="h-4 w-4 animate-spin" />
						<span v-else>{{ __("Check") }}</span>
					</Button>
				</div>
			</form>

			<div v-else class="p-5 space-y-3">
				<div
					class="rounded-xl border p-5 text-center"
					:class="resultClass"
					data-testid="manager-count-result"
					:data-result="result.result"
				>
					<p class="text-2xl font-extrabold">{{ resultLabel }}</p>
					<p v-if="result.result !== 'Balanced'" class="text-3xl font-black" dir="ltr">
						{{ money(Math.abs(result.difference)) }}
					</p>
					<p class="mt-1 text-sm opacity-80">
						{{ __("Counted") }}: {{ money(result.counted_amount) }}
					</p>
				</div>
				<p class="text-xs text-muted-foreground text-center">
					{{ __("Counted by") }} {{ result.counted_by_name }}
				</p>
				<div class="flex justify-end">
					<Button @click="emit('close')">{{ __("Done") }}</Button>
				</div>
			</div>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Calculator, Loader2 } from "lucide-vue-next";
import {
	Dialog,
	DialogDescription,
	DialogHeader,
	DialogScrollContent,
	DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { call } from "@/services/api";
import { isNetworkError } from "@/utils";
import { isElectron } from "@/services/electronBridge";
import { queueAction, localNow } from "@/services/offlineActions";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { usePosStore } from "@/stores/posStore";
import __ from "@/lib/translate";

defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: [] }>();

interface ManagerCountResult {
	result: "Balanced" | "Short" | "Over";
	difference: number;
	counted_amount: number;
	counted_by_name?: string;
	currency?: string;
	symbol?: string;
	symbol_on_right?: number;
}

const posStore = usePosStore();
const manager = ref("");
const password = ref("");
const amount = ref<number | null>(null);
const busy = ref(false);
const error = ref("");
const result = ref<ManagerCountResult | null>(null);

const money = (value: number) =>
	formatWithGivenSymbol(
		result.value?.currency || posStore.invoiceCurrency,
		Number(value || 0),
		result.value?.symbol,
		result.value?.symbol_on_right,
	);

const resultLabel = computed(() =>
	result.value?.result === "Balanced"
		? __("Drawer is balanced")
		: result.value?.result === "Short"
			? __("Short")
			: __("Over"),
);
const resultClass = computed(() =>
	result.value?.result === "Balanced"
		? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
		: result.value?.result === "Short"
			? "bg-red-500/10 border-red-500/30 text-red-700 dark:text-red-300"
			: "bg-amber-500/10 border-amber-500/30 text-amber-700 dark:text-amber-300",
);

/** The branch asks for the full shift report at a drawer count: printed on this till. */
async function printCountReport(res: ManagerCountResult | null) {
	const profile = (posStore.posProfile || {}) as Record<string, any>;
	const shift = posStore.posOpeningShift as Record<string, any> | null;
	if (!res || !shift || !Number(profile.xpos_full_close_report)) return;
	try {
		const { fullShiftReport, serverShiftReport, printShiftReport } = await import("@/services/shiftReportPrint");
		const { cashierRules } = await import("@/services/cashierRules");
		const { useAuthStore } = await import("@/stores/authStore");
		const { isElectron } = await import("@/services/electronBridge");
		const { hasPermission } = await import("@/services/userRights");
		const cash = posStore.cashModeOfPayment;
		const blind =
			(!!Number(profile.hide_expected_amount) && !hasPermission("view_expected_amount")) ||
			!!(cashierRules.value.restricted && cashierRules.value.no_reports);
		// Desktop: from the sales on this computer.
		const report = isElectron()
			? await fullShiftReport(shift as never, [{ mode_of_payment: cash, closing_amount: res.counted_amount }], {
					cashier: useAuthStore().userFullName,
					branch: String(profile.xpos_branch || ""),
					cash,
					serverShift: (await posStore.knownServerShift().catch(() => "")) || undefined,
				})
			: await serverShiftReport(String(shift.name));
		const row = report.closing.find((c) => c.mode === cash);
		const fromServer = !isElectron();
		report.closing = [
			{
				mode: cash,
				opening: row?.opening || 0,
				expected: row?.expected || 0,
				counted: res.counted_amount,
				difference: fromServer ? res.difference : row?.difference ?? res.difference,
			},
		];
		report.closed = "";
		report.closed_by = res.counted_by_name || "";
		void blind; // always the whole report: the manager counts and takes the paper
		await printShiftReport(report, { title: __("Drawer count") });
	} catch (e) {
		console.error("Drawer count report failed", e);
	}
}

async function submit() {
	const shift = posStore.posOpeningShift?.name;
	if (!shift || busy.value) return;
	busy.value = true;
	error.value = "";
	try {
		// The server counts what it has: this computer's sales and payouts go up first (a sale made a
		// few seconds ago would otherwise be missing and show a false overage).
		if (isElectron() && navigator.onLine && !(await sendWaitingFirst(String(shift)))) {
			error.value = __("Some sales are still being sent to the server. Try again in a few seconds.");
			return;
		}
		result.value = (await call("xpos.api.restaurant.count_drawer_with_manager", {
			opening_shift: shift,
			manager: manager.value,
			password: password.value,
			counted_amount: amount.value,
		})) as ManagerCountResult;
		void printCountReport(result.value);
	} catch (e) {
		if (isNetworkError(e) && isElectron()) {
			try {
				result.value = await countOffline(String(shift));
				void printCountReport(result.value);
			} catch (e2) {
				error.value = (e2 as Error)?.message || String(e2);
			}
		} else error.value = (e as Error)?.message || String(e);
	} finally {
		password.value = "";
		busy.value = false;
	}
}

/** Sends what this computer has not sent yet (sales, payouts, returns); true once nothing waits. */
async function sendWaitingFirst(shift: string): Promise<boolean> {
	const api = window.electronAPI as unknown as { triggerSync?: (withStuck?: boolean) => Promise<boolean> } | undefined;
	const { flushOfflineActions, pendingActions } = await import("@/services/offlineActions");
	const { getPendingInvoices } = await import("@/services/dbBridge");
	const until = Date.now() + 15000;
	let first = true;
	while (Date.now() < until) {
		const rows = ((await getPendingInvoices().catch(() => [])) || []) as Record<string, unknown>[];
		const sales = rows.filter((r) => !["synced", "deleted", "cancelled", "dead_letter", "needs_review"].includes(String(r.status)));
		const money = ["payout", "order_return", "driver_settle"].reduce((n, k) => n + pendingActions(k as never, shift).length, 0);
		if (!sales.length && !money) return true;
		if (first) {
			first = false;
			await api?.triggerSync?.(false).catch(() => false);
			await flushOfflineActions().catch(() => undefined);
		}
		await new Promise((r) => setTimeout(r, 1500));
	}
	return false;
}

/**
 * Without internet: the manager's password is checked against the one this computer knows (they
 * signed in here before), the drawer is compared with the cash this computer worked out (opening
 * + its sales − payouts), and the count is recorded on the server when the connection returns.
 */
async function countOffline(shift: string): Promise<ManagerCountResult> {
	const list = ((await call<{ user: string; full_name: string }[]>("xpos.api.restaurant.get_drawer_counters", { pos_profile: posStore.profileName }).catch(() => [])) || []) as {
		user: string;
		full_name: string;
	}[];
	const typed = manager.value.trim().toLowerCase();
	const who = list.find((u) => u.user.toLowerCase() === typed);
	if (!who) throw new Error(__("This user is not allowed to count the drawer (or was never seen on this computer)."));
	const desk = (window as unknown as { electronAPI?: { db?: { verifyPassword?: (u: string, p: string) => Promise<boolean> } } }).electronAPI;
	const ok = await desk?.db?.verifyPassword?.(who.user, password.value).catch(() => false);
	if (!ok) throw new Error(__("Wrong user or password (without internet only users who signed in on this computer can approve)."));
	const summary = await posStore.localShiftSummary();
	const cash = posStore.cashModeOfPayment;
	const expected = Math.round((Number(summary?.expected_amounts?.[cash]?.amount) || 0) * 100) / 100;
	const counted = Number(amount.value) || 0;
	const difference = Math.round((counted - expected) * 100) / 100;
	queueAction({
		kind: "drawer_count",
		method: "xpos.api.restaurant.record_offline_drawer_count",
		local_shift: shift,
		args: { pos_opening_shift: shift, manager: who.user, counted_amount: counted, expected_amount: expected, at: localNow(), client_id: crypto.randomUUID() },
		label: who.full_name,
	});
	return {
		result: Math.abs(difference) < 0.01 ? "Balanced" : difference < 0 ? "Short" : "Over",
		difference,
		counted_amount: counted,
		counted_by_name: who.full_name,
	};
}

onMounted(() => {
	// Keep who may count the drawer on this computer (for use without internet).
	if (isElectron()) void call("xpos.api.restaurant.get_drawer_counters", { pos_profile: posStore.profileName }).catch(() => undefined);
});
</script>
