<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground antialiased">
		<header
			class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-3 py-2 sm:px-5"
		>
			<button
				v-if="authStore.isKitchenUser"
				class="flex items-center gap-2 rounded-lg px-2 py-1 text-sm font-medium text-muted-foreground hover:bg-muted"
				data-testid="kds-sign-out"
				@click="signOut"
			>
				<LogOut class="h-4 w-4 rtl:rotate-180" />
				{{ __("Sign Out") }}
			</button>
			<router-link
				v-else
				to="/pos"
				class="flex items-center gap-2 rounded-lg px-2 py-1 text-sm font-medium text-muted-foreground hover:bg-muted no-underline"
			>
				<ArrowLeft class="h-4 w-4 rtl:rotate-180" />
				{{ __("POS") }}
			</router-link>
			<div class="flex items-center gap-2 text-lg font-extrabold tracking-tight">
				<ChefHat class="h-6 w-6 text-orange-500" />
				{{ __("Kitchen") }}
			</div>

			<span
				v-if="locked"
				class="ms-2 rounded-lg bg-orange-100 px-3 py-1 text-sm font-bold text-orange-800 dark:bg-orange-900/30 dark:text-orange-200"
				data-testid="kds-locked"
				>🍳 {{ locked.label }}{{ locked.branch ? ` — ${locked.branch}` : "" }}</span
			>
			<select
				v-if="!locked && branches.length > 1"
				v-model="kitchenBranch"
				class="ms-2 rounded-lg border border-border bg-background px-3 py-1.5 text-sm"
				:title="__('Branch')"
				data-testid="kds-branch"
			>
				<option value="">🏪 {{ __("All branches") }}</option>
				<option v-for="b in branches" :key="b" :value="b">🏪 {{ b }}</option>
			</select>

			<select
				v-if="!locked"
				v-model="station"
				class="ms-2 rounded-lg border border-border bg-background px-3 py-1.5 text-sm"
				:title="__('Kitchen Station')"
				data-testid="kds-station"
			>
				<option value="">{{ __("All stations") }}</option>
				<option v-for="s in stations" :key="s.name" :value="s.name">{{ s.label || s.name }}</option>
			</select>

			<div class="ms-auto flex flex-wrap items-center gap-1.5">
				<router-link
					v-if="!locked && !lan"
					to="/packing"
					class="flex items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1.5 text-sm font-medium text-muted-foreground no-underline hover:bg-muted"
					>📦 {{ __("Packing") }}</router-link
				>
				<span
					v-if="!online"
					class="flex items-center gap-1 rounded-full bg-red-100 px-2.5 py-1 text-xs font-semibold text-red-700 dark:bg-red-900/30 dark:text-red-300"
				>
					<WifiOff class="h-3.5 w-3.5" /> {{ __("Offline") }}
				</span>
				<button
					:class="toggleClass(autoPrint)"
					:title="autoPrintHint"
					@click="autoPrint = !autoPrint"
				>
					<Printer class="h-4 w-4" /> {{ __("Auto print") }}
				</button>
				<button :class="toggleClass(sound)" @click="toggleSound">
					<Volume2 v-if="sound" class="h-4 w-4" />
					<VolumeX v-else class="h-4 w-4" />
				</button>
				<button :class="toggleClass(showServed)" @click="showServed = !showServed">
					<History class="h-4 w-4" /> {{ __("Served") }}
				</button>
				<button :class="toggleClass(false)" :title="__('Refresh')" @click="load(true)">
					<RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
				</button>
				<button :class="toggleClass(false)" :title="__('Full screen')" @click="toggleFullScreen">
					<Maximize class="h-4 w-4" />
				</button>
				<span class="ms-1 font-mono text-lg font-bold tabular-nums">{{ clock }}</span>
			</div>
		</header>

		<div
			v-if="error"
			class="bg-red-50 px-4 py-2 text-sm text-red-700 dark:bg-red-900/20 dark:text-red-300"
		>
			{{ error }}
		</div>

		<main
			class="grid min-h-0 flex-1 gap-3 overflow-hidden p-3"
			:class="showServed ? 'grid-cols-4' : 'grid-cols-3'"
		>
			<section
				v-for="column in columns"
				:key="column.status"
				class="flex min-h-0 flex-col rounded-xl border border-border bg-card"
				:data-testid="`kds-col-${column.status}`"
			>
				<div class="flex items-center justify-between border-b border-border px-3 py-2">
					<span class="flex items-center gap-2 font-bold">
						<span class="h-2.5 w-2.5 rounded-full" :class="column.dot" />
						{{ __(column.label) }}
					</span>
					<span class="rounded-full bg-muted px-2 py-0.5 text-xs font-semibold">{{
						column.tickets.length
					}}</span>
				</div>
				<div class="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
					<p v-if="!column.tickets.length" class="py-8 text-center text-sm text-muted-foreground">
						{{ __("No tickets") }}
					</p>
					<article
						v-for="ticket in column.tickets"
						:key="ticket.name"
						class="overflow-hidden rounded-lg border-2 bg-background shadow-sm"
						:class="cardBorder(ticket)"
						data-testid="kds-ticket"
					>
						<div class="flex items-start justify-between gap-2 px-3 pt-2">
							<div>
								<div class="text-2xl font-black leading-none">
									#{{ orderNumber(ticket).big }}
									<span v-if="orderNumber(ticket).small" class="text-xs font-normal text-muted-foreground" dir="ltr">{{ orderNumber(ticket).small }}</span>
								</div>
								<div class="mt-1 flex flex-wrap gap-1 text-xs">
									<span
										v-if="ticket.order_type"
										class="rounded bg-muted px-1.5 py-0.5 font-semibold"
										>{{ __(ticket.order_type) }}</span
									>
									<span
										v-if="ticket.table_no"
										class="rounded bg-blue-100 px-1.5 py-0.5 font-semibold text-blue-700 dark:bg-blue-900/30 dark:text-blue-300"
										>{{ __("Table") }} {{ ticket.table_no }}</span
									>
									<span
										v-if="ticket.source && ticket.source !== 'POS'"
										class="rounded bg-green-100 px-1.5 py-0.5 font-semibold text-green-700 dark:bg-green-900/30 dark:text-green-300"
										>{{ __(ticket.source) }}</span
									>
									<span
										v-if="!station && !locked"
										class="rounded bg-orange-100 px-1.5 py-0.5 font-semibold text-orange-700 dark:bg-orange-900/30 dark:text-orange-300"
										>{{ ticket.station_label || ticket.kitchen_station }}</span
									>
								</div>
							</div>
							<div class="text-end">
								<div
									class="font-mono text-lg font-bold tabular-nums"
									:class="ageClass(ticket)"
								>
									{{ age(ticket) }}
								</div>
								<div
									v-if="ticket.customer_name"
									class="max-w-[10rem] truncate text-xs text-muted-foreground"
									dir="auto"
								>
									{{ ticket.customer_name }}
								</div>
							</div>
						</div>

						<div
							v-if="ticket.is_cancellation"
							class="mx-3 mt-2 rounded bg-red-600 px-2 py-0.5 text-center text-sm font-bold text-white"
						>
							{{ __("CANCELLATION") }}
						</div>

						<ul class="mt-2 divide-y divide-border border-t border-border">
							<li
								v-for="(row, idx) in ticket.items"
								:key="idx"
								class="flex gap-2 px-3 py-1.5"
								:class="{ 'bg-red-50 dark:bg-red-900/20': row.qty < 0 }"
							>
								<span
									class="min-w-[2.25rem] text-lg font-black tabular-nums"
									:class="{ 'text-red-600': row.qty < 0 }"
								>
									{{ row.qty < 0 ? "−" : "" }}{{ formatQty(row.qty) }}
								</span>
								<div class="min-w-0 flex-1">
									<div
										class="text-base font-bold"
										:class="{ 'line-through': row.qty < 0 }"
										dir="auto"
									>
										{{ row.item_name }}
									</div>
									<div
										v-if="row.notes"
										class="text-sm font-semibold text-amber-700 dark:text-amber-300"
										dir="auto"
									>
										» {{ row.notes }}
									</div>
								</div>
							</li>
						</ul>
						<div
							v-if="ticket.notes"
							class="mx-3 my-2 rounded border border-amber-300 bg-amber-50 px-2 py-1 text-sm dark:border-amber-700 dark:bg-amber-900/20"
							dir="auto"
						>
							{{ ticket.notes }}
						</div>

						<div class="flex gap-1.5 border-t border-border p-2">
							<button
								v-if="previousStatus(ticket.status)"
								class="rounded-md border border-border px-2.5 py-2 text-muted-foreground hover:bg-muted"
								:title="__('Undo')"
								:disabled="busy.has(ticket.name)"
								@click="move(ticket, previousStatus(ticket.status)!)"
							>
								<Undo2 class="h-4 w-4" />
							</button>
							<button
								class="rounded-md border border-border px-2.5 py-2 text-muted-foreground hover:bg-muted"
								:title="__('Reprint')"
								@click="printKitchenTickets([ticket])"
							>
								<Printer class="h-4 w-4" />
							</button>
							<button
								v-if="nextStatus(ticket.status)"
								class="flex-1 rounded-md px-3 py-2 text-base font-bold text-white shadow-sm disabled:opacity-60"
								:class="actionClass(ticket.status)"
								:disabled="busy.has(ticket.name)"
								data-testid="kds-advance"
								@click="move(ticket, nextStatus(ticket.status)!)"
							>
								{{ __(actionLabel(ticket)) }}
							</button>
						</div>
					</article>
				</div>
			</section>
		</main>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
	ArrowLeft,
	ChefHat,
	History,
	Maximize,
	Printer,
	RefreshCw,
	Undo2,
	Volume2,
	VolumeX,
	WifiOff,
} from "lucide-vue-next";
import { call, isNetworkError, showError } from "@/services/api";
import { useAuthStore } from "@/stores/authStore";
import { useRouter } from "vue-router";
import { LogOut } from "lucide-vue-next";

