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
import { computed, ref } from "vue";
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
		const { localShiftReport, serverShiftReport, printShiftReport } = await import("@/services/shiftReportPrint");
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
			? await localShiftReport(shift as never, [{ mode_of_payment: cash, closing_amount: res.counted_amount }], { cashier: useAuthStore().userFullName, branch: String(profile.xpos_branch || ""), cash })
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
		result.value = (await call("xpos.api.restaurant.count_drawer_with_manager", {
			opening_shift: shift,
			manager: manager.value,
			password: password.value,
			counted_amount: amount.value,
		})) as ManagerCountResult;
		void printCountReport(result.value);
	} catch (e) {
		error.value = (e as Error)?.message || String(e);
	} finally {
		password.value = "";
		busy.value = false;
	}
}
</script>
