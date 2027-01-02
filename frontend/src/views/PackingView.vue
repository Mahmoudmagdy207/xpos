<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground antialiased" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-3 py-2 sm:px-5">
			<button
				v-if="authStore.isKitchenUser"
				class="rounded-lg px-2 py-1 text-sm font-medium text-muted-foreground hover:bg-muted"
				@click="signOut"
			>
				⎋ {{ __("Sign Out") }}
			</button>
			<router-link
				v-if="!lockedBranch && !lan"
				to="/kitchen"
				class="rounded-lg px-2 py-1 text-sm font-medium text-muted-foreground no-underline hover:bg-muted"
				>🍳 {{ __("Kitchen") }}</router-link
			>
			<div class="text-lg font-extrabold">📦 {{ __("Packing") }}</div>
			<span v-if="lockedBranch" class="rounded-lg bg-muted px-3 py-1 text-sm font-bold">🏪 {{ lockedBranch }}</span>
			<select v-else-if="branches.length > 1" v-model="branch" class="rounded-lg border border-border bg-background px-3 py-1.5 text-sm">
				<option value="">🏪 {{ __("All branches") }}</option>
				<option v-for="b in branches" :key="b" :value="b">🏪 {{ b }}</option>
			</select>
			<div class="ms-auto flex items-center gap-1.5">
				<span v-if="!online" class="rounded-full bg-red-100 px-2.5 py-1 text-xs font-semibold text-red-700">{{ __("Offline") }}</span>
				<button class="tgl" :class="{ on: sound }" @click="toggleSound">{{ sound ? "🔔" : "🔕" }}</button>
				<button class="tgl" :class="{ on: showServed }" @click="showServed = !showServed">↩ {{ __("Handed over") }}</button>
				<button class="tgl" @click="load(true)">⟳</button>
				<span class="ms-1 font-mono text-lg font-bold tabular-nums">{{ clock }}</span>
			</div>
		</header>

		<div v-if="error" class="bg-red-50 px-4 py-2 text-sm text-red-700">{{ error }}</div>

		<main class="grid min-h-0 flex-1 gap-3 overflow-hidden p-3" :class="showServed ? 'grid-cols-3' : 'grid-cols-2'">
			<section v-for="col in columns" :key="col.id" class="flex min-h-0 flex-col rounded-xl border border-border bg-card" :data-testid="`pack-col-${col.id}`">
				<div class="flex items-center justify-between border-b border-border px-3 py-2">
					<span class="flex items-center gap-2 font-bold"><span class="h-2.5 w-2.5 rounded-full" :class="col.dot" /> {{ __(col.label) }}</span>
					<span class="rounded-full bg-muted px-2 py-0.5 text-xs font-semibold">{{ col.orders.length }}</span>
				</div>
				<div class="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
					<p v-if="!col.orders.length" class="py-8 text-center text-sm text-muted-foreground">{{ __("No orders") }}</p>
					<article
						v-for="o in col.orders"
						:key="o.key"
						class="overflow-hidden rounded-lg border-2 bg-background shadow-sm"
						:class="o.served ? 'border-border opacity-70' : o.ready ? 'border-green-500' : 'border-border'"
						data-testid="pack-order"
					>
						<div class="flex items-start justify-between gap-2 px-3 pt-2">
							<div>
								<div class="text-3xl font-black leading-none">
									#{{ orderNumber(o).big }}
									<span v-if="orderNumber(o).small" class="text-xs font-normal text-muted-foreground" dir="ltr">{{ orderNumber(o).small }}</span>
								</div>
								<div class="mt-1 flex flex-wrap gap-1 text-xs">
									<span v-if="o.order_type" class="rounded bg-muted px-1.5 py-0.5 font-semibold">{{ __(o.order_type) }}</span>
									<span v-if="o.table_no" class="rounded bg-blue-100 px-1.5 py-0.5 font-semibold text-blue-700">{{ __("Table") }} {{ o.table_no }}</span>
									<span v-if="o.customer_name" class="rounded bg-muted px-1.5 py-0.5" dir="auto">{{ o.customer_name }}</span>
								</div>
							</div>
							<div class="font-mono text-lg font-bold tabular-nums" :class="o.ready ? 'text-green-600' : 'text-muted-foreground'">{{ age(o.created) }}</div>
						</div>
						<div class="mt-2 space-y-1.5 border-t border-border px-3 py-2">
							<div v-for="sec in o.sections" :key="sec.station">
								<div class="flex items-center gap-2 text-sm font-bold">
									<span class="rounded px-1.5 py-0.5 text-xs" :class="STATE[sec.state]?.cls">{{ STATE[sec.state]?.icon }} {{ __(STATE[sec.state]?.label || sec.state) }}</span>
									<span>{{ sec.label }}</span>
								</div>
								<div class="ms-2 text-sm text-muted-foreground" dir="auto">
									<span v-for="(it, i) in sec.items" :key="i" class="me-2 inline-block" :class="it.qty < 0 ? 'line-through text-red-600' : ''">{{ qty(it.qty) }}× {{ it.item_name }}</span>
								</div>
							</div>
						</div>
						<div class="border-t border-border p-2">
							<button
								v-if="o.served"
								class="w-full rounded-md border border-border px-3 py-2 text-sm text-muted-foreground hover:bg-muted"
								:disabled="busy === o.key"
								@click="deliver(o, true)"
							>
								↩ {{ __("Undo") }}
							</button>
							<button
								v-else
								class="w-full rounded-md px-3 py-2 text-base font-bold text-white shadow-sm disabled:opacity-50"
								:class="o.ready ? 'bg-green-600 hover:bg-green-700' : 'bg-gray-400'"
								:disabled="busy === o.key"
								data-testid="pack-deliver"
								@click="deliver(o)"
							>
								✓ {{ __("Handed over") }}
							</button>
						</div>
					</article>
				</div>
			</section>
		</main>
	</div>
