<template>
	<Dialog
		:open="posStore.showClosingDialog"
		@update:open="
			(val: boolean) => {
				if (!val) close();
			}
		"
	>
		<DialogScrollContent class="max-w-2xl p-0 gap-0 overflow-hidden">
			<DialogHeader class="shrink-0 px-5 pt-5 pb-3 border-b border-border">
				<DialogTitle>{{ __("Close Shift") }}</DialogTitle>
				<DialogDescription>{{ __("Review and reconcile your shift") }}</DialogDescription>
			</DialogHeader>

			<div class="flex-1 overflow-y-auto p-5 space-y-4 xpos-scrollbar">
				<div v-if="isLoading" class="flex items-center justify-center py-12">
					<Loader2 class="w-8 h-8 text-primary animate-spin" />
				</div>

				<template v-else-if="summary">
					<p
						v-if="blind"
						class="text-sm text-muted-foreground bg-muted rounded-lg px-3 py-2"
						data-testid="blind-closing-note"
					>
						{{
							__(
								"Count the drawer and enter what you counted. Expected amounts are hidden for this POS Profile.",
							)
						}}
					</p>
					<p v-if="scheduledLater > 0" class="rounded-lg bg-violet-500/10 px-3 py-2 text-sm text-violet-800 dark:text-violet-300">
						🕒 {{ __("{0} pickup order(s) are scheduled for later: they stay and come up in the next shift at their time.", [scheduledLater]) }}
					</p>
					<div
						v-if="(summary as any).offline"
						class="space-y-2 rounded-lg border border-red-300 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300"
						data-testid="offline-closing-note"
					>
						<p class="font-bold">
							{{ __("No connection to the server: these numbers are only what this computer has.") }}
						</p>
						<p>
							{{
								__(
									"Money settled with drivers, orders paid on another computer or before the connection dropped may be missing, so the expected cash can be wrong. Best: wait for the internet and try again.",
								)
							}}
						</p>
						<div class="flex flex-wrap items-center gap-3">
							<Button size="sm" variant="outline" :disabled="isLoading" @click="retryOnline">{{ __("Try again with the server") }}</Button>
							<label class="flex items-center gap-2 text-xs font-semibold">
								<input v-model="offlineAck" type="checkbox" />
								{{ __("I know: close on this computer now (sent when the internet returns)") }}
							</label>
						</div>
					</div>
					<div :class="blind ? 'grid grid-cols-1 gap-3' : 'grid grid-cols-3 gap-3'">
						<Card class="bg-primary/5 border-primary/20">
							<CardContent class="p-4 text-center">
								<p class="text-xs font-medium text-primary/70 mb-1">
									{{ __("Total Invoices") }}
								</p>
								<p class="text-2xl font-extrabold text-primary">
									{{ summary.total_invoices }}
								</p>
							</CardContent>
						</Card>
						<Card v-if="!blind" class="bg-emerald-500/5 border-emerald-500/20">
							<CardContent class="p-4 text-center">
								<p class="text-xs font-medium text-emerald-600 dark:text-emerald-400 mb-1">
									{{ __("Grand Total") }}
								</p>
								<p class="text-2xl font-extrabold text-emerald-700 dark:text-emerald-300">
									{{ money(summary.grand_total ?? 0) }}
								</p>
							</CardContent>
						</Card>
						<Card v-if="!blind" class="bg-blue-500/5 border-blue-500/20">
							<CardContent class="p-4 text-center">
								<p class="text-xs font-medium text-blue-600 dark:text-blue-400 mb-1">
									{{ __("Net Total") }}
								</p>
								<p class="text-2xl font-extrabold text-blue-700 dark:text-blue-300">
									{{ money(summary.net_total ?? 0) }}
								</p>
							</CardContent>
						</Card>
					</div>

					<div class="grid grid-cols-2 gap-3">
						<Card
							v-if="(summary as any).returns_count > 0"
							class="bg-amber-500/5 border-amber-500/20"
						>
							<CardContent class="p-3 text-center">
								<p class="text-xs font-medium text-amber-600 dark:text-amber-400 mb-1">
									{{ __("Returns") }}
								</p>
								<p class="text-lg font-bold text-amber-700 dark:text-amber-300">
									{{ (summary as any).returns_count }}
								</p>
							</CardContent>
						</Card>
						<Card
							v-if="(summary as any).total_taxes > 0"
							class="bg-violet-500/5 border-violet-500/20"
						>
							<CardContent class="p-3 text-center">
								<p class="text-xs font-medium text-violet-600 dark:text-violet-400 mb-1">
									{{ __("Total Taxes") }}
								</p>
								<p class="text-lg font-bold text-violet-700 dark:text-violet-300">
									{{ money((summary as any).total_taxes ?? 0) }}
								</p>
							</CardContent>
						</Card>
					</div>

					<div v-if="(summary as any).tax_summary && (summary as any).tax_summary.length > 0">
						<h3 class="text-sm font-semibold text-foreground mb-2">
							{{ __("Tax Breakdown") }}
						</h3>
						<div class="space-y-1">
							<div
								v-for="tax in (summary as any).tax_summary"
								:key="tax.account_head || tax.description"
								class="flex items-center justify-between text-sm bg-muted rounded-lg px-3 py-2"
							>
								<span class="text-muted-foreground">{{
									tax.description || tax.account_head
								}}</span>
								<span class="font-medium text-foreground">{{
									money(tax.tax_amount ?? 0)
								}}</span>
							</div>
						</div>
					</div>

					<div>
						<h3 class="text-sm font-semibold text-foreground mb-3">
							{{ __("Payment Reconciliation") }}
						</h3>
						<div class="border border-border rounded-lg overflow-hidden">
							<div class="overflow-x-auto">
								<table class="w-full text-sm min-w-105">
									<thead class="bg-muted">
										<tr>
											<th
												class="text-start px-4 py-2.5 text-muted-foreground font-medium"
											>
												{{ __("Method") }}
											</th>
											<th
												v-if="!blind"
												class="text-end px-4 py-2.5 text-muted-foreground font-medium"
											>
												{{ __("Opening") }}
											</th>
											<th
												v-if="!blind"
												class="text-end px-4 py-2.5 text-muted-foreground font-medium"
											>
												{{ __("Expected") }}
											</th>
											<th
												class="text-end px-4 py-2.5 text-muted-foreground font-medium"
											>
												{{ __("Closing") }}
											</th>
											<th
												v-if="!blind"
												class="text-end px-4 py-2.5 text-muted-foreground font-medium"
											>
												{{ __("Difference") }}
											</th>
										</tr>
									</thead>
									<tbody>
										<tr
											v-for="(detail, index) in closingDetails"
											:key="detail.mode_of_payment"
											class="border-t border-border"
											data-testid="closing-row"
											:data-mode="detail.mode_of_payment"
										>
											<td class="px-4 py-2.5 font-medium text-foreground">
												{{ __(detail.mode_of_payment) }}
												<span
													class="block text-[11px] font-normal text-muted-foreground"
													data-testid="closing-currency"
												>
													{{ detail.currency }}
												</span>
												<span
													v-if="detail.mode_of_payment === posStore.giftCardMode"
													class="block text-[11px] font-normal text-muted-foreground"
												>
													{{ __("Taken from gift cards, not counted in the till") }}
												</span>
											</td>
											<td
												v-if="!blind"
												class="px-4 py-2.5 text-end text-muted-foreground"
											>
												{{ formatFor(detail.currency, detail.opening_amount) }}
											</td>
											<td
												v-if="!blind"
												class="px-4 py-2.5 text-end text-muted-foreground"
												data-testid="closing-expected"
											>
												{{ formatFor(detail.currency, detail.expected_amount) }}
											</td>
											<td class="px-4 py-2.5 text-end">
												<NumberInput
													v-model="closingDetails[index].closing_amount"
													:min="0"
													:max="999999999999"
													:precision="precisionFor(detail.currency)"
													class="w-28 text-end text-sm ms-auto"
													data-testid="closing-input"
													:disabled="
														detail.mode_of_payment === posStore.giftCardMode
													"
													@change="calculateDifference(index)"
												/>
											</td>
											<td
												v-if="!blind"
												class="px-4 py-2.5 text-end font-bold"
												data-testid="closing-difference"
												:class="
													detail.difference >= 0
														? 'text-emerald-600'
														: 'text-destructive'
												"
											>
												{{ detail.difference >= 0 ? "+" : ""
												}}{{ formatFor(detail.currency, detail.difference) }}
											</td>
										</tr>
									</tbody>
								</table>
							</div>
						</div>
					</div>

					<DrawerPayouts @changed="reloadSummary" />
				</template>
				<!-- Why the shift did not close (e.g. orders still out with drivers): stays on screen. -->
				<div
					v-if="closeError"
					class="mt-3 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm font-medium text-destructive whitespace-pre-line"
					ref="closeErrorBox"
					data-testid="close-shift-error"
				>
					{{ closeError }}
				</div>
			</div>

			<DialogFooter class="shrink-0 border-t border-border px-5 py-4">
				<template v-if="shiftClosed">
					<Button
						v-if="closedShiftName && !blind"
						variant="outline"
						class="gap-1.5"
						@click="printShiftSummary"
					>
						<Printer class="w-4 h-4" />
						{{ __("Print Summary") }}
					</Button>
					<Button @click="close">{{ __("Done") }}</Button>
				</template>
				<template v-else>
					<Button variant="outline" @click="close">{{ __("Cancel") }}</Button>
					<Button
						variant="destructive"
						class="font-bold"
						:disabled="isClosing || isLoading || (!!(summary as any)?.offline && !offlineAck)"
						@click="handleCloseShift"
					>
						<template v-if="isClosing">
							<Loader2 class="w-4 h-4 animate-spin" />
							{{ __("Closing...") }}
						</template>
						<span v-else>{{ __("Close Shift") }}</span>
					</Button>
				</template>
			</DialogFooter>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, nextTick } from "vue";
