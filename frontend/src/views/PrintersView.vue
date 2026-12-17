<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground antialiased">
		<header class="flex flex-none items-center gap-2 border-b border-border bg-card px-3 py-2 sm:px-5">
			<router-link
				to="/pos"
				class="flex items-center gap-2 rounded-lg px-2 py-1 text-sm font-medium text-muted-foreground hover:bg-muted no-underline"
			>
				<ArrowLeft class="h-4 w-4 rtl:rotate-180" />
				{{ __("POS") }}
			</router-link>
			<div class="flex items-center gap-2 text-lg font-extrabold tracking-tight">
				<Printer class="h-6 w-6 text-primary" />
				{{ __("Printers") }}
			</div>
		</header>

		<main class="flex-1 overflow-y-auto p-3 sm:p-5">
			<div class="mx-auto flex max-w-2xl flex-col gap-4">
				<p v-if="loading" class="text-sm text-muted-foreground">{{ __("Loading...") }}</p>

				<template v-else>
					<p
						v-if="!canEdit"
						class="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-900/30 dark:text-amber-200"
					>
						{{ __("Only a manager can change the printers.") }}
					</p>
					<p
						v-if="!canTest"
						class="rounded-lg bg-muted px-3 py-2 text-sm text-muted-foreground"
						data-testid="printers-no-test"
					>
						{{ __("Test printing works in the Android app and the desktop app.") }}
					</p>

					<!-- This computer only: a Windows printer that prints without the dialog. -->
					<section v-if="windowsPrinters.length" class="rounded-xl border border-border bg-card p-4">
						<h2 class="mb-1 flex items-center gap-2 text-base font-bold">
							<Printer class="h-5 w-5 text-primary" /> {{ __("Windows printer (this computer)") }}
						</h2>
						<p class="mb-3 text-sm text-muted-foreground">
							{{ __("Used when no IP printer is set: receipts print straight to it, without the print window.") }}
						</p>
						<select v-model="windowsPrinter" class="w-full rounded-lg border border-border bg-background px-3 py-2" @change="saveWindowsPrinter">
							<option value="">{{ __("Ask every time") }}</option>
							<option v-for="p in windowsPrinters" :key="p.name" :value="p.name">
								{{ p.displayName }}{{ p.isDefault ? " ★" : "" }}
							</option>
						</select>
					</section>

					<section
						v-for="row in rows"
						:key="row.key"
						class="rounded-xl border border-border bg-card p-4"
						:data-testid="`printer-${row.key}`"
					>
						<div class="mb-3 flex items-center gap-2 font-semibold">
							<component :is="row.key === 'receipt' ? Receipt : ChefHat" class="h-5 w-5 text-muted-foreground" />
							{{ row.title }}
						</div>
						<div class="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_7rem_7rem]">
							<label class="flex flex-col gap-1 text-sm">
								<span class="text-muted-foreground">{{ __("Printer IP") }}</span>
								<input
									v-model.trim="row.ip"
									:disabled="!canEdit"
									inputmode="decimal"
									dir="ltr"
									placeholder="192.168.1.100"
									class="rounded-lg border border-border bg-background px-3 py-2"
								/>
							</label>
							<label class="flex flex-col gap-1 text-sm">
								<span class="text-muted-foreground">{{ __("Port") }}</span>
								<input
									v-model.number="row.port"
									:disabled="!canEdit"
									type="number"
									min="1"
									max="65535"
									dir="ltr"
									class="rounded-lg border border-border bg-background px-3 py-2"
								/>
							</label>
							<label class="flex flex-col gap-1 text-sm">
								<span class="text-muted-foreground">{{ __("Paper Width") }}</span>
								<select
									v-model="row.paper_width"
									:disabled="!canEdit"
									class="rounded-lg border border-border bg-background px-3 py-2"
								>
									<option value="80mm">80mm</option>
									<option value="58mm">58mm</option>
								</select>
							</label>
						</div>
						<div class="mt-3 flex justify-end">
							<button
								class="flex items-center gap-2 rounded-lg border border-border px-3 py-1.5 text-sm font-medium hover:bg-muted disabled:opacity-50"
								:disabled="!canTest || !row.ip || testing === row.key"
								:data-testid="`printer-test-${row.key}`"
								@click="testPrint(row)"
							>
								<Printer class="h-4 w-4" />
								{{ testing === row.key ? __("Printing...") : __("Test Print") }}
							</button>
						</div>
					</section>

					<p v-if="rows.length === 1" class="text-sm text-muted-foreground">
						{{ __("No kitchen stations yet.") }}
					</p>

					<div v-if="canEdit" class="flex justify-end">
						<button
							class="rounded-lg bg-primary px-5 py-2 font-semibold text-primary-foreground disabled:opacity-50"
							:disabled="saving"
							data-testid="printers-save"
							@click="save"
						>
							{{ saving ? __("Saving...") : __("Save") }}
						</button>
					</div>
				</template>
			</div>
		</main>
	</div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ArrowLeft, ChefHat, Printer, Receipt } from "lucide-vue-next";
