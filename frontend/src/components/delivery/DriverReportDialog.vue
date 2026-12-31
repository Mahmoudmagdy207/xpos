<template>
	<Dialog :open="open" @update:open="(val: boolean) => !val && emit('close')">
		<DialogScrollContent class="max-w-3xl p-0 gap-0 overflow-hidden" data-testid="driver-report-dialog">
			<DialogHeader class="px-5 pt-5 pb-3 border-b border-border">
				<DialogTitle class="flex items-center gap-2">
					<Bike class="h-5 w-5 text-primary" />
					{{ __("Drivers report") }}
				</DialogTitle>
				<DialogDescription>{{ __("Orders, money and timing per driver.") }}</DialogDescription>
			</DialogHeader>

			<div class="p-4 space-y-3">
				<div class="flex flex-wrap items-end gap-2 text-sm">
					<label class="flex flex-col gap-1">{{ __("From") }}<input v-model="fromDate" type="date" class="field" /></label>
					<label class="flex flex-col gap-1">{{ __("To") }}<input v-model="toDate" type="date" class="field" /></label>
					<label v-if="embedded && branches.length > 1" class="flex flex-col gap-1">{{ __("Branch") }}
						<select v-model="branch" class="field">
							<option value="">{{ __("All branches") }}</option>
							<option v-for="b in branches" :key="b" :value="b">{{ b }}</option>
						</select>
					</label>
					<Button size="sm" :disabled="loading" @click="load">
						<Loader2 v-if="loading" class="h-4 w-4 animate-spin" />{{ __("Show") }}
					</Button>
				</div>

				<p v-if="!loading && report && !report.drivers.length" class="text-sm text-muted-foreground">
					{{ __("No delivery orders in this period.") }}
				</p>

				<template v-if="report && report.drivers.length">
					<div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
						<div class="tile"><span>{{ __("Orders") }}</span><b>{{ report.totals.orders }}</b></div>
						<div class="tile"><span>{{ __("Total") }}</span><b>{{ money(report.totals.total) }}</b></div>
						<div class="tile"><span>{{ __("Still with drivers") }}</span><b :class="report.totals.out_amount ? 'text-destructive' : ''">{{ money(report.totals.out_amount) }}</b></div>
						<div class="tile"><span>{{ __("Fees kept by drivers") }}</span><b>{{ money(report.totals.driver_fees) }}</b></div>
					</div>

					<div class="overflow-x-auto rounded-xl border border-border">
						<table class="w-full text-sm">
							<thead class="bg-muted/60 text-xs text-muted-foreground">
								<tr>
									<th class="p-2 text-start">{{ __("Driver") }}</th>
									<th class="p-2">{{ __("Orders") }}</th>
									<th class="p-2">{{ __("Total") }}</th>
									<th v-for="m in methods" :key="m" class="p-2">{{ __(m) }}</th>
									<th class="p-2">{{ __("Still out") }}</th>
									<th class="p-2">{{ __("Fees kept") }}</th>
									<th class="p-2">{{ __("Avg. time") }}</th>
									<th class="p-2">{{ __("Returned") }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="d in report.drivers" :key="d.driver" class="border-t border-border text-center">
									<td class="p-2 text-start">
										<b>{{ d.driver_name }}</b>
										<span class="ms-1 text-[11px] text-muted-foreground">{{ d.driver_type === "External" ? __("External") : __("Shop driver") }}</span>
										<span v-if="embedded && d.branch" class="ms-1 text-[11px] text-primary">🏪 {{ d.branch }}</span>
									</td>
									<td class="p-2">{{ d.orders }}</td>
									<td class="p-2 font-semibold">{{ money(d.total) }}</td>
									<td v-for="m in methods" :key="m" class="p-2">{{ d.by_method[m] ? money(d.by_method[m]) : "—" }}</td>
									<td class="p-2" :class="d.out_count ? 'text-destructive font-semibold' : ''">
										{{ d.out_count ? `${d.out_count} · ${money(d.out_amount)}` : "—" }}
									</td>
									<td class="p-2">{{ d.driver_fees ? money(d.driver_fees) : "—" }}</td>
									<td class="p-2">{{ d.avg_minutes != null ? `${d.avg_minutes} ${__("min")}` : "—" }}</td>
									<td class="p-2" :class="d.returned ? 'text-red-600 font-semibold' : ''">{{ d.returned || "—" }}</td>
								</tr>
							</tbody>
						</table>
					</div>
				</template>
			</div>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Bike, Loader2 } from "lucide-vue-next";
import { Dialog, DialogDescription, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { call, showError } from "@/services/api";
import { isEmbedded } from "@/services/embed";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { usePosStore } from "@/stores/posStore";
import __ from "@/lib/translate";

interface DriverRow {
	driver: string;
	driver_name: string;
	driver_type: string;
	branch?: string;
	orders: number;
	total: number;
	by_method: Record<string, number>;
	out_count: number;
	out_amount: number;
	driver_fees: number;
	avg_minutes: number | null;
	returned?: number;
}
interface Report {
	drivers: DriverRow[];
	totals: { orders: number; total: number; out_amount: number; driver_fees: number; by_method: Record<string, number> };
}

const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ (e: "close"): void }>();
const posStore = usePosStore();

const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const fromDate = ref(today);
const toDate = ref(today);
const loading = ref(false);
// In the restaurant screens (web) the report covers branches; in the POS it is this till's.
const embedded = isEmbedded();
const branches = ref<string[]>([]);
const branch = ref("");
const report = ref<Report | null>(null);
const money = (v: number) => formatWithGivenSymbol(posStore.invoiceCurrency, Number(v || 0));
const methods = computed(() => Object.keys(report.value?.totals.by_method || {}));

async function loadBranches() {
	if (!embedded || branches.value.length) return;
	try {
		branches.value = (await call<string[]>("xpos.api.staff.get_branches")) || [];
	} catch {
		branches.value = [];
	}
}

async function load() {
	void loadBranches();
	loading.value = true;
	try {
		report.value = await call<Report>("xpos.api.delivery.driver_report", {
			from_date: fromDate.value,
			to_date: toDate.value,
			pos_profile: embedded ? null : posStore.profileName,
			branch: embedded ? branch.value || null : null,
		});
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		loading.value = false;
	}
}

watch(
	() => props.open,
	(open) => open && load(),
	{ immediate: true },
);
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 5px 8px; }
.tile { display: flex; flex-direction: column; gap: 2px; border: 1px solid hsl(var(--border)); border-radius: 12px; padding: 8px 10px; font-size: 12px; color: hsl(var(--muted-foreground)); }
.tile b { font-size: 16px; color: hsl(var(--foreground)); }
</style>