import { usePosStore } from "@/stores/posStore";
import { useMoney } from "@/composables/useMoney";
import { call, showSuccess, showError } from "@/services/api";
import { hasPermission } from "@/services/userRights";
import { isNetworkError } from "@/utils";
import { formatFor, precisionFor, roundFor } from "@/composables/useCurrency";
import type { ShiftModeTotal } from "@/types/pos.types";
import {
	Dialog,
	DialogScrollContent,
	DialogDescription,
	DialogFooter,
	DialogHeader,
	DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { NumberInput } from "@/components/ui/number-input";
import DrawerPayouts from "@/components/dialogs/DrawerPayouts.vue";
import { Card, CardContent } from "@/components/ui/card";
import { Loader2, Printer } from "lucide-vue-next";
import __ from "@/lib/translate";

interface ClosingSummary {
	total_invoices?: number;
	grand_total?: number;
	net_total?: number;
	payment_summary?: Record<string, ShiftModeTotal>;
	opening_balances?: Record<string, ShiftModeTotal>;
	expected_amounts?: Record<string, ShiftModeTotal>;
	blind_closing?: boolean;
	payment_modes?: Record<string, { currency: string }>;
	[key: string]: unknown;
}

interface ClosingDetail {
	mode_of_payment: string;
	currency: string;
	opening_amount: number;
	expected_amount: number;
	closing_amount: number;
	difference: number;
}

const posStore = usePosStore();
const { money } = useMoney();

const isLoading = ref(true);
const isClosing = ref(false);
const shiftClosed = ref(false);
const closedShiftName = ref("");
const summary = ref<ClosingSummary | null>(null);
const closingDetails = ref<ClosingDetail[]>([]);
/** Expected amounts worked out on this device when closing offline (kept even on a blind count). */
const expectedOffline = ref<Record<string, { amount: number }> | null>(null);

const blind = computed(() => !!summary.value?.blind_closing);

function buildClosingDetails(data: ClosingSummary): ClosingDetail[] {
	if (data.blind_closing) {
		const modes = Object.entries(data.payment_modes || {});
		const rows = modes.length
			? modes
			: [[posStore.cashModeOfPayment || "Cash", { currency: posStore.invoiceCurrency }] as const];

		return rows.map(([mode, row]) => ({
			mode_of_payment: mode,
			currency: row.currency || posStore.invoiceCurrency,
			opening_amount: 0,
			expected_amount: 0,
			closing_amount: 0,
			difference: 0,
		}));
	}

	const expectedAmounts = data.expected_amounts || {};
	const openingBalances = data.opening_balances || {};
	const modes = Object.keys(expectedAmounts).length
		? Object.keys(expectedAmounts)
		: Object.keys(openingBalances);

	if (modes.length === 0) {
		return [
			{
				mode_of_payment: posStore.cashModeOfPayment || "Cash",
				currency: posStore.invoiceCurrency,
				opening_amount: 0,
				expected_amount: 0,
				closing_amount: 0,
				difference: 0,
			},
		];
	}

	return modes.map((mode) => {
		const expected = expectedAmounts[mode]?.amount ?? openingBalances[mode]?.amount ?? 0;
		return {
			mode_of_payment: mode,
			currency:
				expectedAmounts[mode]?.currency ||
				openingBalances[mode]?.currency ||
				posStore.invoiceCurrency,
			opening_amount: openingBalances[mode]?.amount ?? 0,
			expected_amount: expected,
			closing_amount: Math.max(0, expected), // a drawer never holds less than nothing
			difference: 0,
		};
	});
}

/** A payout changed the expected cash: refresh it but keep what the cashier already counted. */
async function reloadSummary() {
	try {
		const data = (await posStore.fetchClosingData()) as ClosingSummary | undefined;
		if (!data) return;
		const counted = new Map(closingDetails.value.map((d) => [d.mode_of_payment, d.closing_amount]));
		summary.value = data;
		closingDetails.value = buildClosingDetails(data).map((d, i) => {
			const keep = counted.get(d.mode_of_payment);
			const row = keep !== undefined ? { ...d, closing_amount: keep } : d;
			return row;
		});
		closingDetails.value.forEach((_d, i) => calculateDifference(i));
	} catch {
		/* the payout is saved; the totals refresh on the next open */
	}
}

/** Closing without the server: only after the cashier says they know the numbers may be short. */
const offlineAck = ref(false);
const scheduledLater = ref(0);
async function retryOnline() {
	isLoading.value = true;
	try {
		const data = (await posStore.fetchClosingData()) as ClosingSummary | undefined;
		if (data) {
			summary.value = data;
			closingDetails.value = buildClosingDetails(data);
			expectedOffline.value = null;
			offlineAck.value = false;
		}
	} catch (error) {
		showError(isNetworkError(error) ? __("Still no connection to the server.") : error instanceof Error ? error.message : String(error));
	} finally {
		isLoading.value = false;
	}
}

onMounted(async () => {
	void Promise.resolve()
		.then(() => call<number>("xpos.api.delivery.scheduled_count", { pos_profile: posStore.profileName }))
		.then((n) => (scheduledLater.value = Number(n) || 0))
		.catch(() => undefined);
	try {
		// A slow or half-working connection must not leave the screen turning: after a few
		// seconds the totals come from this computer, as without internet.
		const data = (await Promise.race([
			posStore.fetchClosingData(),
			new Promise<never>((_r, reject) => setTimeout(() => reject(new Error("__offline__")), 15000)),
		])) as ClosingSummary | undefined;
		summary.value = data || null;
		if (data) closingDetails.value = buildClosingDetails(data);
	} catch (error) {
		if (isNetworkError(error)) {
			// Server unreachable: work the totals out from the sales kept on this device.
			const local = await Promise.race([
				posStore.localShiftSummary().catch(() => null),
				new Promise<null>((r) => setTimeout(() => r(null), 8000)),
			]);
			if (local) {
				posStore.offlineInvoiceCount = local.total_invoices;
				const data = { ...(local as unknown as ClosingSummary), blind_closing: !!Number((posStore.posProfile as Record<string, unknown> | null)?.hide_expected_amount) && !hasPermission("view_expected_amount"), offline: true };
				if (data.blind_closing) {
					data.payment_modes = Object.fromEntries(
						Object.entries(local.expected_amounts).map(([m, v]) => [m, { currency: v.currency }]),
					);
				}
				summary.value = data;
				expectedOffline.value = local.expected_amounts;
				closingDetails.value = buildClosingDetails(data);
				return;
			}
			const modes: Record<string, { currency: string }> = {};
			for (const m of posStore.paymentMethods) {
				modes[m.mode_of_payment] = { currency: m.pos_tender_currency || posStore.invoiceCurrency };
			}
			const { useOfflineStore } = await import("@/stores/offlineStore");
			const data: ClosingSummary = {
				blind_closing: true,
				offline: true,
				total_invoices: useOfflineStore().pendingCount,
				payment_modes: modes,
			};
			summary.value = data;
			closingDetails.value = buildClosingDetails(data);
		} else {
			showError(error instanceof Error && error.message ? error.message : "Failed to load shift data");
		}
	} finally {
		isLoading.value = false;
	}
});

function calculateDifference(index: number) {
	if (blind.value) return;
	const detail = closingDetails.value[index];
	detail.difference = roundFor(detail.currency, (detail.closing_amount || 0) - detail.expected_amount);
}

const closeError = ref("");
const closeErrorBox = ref<HTMLElement | null>(null);

async function handleCloseShift() {
	if (isClosing.value) return;
	if (!hasPermission("close_shift")) {
		showError(__("Only a Supervisor can close a shift."));
		return;
	}
	isClosing.value = true;
	closeError.value = "";

	try {
		const details = expectedOffline.value
			? closingDetails.value.map((d) => ({ ...d, expected_amount: expectedOffline.value?.[d.mode_of_payment]?.amount ?? d.expected_amount }))
			: closingDetails.value;
		const result = (await posStore.closeShift(details)) as { name?: string } | undefined;
		closedShiftName.value = result?.name || "";
		shiftClosed.value = true;
		showSuccess(__("Shift closed successfully!"));
	} catch (error: unknown) {
		const text = String((error as Error)?.message || error)
			.replace(/<br\s*\/?>/gi, "\n")
			.replace(/<[^>]+>/g, "");
		closeError.value = text;
		await nextTick();
		closeErrorBox.value?.scrollIntoView({ behavior: "smooth", block: "nearest" });
		showError(__("The shift was not closed"));
	} finally {
		isClosing.value = false;
	}
}

function printShiftSummary() {
	const name = closedShiftName.value;
	if (!name) return;
	const url = `/printview?doctype=POS+Closing+Entry&name=${name}&no_letterhead=0&trigger_print=1`;
	window.open(url, "_blank");
}

function close() {
	posStore.showClosingDialog = false;
}
</script>