import { call, showError, showSuccess } from "@/services/api";
import { __ } from "@/lib/translate";
import { usePosStore } from "@/stores/posStore";
import { canPrintToNetwork, printToNetwork, refreshReceiptPrinter } from "@/services/networkPrinter";
import { refreshStationCache } from "@/services/kitchen";
import { getWindowsReceiptPrinter, setWindowsReceiptPrinter } from "@/services/electronBridge";

const windowsPrinters = ref<{ name: string; displayName: string; isDefault: boolean }[]>([]);
const windowsPrinter = ref(getWindowsReceiptPrinter());
onMounted(async () => {
	try {
		windowsPrinters.value = (await window.electronAPI?.print?.listPrinters?.()) || [];
	} catch {
		windowsPrinters.value = [];
	}
});
function saveWindowsPrinter() {
	setWindowsReceiptPrinter(windowsPrinter.value);
	showSuccess(windowsPrinter.value ? __("Receipts print straight to {0}", [windowsPrinter.value]) : __("The print window will ask each time"));
}

interface PrinterRow {
	key: string;
	name?: string;
	title: string;
	ip: string;
	port: number;
	paper_width: string;
}

interface PrinterInfo {
	name?: string;
	ip: string;
	port: number;
	paper_width: string;
}

interface PrinterSettings {
	can_edit: boolean;
	receipt: PrinterInfo;
	stations: PrinterInfo[];
}

const posStore = usePosStore();
const loading = ref(true);
const saving = ref(false);
const testing = ref("");
const canEdit = ref(false);
const rows = ref<PrinterRow[]>([]);
const canTest = computed(() => canPrintToNetwork());

function apply(data: PrinterSettings) {
	canEdit.value = !!data.can_edit;
	rows.value = [
		{ key: "receipt", title: __("Receipt printer (cashier)"), ...data.receipt },
		...data.stations.map((s) => ({
			key: `station:${s.name}`,
			name: s.name,
			title: __("Kitchen printer: {0}", [s.name || ""]),
			ip: s.ip,
			port: s.port,
			paper_width: s.paper_width,
		})),
	];
}

async function load() {
	const profile = posStore.posProfile?.name;
	if (!profile) {
		loading.value = false;
		return;
	}
	try {
		apply(await call<PrinterSettings>("xpos.api.restaurant.get_printer_settings", { pos_profile: profile }));
	} catch (err) {
		showError(err instanceof Error ? err.message : __("Could not load the printers."));
	} finally {
		loading.value = false;
	}
}

async function save() {
	const profile = posStore.posProfile?.name;
	if (!profile) return;
	saving.value = true;
	try {
		const [receipt, ...stations] = rows.value;
		const pick = (r: PrinterRow) => ({ name: r.name, ip: r.ip, port: r.port, paper_width: r.paper_width });
		apply(
			await call<PrinterSettings>("xpos.api.restaurant.save_printer_settings", {
				pos_profile: profile,
				receipt: JSON.stringify(pick(receipt)),
				stations: JSON.stringify(stations.map(pick)),
			}),
		);
		// Use the new printers right away for receipts and kitchen tickets.
		await Promise.allSettled([refreshReceiptPrinter(profile), refreshStationCache()]);
		showSuccess(__("Printers saved"));
	} catch (err) {
		showError(err instanceof Error ? err.message : __("Could not save the printers."));
	} finally {
		saving.value = false;
	}
}

function testPage(row: PrinterRow): string {
	const now = new Date().toLocaleString();
	return `<!DOCTYPE html><html dir="rtl"><head><meta charset="utf-8"><style>
body{font-family:Arial,sans-serif;margin:0;padding:8px;text-align:center;color:#000}
h1{font-size:22px;margin:4px 0}p{font-size:16px;margin:4px 0}
</style></head><body>
<h1>${__("Test Print")}</h1>
<p>${row.title}</p>
<p dir="ltr">${row.ip}:${row.port} · ${row.paper_width}</p>
<p dir="ltr">${now}</p>
<p>✓ ${__("The printer works")}</p>
</body></html>`;
}

async function testPrint(row: PrinterRow) {
	testing.value = row.key;
	try {
		const ok = await printToNetwork(testPage(row), { ip: row.ip, port: row.port, paper_width: row.paper_width });
		if (ok) showSuccess(__("Test page sent to the printer"));
		else showError(__("Could not reach the printer at {0}. Check the IP and that it is on the same network.", [row.ip]));
	} finally {
		testing.value = "";
	}
}

onMounted(load);
</script>