const authStore = useAuthStore();
const kdsRouter = useRouter();

async function signOut() {
	await authStore.logout();
	kdsRouter.push({ name: "login" });
}
import { __ } from "@/lib/translate";
import { printKitchenTickets, type KitchenStatus, type KitchenTicket } from "@/services/kitchen";
import { deviceRole, isScreenDevice, orderNumber, startScreenUploads } from "@/services/lanScreens";

/** A computer made a kitchen screen: its tickets come from the cashiers on the shop network. */
const lan = isScreenDevice();
let offChanged: (() => void) | null = null;

async function loadLan() {
	const role = deviceRole();
	locked.value = { station: role.station || "", label: role.label || __("Kitchen"), branch: role.branch };
	const rows = ((await window.electronAPI!.screen!.list()) || []) as unknown as KitchenTicket[];
	const hourAgo = Date.now() - 3600_000;
	const list = rows
		.map((t) => ({ ...t, name: String((t as unknown as { id: string }).id), print_mode: "None" as const, copies: 1, printed: 1 }))
		.filter((t) => t.status !== "Served" || (showServed.value && parseTime((t as { served_at?: string | null }).served_at) > hourAgo));
	if (knownNames && list.some((t) => !knownNames!.has(t.name) && t.status === "New")) beep();
	knownNames = new Set(list.map((t) => t.name));
	tickets.value = list;
	clockOffset = 0;
	online.value = navigator.onLine;
}

