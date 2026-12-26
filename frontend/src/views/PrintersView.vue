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

					<!-- This device: network printers only, the print window never opens (owner / admin). -->
					<section v-if="canTest" class="rounded-xl border border-border bg-card p-4" data-testid="network-only-card">
						<label class="flex items-start gap-3">
							<input v-model="onlyNetwork" type="checkbox" class="mt-1 h-5 w-5" :disabled="!canOwner" data-testid="network-only" @change="saveNetworkOnly" />
							<span>
								<b class="block">{{ __("Print to the network printer only (no print window)") }}</b>
								<span class="text-sm text-muted-foreground">
									{{ __("On this device only. Receipts, kitchen tickets and reports go to the network printers; if a printer does not answer, the paper waits and prints by itself when it is back.") }}
								</span>
								<span v-if="!canOwner" class="mt-1 block text-xs text-amber-700">{{ __("Only the owner or the admin changes this.") }}</span>
								<span v-if="waiting" class="mt-1 block text-xs text-red-700">{{ __("{0} paper(s) waiting for the printer", [waiting]) }}</span>
							</span>
						</label>
					</section>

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

					<section class="rounded-xl border border-dashed border-border bg-card p-3 text-sm">
						<label class="flex items-center gap-2 font-semibold">
							<input v-model="localOnly" type="checkbox" :disabled="!canEdit" />
							📌 {{ __("Save on this device only") }}
						</label>
						<p class="mt-1 text-xs text-muted-foreground">
							{{ offline ? __("The server can't be reached now: what you type is saved on this computer and used for printing right away.") : __("Use it if the printers don't come from the server, or this computer needs its own. Otherwise the printers are set for the whole branch from the web (Branches → Kitchen and printers).") }}
						</p>
						<button v-if="hasOverrides" class="mt-2 rounded-lg border border-border px-3 py-1 text-xs" @click="clearLocal">
							↺ {{ __("Stop using this device's printers") }}
						</button>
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
							<span v-if="overrideFor(row)?.ip" class="ms-auto rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-800">📌 {{ __("This device") }}</span>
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
import {
	cachedReceiptPrinter,
	canPrintToNetwork,
	getPrinterOverrides,
	networkOnly,
	printToNetwork,
	setNetworkOnly,
	waitingPrints,
	refreshReceiptPrinter,
	setPrinterOverrides,
} from "@/services/networkPrinter";
import { useAuthStore } from "@/stores/authStore";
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
	label?: string;
	ip: string;
	port: number;
	paper_width: string;
}

interface PrinterSettings {
	can_edit: boolean;
	/** This very device has its own receipt printer (Other settings > Printers). */
	device_printer?: number;
	receipt: PrinterInfo;
	stations: PrinterInfo[];
}

const posStore = usePosStore();
const loading = ref(true);
const saving = ref(false);
const testing = ref("");
const canEdit = ref(false);
const onlyNetwork = ref(networkOnly());
const canOwner = ref(false);
const waiting = ref(waitingPrints());
setInterval(() => (waiting.value = waitingPrints()), 5000);
function saveNetworkOnly() {
	setNetworkOnly(onlyNetwork.value);
	showSuccess(onlyNetwork.value ? __("This device prints to the network printer only") : __("The print window may open again on this device"));
}
onMounted(async () => {
	const { getCurrentRole } = await import("@/services/userRights").catch(() => ({ getCurrentRole: () => "" }) as never);
	canOwner.value = getCurrentRole?.() === "Administrator";
	try {
		canOwner.value = Boolean(await call<boolean>("xpos.api.auth.is_system_manager")) || canOwner.value;
	} catch {
		/* keep what this computer knows */
	}
});
const rows = ref<PrinterRow[]>([]);
const canTest = computed(() => canPrintToNetwork());
// "This device only": printers typed here are used by this computer before the server's —
// for when the settings can't come from the server (or this computer needs its own).
const localOnly = ref(false);
const offline = ref(false);
const hasOverrides = ref(false);
const CAN_EDIT_KEY = "xpos_printers_can_edit";
function refreshOverrideFlag() {
	const o = getPrinterOverrides();
	hasOverrides.value = !!o.receipt?.ip || Object.keys(o.stations || {}).length > 0;
}
function overrideFor(row: PrinterRow) {
	const o = getPrinterOverrides();
	return row.key === "receipt" ? o.receipt : o.stations?.[row.name || ""];
}
function saveLocally() {
	const [receipt, ...stations] = rows.value;
	const pick = (r: PrinterRow) => ({ ip: r.ip, port: r.port, paper_width: r.paper_width });
	setPrinterOverrides({
		receipt: receipt?.ip ? pick(receipt) : null,
		stations: Object.fromEntries(stations.filter((r) => r.ip && r.name).map((r) => [r.name!, pick(r)])),
	});
	refreshOverrideFlag();
	showSuccess(__("Saved on this device"));
}
function clearLocal() {
	setPrinterOverrides(null);
	refreshOverrideFlag();
	showSuccess(__("This device uses the printers from the server again"));
	void load();
}

function apply(data: PrinterSettings) {
	canEdit.value = !!data.can_edit;
	try {
		localStorage.setItem(CAN_EDIT_KEY, data.can_edit ? "1" : "0");
	} catch {
		/* storage blocked */
	}
	rows.value = [
		{ key: "receipt", title: data.device_printer ? __("Receipt printer (this device)") : __("Receipt printer (cashier)"), ...data.receipt },
		...data.stations.map((s) => ({
			key: `station:${s.name}`,
			name: s.name,
			title: __("Kitchen printer: {0}", [s.label || s.name || ""]),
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
	refreshOverrideFlag();
	try {
		apply(await call<PrinterSettings>("xpos.api.restaurant.get_printer_settings", { pos_profile: profile }));
		offline.value = false;
	} catch (err) {
		// The server can't be reached: show what this device knows, to set the printers here.
		offline.value = true;
		localOnly.value = true;
		const cachedStations = (() => {
			try {
				return JSON.parse(localStorage.getItem("xpos_kot_stations") || "[]") as Record<string, any>[];
			} catch {
				return [];
			}
		})();
		const r = cachedReceiptPrinter();
		apply({
			can_edit: localStorage.getItem(CAN_EDIT_KEY) === "1" || useAuthStore().isSystemManager,
			receipt: { ip: r?.ip || "", port: r?.port || 9100, paper_width: r?.paper_width || "80mm" },
			stations: cachedStations.map((s) => ({ name: s.name, label: s.label, ip: s.printer_ip || "", port: s.printer_port || 9100, paper_width: s.paper_width || "80mm" })),
		});
		showError(err instanceof Error ? err.message : __("Could not load the printers."));
	} finally {
		// What this device already uses on top of the server's.
		for (const row of rows.value) {
			const own = overrideFor(row);
			if (own?.ip) Object.assign(row, { ip: own.ip, port: own.port || 9100, paper_width: own.paper_width || row.paper_width });
		}
		loading.value = false;
	}
}

async function save() {
	const profile = posStore.posProfile?.name;
	if (!profile) return;
	if (localOnly.value) {
		saveLocally();
		return;
	}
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
		await Promise.allSettled([refreshReceiptPrinter(profile), refreshStationCache(profile)]);
		showSuccess(__("Printers saved"));
	} catch (err) {
		const msg = err instanceof Error ? err.message : "";
		if (!navigator.onLine || /network|fetch|timeout|offline/i.test(msg)) {
			// No server now: keep them on this device so printing works.
			saveLocally();
		} else {
			showError(msg || __("Could not save the printers."));
		}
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
