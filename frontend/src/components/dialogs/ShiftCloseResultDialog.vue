<template>
	<Dialog :open="!!result" @update:open="(val: boolean) => !val && close()">
		<DialogScrollContent class="max-w-md p-0 gap-0 overflow-hidden" data-testid="shift-close-result">
			<DialogHeader class="px-5 pt-5 pb-3 border-b border-border">
				<DialogTitle>{{ __("Shift Closing Result") }}</DialogTitle>
				<DialogDescription>{{
					__("The shift is closed. Here is how your count compares.")
				}}</DialogDescription>
			</DialogHeader>

			<div class="p-5 space-y-4">
				<div
					v-if="result?.offline && !rows.length"
					class="rounded-xl p-5 text-center border bg-amber-500/10 border-amber-500/30 text-amber-800 dark:text-amber-200"
					data-testid="shift-close-offline"
				>
					<p class="text-xl font-extrabold">{{ __("Shift closed on this device") }}</p>
					<p class="mt-1 text-sm">
						{{
							__(
								"It will be sent when the connection returns, and the result will appear then.",
							)
						}}
					</p>
				</div>
				<div
					v-else
					class="rounded-xl p-5 text-center border"
					:class="statusClass"
					data-testid="shift-close-status"
					:data-status="status"
				>
					<component :is="statusIcon" class="w-10 h-10 mx-auto mb-2" />
					<p class="text-2xl font-extrabold">{{ statusLabel }}</p>
					<p v-if="status !== 'balanced'" class="text-3xl font-black mt-1" dir="ltr">
						{{ fmt(currency, Math.abs(total)) }}
					</p>
				</div>

				<p
					v-if="result?.offline && rows.length"
					class="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-center text-xs text-amber-800 dark:text-amber-200"
					data-testid="shift-close-offline-note"
				>
					{{ __("Closed without internet: worked out on this device. It is sent when the connection returns.") }}
				</p>

				<table v-if="rows.length" class="w-full text-sm">
					<thead>
						<tr class="text-muted-foreground">
							<th class="text-start py-1.5 font-medium">{{ __("Method") }}</th>
							<th class="text-end py-1.5 font-medium">{{ __("You Counted") }}</th>
							<th class="text-end py-1.5 font-medium">{{ __("Difference") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="row in rows" :key="row.mode_of_payment" class="border-t border-border">
							<td class="py-2 font-medium">{{ __(row.mode_of_payment) }}</td>
							<td class="py-2 text-end">
								{{ fmt(row.currency, row.closing_amount) }}
							</td>
							<td class="py-2 text-end font-bold" :class="diffClass(row.difference)">
								{{ row.difference > 0 ? "+" : "" }}{{ fmt(row.currency, row.difference) }}
							</td>
						</tr>
					</tbody>
				</table>
				<p class="text-xs text-muted-foreground">
					{{ __("Invoices") }}: {{ result?.total_invoices ?? 0 }}
				</p>
			</div>

			<DialogFooter class="border-t border-border px-5 py-4">
				<Button variant="outline" class="gap-1.5" @click="printFull">
					<Printer class="w-4 h-4" />
					{{ __("Print") }}
				</Button>
				<Button @click="close">{{ __("Done") }}</Button>
			</DialogFooter>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { onMounted, computed } from "vue";
import { CheckCircle2, Printer, TrendingDown, TrendingUp } from "lucide-vue-next";
import {
	Dialog,
	DialogDescription,
	DialogFooter,
	DialogHeader,
	DialogScrollContent,
	DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { printReceiptHtml } from "@/composables/usePrintInvoice";
import { cachedReceiptPrinter, canPrintToNetwork } from "@/services/networkPrinter";
import { getWindowsReceiptPrinter } from "@/services/electronBridge";
import { usePosStore } from "@/stores/posStore";
import __ from "@/lib/translate";

interface ResultRow {
	mode_of_payment: string;
	currency?: string;
	closing_amount: number;
	difference: number;
}

const posStore = usePosStore();
const result = computed(() => posStore.shiftCloseResult);
const rows = computed<ResultRow[]>(() => (result.value?.reconciliation as ResultRow[]) || []);
const currency = computed(
	() => rows.value.find((r) => r.currency)?.currency || posStore.invoiceCurrency || "EGP",
);
const fmt = (cur: string | undefined, value: number) =>
	formatWithGivenSymbol(
		cur || currency.value,
		value,
		result.value?.currency_symbol,
		result.value?.symbol_on_right,
	);
const total = computed(() => Math.round(Number(result.value?.total_difference || 0) * 100) / 100);
const status = computed(() =>
	Math.abs(total.value) < 0.01 ? "balanced" : total.value < 0 ? "short" : "over",
);

const statusLabel = computed(() =>
	status.value === "balanced"
		? __("Drawer is balanced")
		: status.value === "short"
			? __("Short")
			: __("Over"),
);
const statusIcon = computed(() =>
	status.value === "balanced" ? CheckCircle2 : status.value === "short" ? TrendingDown : TrendingUp,
);
const statusClass = computed(() =>
	status.value === "balanced"
		? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
		: status.value === "short"
			? "bg-red-500/10 border-red-500/30 text-red-700 dark:text-red-300"
			: "bg-amber-500/10 border-amber-500/30 text-amber-700 dark:text-amber-300",
);

function diffClass(value: number) {
	if (Math.abs(value) < 0.01) return "text-emerald-600";
	return value < 0 ? "text-destructive" : "text-amber-600";
}

function escapeHtml(value: unknown): string {
	return String(value ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

function print() {
	const r = result.value;
	if (!r) return;
	const rtl = document.documentElement.dir === "rtl";
	const lines = rows.value
		.map(
			(row) =>
				`<tr><td>${escapeHtml(row.mode_of_payment)}</td><td class="n">${escapeHtml(fmt(row.currency, row.closing_amount))}</td><td class="n">${escapeHtml(fmt(row.currency, row.difference))}</td></tr>`,
		)
		.join("");
	void printReceiptHtml(`<!DOCTYPE html><html dir="${rtl ? "rtl" : "ltr"}"><head><meta charset="utf-8"><style>
		body{font-family:Tahoma,"Segoe UI",Arial,sans-serif;width:76mm;margin:0;padding:2mm;color:#000;font-size:10pt}
		h1{font-size:13pt;text-align:center;margin:0 0 2mm} .c{text-align:center} .big{font-size:16pt;font-weight:bold;text-align:center;margin:3mm 0}
		table{width:100%;border-collapse:collapse} td,th{padding:1mm 0;border-bottom:1px dashed #000} .n{text-align:${rtl ? "left" : "right"}}
	</style></head><body>
		<h1>${escapeHtml(__("Shift Closing Result"))}</h1>
		<div class="c">${escapeHtml(r.pos_profile || "")} — ${escapeHtml(r.user || "")}</div>
		<div class="c">${escapeHtml(r.posting_date || "")} · ${escapeHtml(r.name || "")}</div>
		${r.grand_total != null ? `<div class="c" style="margin-top:2mm">${escapeHtml(__("Sales"))}: <b>${escapeHtml(fmt(currency.value, Number(r.grand_total) || 0))}</b></div>` : ""}
		<div class="big">${escapeHtml(statusLabel.value)}${status.value === "balanced" ? "" : " " + escapeHtml(fmt(currency.value, Math.abs(total.value)))}</div>
		<table><tr><th>${escapeHtml(__("Method"))}</th><th class="n">${escapeHtml(__("You Counted"))}</th><th class="n">${escapeHtml(__("Difference"))}</th></tr>${lines}</table>
		<div class="c" style="margin-top:2mm">${escapeHtml(__("Invoices"))}: ${escapeHtml(r.total_invoices ?? 0)}</div>
	</body></html>`);
}

/** The Print button: the full shift report (the same as the web's), the short result if not ready. */
async function printFull() {
	for (let i = 0; i < 20 && !posStore.lastShiftReport; i++) await new Promise((r) => setTimeout(r, 250));
	if (!posStore.lastShiftReport) return print();
	const { printShiftReport } = await import("@/services/shiftReportPrint");
	await printShiftReport(posStore.lastShiftReport);
}

function close() {
	posStore.shiftCloseResult = null;
}

// The closing prints by itself on the cashier's printer when there is one that prints without the
// print window (the IP receipt printer, or the Windows printer chosen for this computer).
onMounted(() => {
	// The full shift report prints instead when the branch asks for it.
	if (result.value?.full_report) return;
	if ((canPrintToNetwork() && cachedReceiptPrinter()) || getWindowsReceiptPrinter()) print();
});
</script>