interface Station {
	name: string;
	label?: string;
	print_mode: string;
	copies: number;
}

const POLL_MS = 5000;
const PREFS_KEY = "xpos_kds_prefs";
const PRINTED_KEY = "xpos_kds_printed";

const prefs = (() => {
	try {
		return JSON.parse(localStorage.getItem(PREFS_KEY) || "{}");
	} catch {
		return {};
	}
})();

const stations = ref<Station[]>([]);
const station = ref<string>(prefs.station || "");
const branches = ref<string[]>([]);
const kitchenBranch = ref<string>(prefs.branch || "");
const autoPrint = ref<boolean>(!!prefs.autoPrint);
const sound = ref<boolean>(prefs.sound !== false);
const showServed = ref<boolean>(!!prefs.showServed);
const tickets = ref<KitchenTicket[]>([]);
/** The section the owner put this person on: the screen shows only it. */
const locked = ref<{ station: string; label: string; branch?: string } | null>(null);
const loading = ref(false);
const error = ref("");
const online = ref(navigator.onLine);
const now = ref(Date.now());
const busy = reactive(new Set<string>());
let pollTimer: ReturnType<typeof setInterval> | null = null;
let clockTimer: ReturnType<typeof setInterval> | null = null;
let knownNames: Set<string> | null = null;
/** Device clock minus server clock: ticket times are server times. */
let clockOffset = 0;