</template>

<script setup lang="ts">
// Packing: every open order with its kitchen sections; the order is ready once all of them are, and
// the packer hands it over (all its tickets become served).
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { call, isNetworkError, showError } from "@/services/api";
import { useAuthStore } from "@/stores/authStore";
import { __ } from "@/lib/translate";
import { deviceRole, isScreenDevice, orderNumber, startScreenUploads } from "@/services/lanScreens";

/** A computer made the packing screen: the orders come from the cashiers on the shop network. */
const lan = isScreenDevice();
let offChanged: (() => void) | null = null;

interface LanTicket {
	id: string;
	order_no?: string;
	ticket_no?: number;
	kitchen_station: string;
	station_label?: string;
	order_type?: string;
	table_no?: string;
	customer_name?: string;
	status: string;
	creation: string;
	served_at?: string | null;
	items: { item_name: string; qty: number; notes?: string }[];
}

function lanBoard(rows: LanTicket[]) {
	const orders = new Map<string, Order & { servedAt: string }>();
	for (const t of rows) {
		const key = t.order_no || (t.ticket_no ? String(t.ticket_no) : t.id.split(":")[0]);
		const o =
			orders.get(key) ||
			({ key, ticket_no: t.ticket_no || 0, order_no: t.order_no || "", order_type: t.order_type, table_no: t.table_no, customer_name: t.customer_name, created: t.creation, sections: [], ready: false, served: false, ids: [], servedAt: "" } as Order & { servedAt: string });
		o.ids!.push(t.id);
		if (t.served_at && t.served_at > o.servedAt) o.servedAt = t.served_at;
		let sec = o.sections.find((x) => x.station === t.kitchen_station);
		if (!sec) {
			sec = { station: t.kitchen_station, label: t.station_label || t.kitchen_station, state: t.status, items: [] };
			o.sections.push(sec);
		} else if (["New", "Preparing", "Ready", "Served"].indexOf(t.status) < ["New", "Preparing", "Ready", "Served"].indexOf(sec.state)) {
			sec.state = t.status; // a section is as far as its slowest ticket
		}
		sec.items.push(...t.items);
		orders.set(key, o);
	}
	const recent = Date.now() - 30 * 60_000;
	const out: Order[] = [];
	for (const o of orders.values()) {
		o.served = o.sections.every((x) => x.state === "Served");
		o.ready = o.sections.every((x) => x.state === "Ready" || x.state === "Served");
		if (o.served && parseTime(o.servedAt || o.created) < recent) continue;
		out.push(o);
	}
	return { server_time: "", orders: out, locked: true, branch: deviceRole().branch || "" };
}

interface Section {
	station: string;
	label: string;
	state: string;
	items: { item_name: string; qty: number; notes?: string }[];
}
interface Order {
	key: string;
	ticket_no: number;
	order_no?: string;
	/** On a screen on the shop network: the tickets of the order. */
	ids?: string[];
	order_type?: string;
	table_no?: string;
	customer_name?: string;
	created: string;
	sections: Section[];
	ready: boolean;
	served: boolean;
}

const STATE: Record<string, { label: string; icon: string; cls: string }> = {
	New: { label: "New", icon: "•", cls: "bg-blue-100 text-blue-800" },
	Preparing: { label: "Preparing", icon: "⏳", cls: "bg-amber-100 text-amber-800" },
	Ready: { label: "Ready", icon: "✓", cls: "bg-green-100 text-green-800" },
	Served: { label: "Served", icon: "✓✓", cls: "bg-muted text-muted-foreground" },
};
const PREFS_KEY = "xpos_packing_prefs";
const prefs = (() => {
	try {
		return JSON.parse(localStorage.getItem(PREFS_KEY) || "{}");
	} catch {
		return {};
	}
})();

const authStore = useAuthStore();
const router = useRouter();
const orders = ref<Order[]>([]);
const branches = ref<string[]>([]);
const branch = ref<string>(prefs.branch || "");
const lockedBranch = ref("");
const sound = ref<boolean>(prefs.sound !== false);
const showServed = ref<boolean>(!!prefs.showServed);
const error = ref("");
const online = ref(navigator.onLine);
const busy = ref<string | null>(null);
const now = ref(Date.now());
let clockOffset = 0;
let readyBefore: Set<string> | null = null;
let poll: ReturnType<typeof setInterval> | null = null;
let tick: ReturnType<typeof setInterval> | null = null;