watch([station, kitchenBranch, autoPrint, sound, showServed], () => {
	localStorage.setItem(
		PREFS_KEY,
		JSON.stringify({
			station: station.value,
			branch: kitchenBranch.value,
			autoPrint: autoPrint.value,
			sound: sound.value,
			showServed: showServed.value,
		}),
	);
});
watch([station, kitchenBranch, showServed], () => {
	knownNames = null;
	void load(true);
});
// Another branch has other sections: reload them.
watch(kitchenBranch, () => void loadStations());

const autoPrintHint = computed(() =>
	__("Print new tickets of 'Print Station' stations on this device's printer"),
);

const clock = computed(() =>
	new Date(now.value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
);

const COLUMN_DEFS: { status: KitchenStatus; label: string; dot: string }[] = [
	{ status: "New", label: "New", dot: "bg-blue-500" },
	{ status: "Preparing", label: "Preparing", dot: "bg-amber-500" },
	{ status: "Ready", label: "Ready", dot: "bg-green-500" },
	{ status: "Served", label: "Served", dot: "bg-gray-400" },
];

const columns = computed(() =>
	COLUMN_DEFS.filter((c) => c.status !== "Served" || showServed.value).map((c) => ({
		...c,
		tickets: tickets.value.filter((t) => t.status === c.status),
	})),
);

const FLOW: KitchenStatus[] = ["New", "Preparing", "Ready", "Served"];
function nextStatus(status: KitchenStatus): KitchenStatus | null {
	const i = FLOW.indexOf(status);
	return i >= 0 && i < FLOW.length - 1 ? FLOW[i + 1] : null;
}
function previousStatus(status: KitchenStatus): KitchenStatus | null {
	const i = FLOW.indexOf(status);
	return i > 0 ? FLOW[i - 1] : null;
}
function actionLabel(ticket: KitchenTicket): string {
	if (ticket.is_cancellation && ticket.status === "New") return "Acknowledge";
	return { New: "Start", Preparing: "Ready", Ready: "Served" }[ticket.status as "New"] || "";
}
function actionClass(status: KitchenStatus): string {
	return (
		{
			New: "bg-blue-600 hover:bg-blue-700",
			Preparing: "bg-green-600 hover:bg-green-700",
			Ready: "bg-gray-700 hover:bg-gray-800",
		}[status as "New"] || "bg-gray-600"
	);
}

function parseTime(value: string | null | undefined): number {
	if (!value) return Date.now();
	const t = new Date(value.includes("T") ? value : value.replace(" ", "T")).getTime();
	return Number.isNaN(t) ? Date.now() : t;
}
function minutesOld(ticket: KitchenTicket): number {
	return Math.max(0, (now.value - clockOffset - parseTime(ticket.creation)) / 60000);
}
function age(ticket: KitchenTicket): string {
	const total = Math.floor(minutesOld(ticket) * 60);
	const m = Math.floor(total / 60);
	const s = total % 60;
	return `${m}:${String(s).padStart(2, "0")}`;
}
function ageClass(ticket: KitchenTicket): string {
	if (ticket.status === "Ready" || ticket.status === "Served") return "text-muted-foreground";
	const m = minutesOld(ticket);
	if (m >= 20) return "text-red-600";
	if (m >= 10) return "text-amber-600";
	return "text-green-600";
}
function cardBorder(ticket: KitchenTicket): string {
	if (ticket.is_cancellation) return "border-red-500";
	if (ticket.status === "Ready") return "border-green-400";
	if (ticket.status === "Served") return "border-border opacity-70";
	const m = minutesOld(ticket);
	if (m >= 20) return "border-red-400";
	if (m >= 10) return "border-amber-400";
	return "border-border";
}
function formatQty(qty: number): string {
	const abs = Math.abs(qty);
	return Number.isInteger(abs) ? String(abs) : abs.toFixed(2).replace(/\.?0+$/, "");
}
function toggleClass(active: boolean): string {
	return [
		"flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-sm font-medium",
		active
			? "border-orange-300 bg-orange-50 text-orange-700 dark:border-orange-700 dark:bg-orange-900/20 dark:text-orange-300"
			: "border-border bg-background text-muted-foreground hover:bg-muted",
	].join(" ");
}

// ------------------------------------------------------------ sound

let audioCtx: AudioContext | null = null;
function beep() {
	if (!sound.value) return;
	try {
		audioCtx = audioCtx || new AudioContext();
		const ctx = audioCtx;
		[0, 0.18].forEach((offset) => {
			const osc = ctx.createOscillator();
			const gain = ctx.createGain();
			osc.frequency.value = 880;
			gain.gain.setValueAtTime(0.25, ctx.currentTime + offset);
			gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + offset + 0.15);
			osc.connect(gain).connect(ctx.destination);
			osc.start(ctx.currentTime + offset);
			osc.stop(ctx.currentTime + offset + 0.16);
		});
	} catch {
		/* audio not allowed until the user interacts with the page */
	}
}
function toggleSound() {
	sound.value = !sound.value;
	if (sound.value) beep();
}