watch([branch, sound, showServed], () => {
	localStorage.setItem(PREFS_KEY, JSON.stringify({ branch: branch.value, sound: sound.value, showServed: showServed.value }));
});
watch(branch, () => {
	readyBefore = null;
	void load(true);
});

const clock = computed(() => new Date(now.value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
const columns = computed(() => {
	const cols = [
		{ id: "wait", label: "In the kitchen", dot: "bg-amber-500", orders: orders.value.filter((o) => !o.ready && !o.served) },
		{ id: "ready", label: "Ready to hand over", dot: "bg-green-500", orders: orders.value.filter((o) => o.ready && !o.served) },
	];
	if (showServed.value) cols.push({ id: "served", label: "Handed over", dot: "bg-gray-400", orders: orders.value.filter((o) => o.served) });
	return cols;
});

function parseTime(v: string): number {
	const t = new Date(v.includes("T") ? v : v.replace(" ", "T")).getTime();
	return Number.isNaN(t) ? Date.now() : t;
}
function age(created: string): string {
	const total = Math.max(0, Math.floor((now.value - clockOffset - parseTime(created)) / 1000));
	return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}
function qty(q: number): string {
	const a = Math.abs(q);
	return Number.isInteger(a) ? String(a) : a.toFixed(2).replace(/\.?0+$/, "");
}

let audio: AudioContext | null = null;
function beep() {
	if (!sound.value) return;
	try {
		audio = audio || new AudioContext();
		const ctx = audio;
		[0, 0.15, 0.3].forEach((off) => {
			const osc = ctx.createOscillator();
			const gain = ctx.createGain();
			osc.frequency.value = 660;
			gain.gain.setValueAtTime(0.25, ctx.currentTime + off);
			gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + off + 0.12);
			osc.connect(gain).connect(ctx.destination);
			osc.start(ctx.currentTime + off);
			osc.stop(ctx.currentTime + off + 0.13);
		});
	} catch {
		/* sound needs a tap on the page first */
	}
}
function toggleSound() {
	sound.value = !sound.value;
	if (sound.value) beep();
}

async function signOut() {
	await authStore.logout();
	void router.push({ name: "login" });
}

function take(board: { server_time?: string; orders?: Order[]; locked?: boolean; branch?: string | null } | null) {
	if (board?.server_time) clockOffset = Date.now() - parseTime(board.server_time);
	lockedBranch.value = board?.locked ? board.branch || "" : "";
	orders.value = (board?.orders || []).map((o) => ({ ...o, key: o.key || o.order_no || String(o.ticket_no) }));
	const ready = new Set(orders.value.filter((o) => o.ready && !o.served).map((o) => o.key));
	if (readyBefore && [...ready].some((n) => !readyBefore!.has(n))) beep();
	readyBefore = ready;
}

let loading = false;
async function load(manual = false) {
	if (loading && !manual) return;
	loading = true;
	try {
		if (lan) {
			take(lanBoard(((await window.electronAPI!.screen!.list()) || []) as unknown as LanTicket[]));
			return;
		}
		take(await call("xpos.api.kitchen.get_packing_board", { branch: branch.value || null }));
		error.value = "";
		online.value = true;
	} catch (e) {
		if (isNetworkError(e)) online.value = false;
		else error.value = String((e as Error)?.message || e);
	} finally {
		loading = false;
	}
}

async function deliver(o: Order, undo = false) {
	if (!undo && !o.ready && !confirm(__("Not every section is ready yet. Hand it over anyway?"))) return;
	busy.value = o.key;
	try {
		if (lan) {
			await window.electronAPI!.screen!.setStatus([...(o.ids || [])].map(String), undo ? "Ready" : "Served");
			take(lanBoard(((await window.electronAPI!.screen!.list()) || []) as unknown as LanTicket[]));
			return;
		}
		take(await call("xpos.api.kitchen.deliver_packed_order", { ticket_no: o.ticket_no, order_no: o.order_no || null, branch: branch.value || null, undo: undo ? 1 : 0 }));
	} catch (e) {
		showError(String((e as Error)?.message || e));
	} finally {
		busy.value = null;
	}
}

onMounted(async () => {
	if (lan) {
		offChanged = window.electronAPI!.screen!.onChanged(() => void load(true));
		startScreenUploads();
	}
	try {
		branches.value = (await call<string[]>("xpos.api.kitchen.get_kitchen_branches")) || [];
	} catch {
		branches.value = [];
	}
	if (branch.value && !branches.value.includes(branch.value)) branch.value = "";
	await load(true);
	poll = setInterval(() => void load(), 5000);
	tick = setInterval(() => (now.value = Date.now()), 1000);
});
onBeforeUnmount(() => {
	if (poll) clearInterval(poll);
	if (tick) clearInterval(tick);
	offChanged?.();
});
</script>

<style scoped>
.tgl { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 5px 10px; font-size: 13px; background: hsl(var(--background)); color: hsl(var(--muted-foreground)); }
.tgl.on { border-color: rgb(253 186 116); background: rgb(255 247 237); color: rgb(194 65 12); }
</style>