// ------------------------------------------------------------ auto print

function printedLocally(): Set<string> {
	try {
		return new Set(JSON.parse(localStorage.getItem(PRINTED_KEY) || "[]"));
	} catch {
		return new Set();
	}
}
function rememberPrinted(names: string[]) {
	const list = [...printedLocally(), ...names].slice(-500);
	localStorage.setItem(PRINTED_KEY, JSON.stringify(list));
}

async function autoPrintNew(list: KitchenTicket[]) {
	if (!autoPrint.value) return;
	const done = printedLocally();
	const pending = list.filter(
		(t) => t.status === "New" && t.print_mode === "Print Station" && !t.printed && !done.has(t.name),
	);
	if (!pending.length) return;
	rememberPrinted(pending.map((t) => t.name));
	printKitchenTickets(pending);
	try {
		await call("xpos.api.kitchen.mark_printed", { names: JSON.stringify(pending.map((t) => t.name)) });
	} catch {
		/* the local record still prevents a second print on this device */
	}
}

// ------------------------------------------------------------ data

async function loadStations() {
	try {
		// The sections of the chosen branch (a section the branch doesn't have isn't offered).
		stations.value =
			(await call<Station[]>("xpos.api.kitchen.get_kitchen_stations", { branch: kitchenBranch.value || null })) || [];
		try {
			branches.value = (await call<string[]>("xpos.api.kitchen.get_kitchen_branches")) || [];
		} catch {
			branches.value = [];
		}
		if (kitchenBranch.value && !branches.value.includes(kitchenBranch.value)) kitchenBranch.value = "";
		if (station.value && !stations.value.some((s) => s.name === station.value)) station.value = "";
	} catch (e) {
		if (!isNetworkError(e)) error.value = String((e as Error)?.message || e);
	}
}

async function load(manual = false) {
	if (loading.value && !manual) return;
	loading.value = true;
	if (lan) {
		try {
			await loadLan();
			error.value = "";
		} catch (e) {
			error.value = String((e as Error)?.message || e);
		} finally {
			loading.value = false;
		}
		return;
	}
	try {
		const board = await call<{
			server_time: string;
			tickets: KitchenTicket[];
			locked?: { station: string; label: string; branch?: string } | null;
			packing_branch?: string | null;
		}>(
			"xpos.api.kitchen.get_kitchen_board",
			{
				station: station.value || null,
				branch: kitchenBranch.value || null,
				include_served: showServed.value ? 1 : 0,
			},
		);
		const list = board?.tickets || [];
		locked.value = board?.locked || null;
		// Put on the packing screen only: that screen is theirs.
		if (board?.packing_branch && !board.locked && authStore.isKitchenUser) {
			void kdsRouter.replace({ name: "packing" });
			return;
		}
		if (board?.server_time) clockOffset = Date.now() - parseTime(board.server_time);
		const names = new Set(list.map((t) => t.name));
		if (knownNames && list.some((t) => !knownNames!.has(t.name) && t.status === "New")) beep();
		knownNames = names;
		tickets.value = list;
		error.value = "";
		online.value = true;
		await autoPrintNew(list);
	} catch (e) {
		if (isNetworkError(e)) online.value = false;
		else error.value = String((e as Error)?.message || e);
	} finally {
		loading.value = false;
	}
}

async function move(ticket: KitchenTicket, status: KitchenStatus) {
	if (busy.has(ticket.name)) return;
	busy.add(ticket.name);
	const previous = ticket.status;
	ticket.status = status;
	if (lan) {
		try {
			await window.electronAPI!.screen!.setStatus([ticket.name], status);
			await loadLan();
		} catch (e) {
			ticket.status = previous;
			showError(String((e as Error)?.message || e));
		} finally {
			busy.delete(ticket.name);
		}
		return;
	}
	try {
		const updated = await call<KitchenTicket>("xpos.api.kitchen.set_kitchen_order_status", {
			name: ticket.name,
			status,
		});
		Object.assign(ticket, updated);
		if (status === "Served" && !showServed.value) {
			tickets.value = tickets.value.filter((t) => t.name !== ticket.name);
		}
	} catch (e) {
		ticket.status = previous;
		showError(__("Could not update the ticket: {0}", [String((e as Error)?.message || e)]));
	} finally {
		busy.delete(ticket.name);
	}
}

function toggleFullScreen() {
	if (document.fullscreenElement) void document.exitFullscreen();
	else void document.documentElement.requestFullscreen?.();
}

const onOnline = () => {
	online.value = true;
	void load(true);
};
const onOffline = () => (online.value = false);

onMounted(async () => {
	window.addEventListener("online", onOnline);
	window.addEventListener("offline", onOffline);
	if (lan) {
		offChanged = window.electronAPI!.screen!.onChanged(() => void load(true));
		startScreenUploads();
	} else await loadStations();
	await load(true);
	pollTimer = setInterval(() => void load(), POLL_MS);
	clockTimer = setInterval(() => (now.value = Date.now()), 1000);
});

onBeforeUnmount(() => {
	window.removeEventListener("online", onOnline);
	window.removeEventListener("offline", onOffline);
	if (pollTimer) clearInterval(pollTimer);
	if (clockTimer) clearInterval(clockTimer);
	offChanged?.();
});
</script>
