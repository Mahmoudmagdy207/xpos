<template>
	<Dialog :open="open" @update:open="(val: boolean) => !val && emit('close')">
		<DialogScrollContent class="max-w-lg p-0 gap-0 overflow-hidden" data-testid="driver-settle-dialog">
			<DialogHeader class="px-5 pt-5 pb-3 border-b border-border">
				<DialogTitle class="flex items-center gap-2">
					<HandCoins class="h-5 w-5 text-primary" />
					{{ __("Settle drivers") }}
				</DialogTitle>
				<DialogDescription>
					{{ __("When a driver comes back, take the money and settle: it goes into the drawer now.") }}
				</DialogDescription>
			</DialogHeader>

			<div class="p-4 space-y-3">
				<p v-if="loading" class="text-sm text-muted-foreground">{{ __("Loading...") }}</p>
				<p v-else-if="!groups.length" class="rounded-lg bg-green-50 p-3 text-sm text-green-800">
					{{ __("No orders are out with drivers.") }}
				</p>
				<div v-for="g in groups" :key="g.driver" class="rounded-xl border border-border p-3">
					<div class="mb-2 flex items-center justify-between">
						<div class="font-bold">{{ g.driver_name }}</div>
						<div class="text-sm">
							{{ __("Cash to hand in") }}: <b class="text-primary">{{ money(g.cashTotal) }}</b>
							<span v-if="g.otherTotal" class="ms-2 text-xs text-muted-foreground">
								+ {{ money(g.otherTotal) }} {{ __("other methods") }}
							</span>
						</div>
					</div>
					<label
						v-for="o in g.orders"
						:key="o.name"
						class="flex items-start gap-2 border-t border-border py-2 text-sm"
					>
						<input v-model="selected" type="checkbox" :value="o.name" class="mt-1" />
						<span class="flex-1">
							<span class="font-medium">{{ o.customer_name }}</span>
							<span class="ms-1 text-xs text-muted-foreground" dir="ltr">{{ o.phone }}</span>
							<span class="block text-xs text-muted-foreground">{{ o.address }}</span>
							<span v-if="o.sent_by" class="block text-xs text-violet-700">{{ __("Sent out by {0}", [o.sent_by]) }}</span>
							<span v-if="o.driver_fee" class="block text-xs text-amber-700">
								{{ __("Fee kept by driver") }}: {{ money(o.driver_fee) }}
							</span>
							<span v-if="o.dispatched_at" class="block text-xs" :class="minutesOut(o) >= lateMinutes ? 'text-red-600 font-semibold' : 'text-muted-foreground'">
								⏱ {{ __("Out for {0} min", [minutesOut(o)]) }}
							</span>
							<span v-if="returning === o.name" class="mt-1 flex gap-1" @click.prevent.stop>
								<input v-model.trim="returnReason" class="flex-1 rounded-md border border-border bg-background px-2 py-1 text-xs" :placeholder="__('Why did it come back?')" />
								<button class="rounded-md bg-red-600 px-2 py-1 text-xs text-white" :disabled="busy || !returnReason" @click.prevent.stop="doReturn(o)">{{ __("Returned") }}</button>
								<button class="rounded-md border border-border px-2 py-1 text-xs" @click.prevent.stop="returning = ''">✕</button>
							</span>
							<button v-else class="mt-1 text-xs text-red-600 underline" @click.prevent.stop="startReturn(o)">↩ {{ __("Customer did not take it") }}</button>
						</span>
						<span class="flex flex-col items-end gap-1">
							<span class="font-semibold">{{ money(o.grand_total) }}</span>
							<select
								v-model="modeOf[o.name]"
								class="rounded-md border border-border bg-background px-1.5 py-0.5 text-xs"
								@click.stop
							>
								<option v-for="m in methods" :key="m.mode" :value="m.mode">{{ __(m.mode) }}</option>
							</select>
						</span>
					</label>
					<Button class="mt-2 w-full" :disabled="busy || !g.selectedCount" @click="settle(g)">
						<Loader2 v-if="busy" class="h-4 w-4 animate-spin" />
						{{ __("Money received – settle") }} ({{ g.selectedCount }})
					</Button>
				</div>
			</div>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { HandCoins, Loader2 } from "lucide-vue-next";
import { Dialog, DialogDescription, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { call, showError, showSuccess } from "@/services/api";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { isElectron } from "@/services/electronBridge";
import { cachedMethods, keepMethods, keepOutOrders, offlineOutOrders, returnOffline, settleOffline } from "@/services/offlineDrivers";
import { isNetworkError } from "@/utils";
import { usePosStore } from "@/stores/posStore";
import __ from "@/lib/translate";

interface OutOrder {
	name: string;
	customer_name: string;
	phone?: string;
	address?: string;
	driver: string;
	driver_name: string;
	driver_fee: number;
	grand_total: number;
	dispatched_at?: string;
	sent_by?: string;
}

const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ (e: "close"): void; (e: "settled"): void }>();
const posStore = usePosStore();

const orders = ref<OutOrder[]>([]);
const methods = ref<{ mode: string; type: string }[]>([]);
const modeOf = ref<Record<string, string>>({});
const cashMode = computed(() => methods.value.find((m) => m.type === "Cash")?.mode || methods.value[0]?.mode || "Cash");
const selected = ref<string[]>([]);
const loading = ref(false);
const busy = ref(false);

const money = (v: number) => formatWithGivenSymbol(posStore.invoiceCurrency, Number(v || 0));

// How long each order has been out (refreshed every 30 seconds while the window is open).
const nowMs = ref(Date.now());
let clock: ReturnType<typeof setInterval> | null = null;
const lateMinutes = 45;
function minutesOut(o: OutOrder): number {
	const t = Date.parse(String(o.dispatched_at || "").replace(" ", "T"));
	return Number.isFinite(t) ? Math.max(0, Math.round((nowMs.value - t) / 60000)) : 0;
}

const returning = ref("");
const returnReason = ref("");
function startReturn(o: OutOrder) {
	returning.value = o.name;
	returnReason.value = "";
}
async function doReturn(o: OutOrder) {
	if (!returnReason.value) return;
	busy.value = true;
	try {
		if (isElectron() && ((o as { local?: boolean }).local || !navigator.onLine)) {
			returnOffline(o as never, returnReason.value);
		} else {
			try {
				await call("xpos.api.delivery.return_order", { invoice: o.name, reason: returnReason.value });
			} catch (error) {
				if (!(isNetworkError(error) && isElectron())) throw error;
				returnOffline(o as never, returnReason.value);
			}
		}
		showSuccess(__("Order of {0} recorded as returned. The owner sees it on the web.", [o.customer_name]));
		returning.value = "";
		emit("settled");
		await load();
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = false;
	}
}

const groups = computed(() => {
	const map = new Map<string, { driver: string; driver_name: string; orders: OutOrder[] }>();
	for (const o of orders.value) {
		const g = map.get(o.driver) || { driver: o.driver, driver_name: o.driver_name || __("No driver"), orders: [] };
		g.orders.push(o);
		map.set(o.driver, g);
	}
	return [...map.values()].map((g) => {
		const chosen = g.orders.filter((o) => selected.value.includes(o.name));
		const isCash = (o: OutOrder) => (modeOf.value[o.name] || cashMode.value) === cashMode.value;
		return {
			...g,
			selectedCount: chosen.length,
			cashTotal: chosen.filter(isCash).reduce((s, o) => s + o.grand_total, 0),
			otherTotal: chosen.filter((o) => !isCash(o)).reduce((s, o) => s + o.grand_total, 0),
		};
	});
});

async function load() {
	loading.value = true;
	try {
		const [list, ms] = await Promise.all([
			call<OutOrder[]>("xpos.api.delivery.get_out_orders", { pos_profile: posStore.profileName }),
			call<{ mode: string; type: string }[]>("xpos.api.delivery.get_payment_methods", { pos_profile: posStore.profileName }),
		]);
		orders.value = list || [];
		methods.value = ms || [];
		// Kept for when the internet is down.
		keepOutOrders(posStore.profileName, orders.value);
		keepMethods(posStore.profileName, methods.value);
		if (isElectron()) orders.value = [...offlineOutOrders(posStore.profileName).filter((o) => o.local), ...orders.value];
		selected.value = orders.value.map((o) => o.name);
		modeOf.value = Object.fromEntries(orders.value.map((o) => [o.name, cashMode.value]));
	} catch (error) {
		if (isNetworkError(error) && isElectron()) {
			// No internet: this cashier's orders out with drivers, as last seen plus those sent out here.
			orders.value = offlineOutOrders(posStore.profileName);
			methods.value = cachedMethods(posStore.profileName);
			selected.value = orders.value.map((o) => o.name);
			modeOf.value = Object.fromEntries(orders.value.map((o) => [o.name, cashMode.value]));
		} else showError(error instanceof Error ? error.message : String(error));
	} finally {
		loading.value = false;
	}
}

watch(
	() => props.open,
	(open) => {
		if (clock) clearInterval(clock);
		clock = null;
		if (!open) return;
		void load();
		nowMs.value = Date.now();
		clock = setInterval(() => (nowMs.value = Date.now()), 30000);
	},
	{ immediate: true },
);
onBeforeUnmount(() => clock && clearInterval(clock));

async function serverShift(): Promise<string> {
	const local = String(posStore.posOpeningShift?.name || "");
	if (isElectron() && /^\d+$/.test(local)) {
		return (await window.electronAPI?.serverShiftName?.(local)) || "";
	}
	return local;
}

async function settle(g: { orders: OutOrder[]; driver_name: string }) {
	const names = g.orders.filter((o) => selected.value.includes(o.name)).map((o) => o.name);
	if (!names.length) return;
	busy.value = true;
	const chosen = g.orders.filter((o) => selected.value.includes(o.name));
	const hasLocal = chosen.some((o) => (o as { local?: boolean }).local);
	if (isElectron() && (hasLocal || !navigator.onLine)) {
		// Sent out without internet, or no internet now: settled on this computer.
		try {
			const res = await settleOffline(chosen as never, (n) => modeOf.value[n] || cashMode.value, String(posStore.posOpeningShift?.name || ""), posStore.profileName);
			showSuccess(__("{0}: {1} order(s) settled, {2} into the drawer", [g.driver_name, res.settled, money(res.cash)]));
			emit("settled");
			await load();
		} catch (error) {
			showError(error instanceof Error ? error.message : String(error));
		} finally {
			busy.value = false;
		}
		return;
	}
	try {
		const shift = await serverShift();
		if (!shift) {
			showError(__("Your shift has not reached the server yet. Try again in a minute."));
			return;
		}
		const res = await call<{ settled: string[]; total: number; cash: number }>("xpos.api.delivery.settle", {
			invoices: JSON.stringify(names.map((name) => ({ name, mode: modeOf.value[name] || cashMode.value }))),
			pos_opening_shift: shift,
		});
		showSuccess(__("{0}: {1} order(s) settled, {2} into the drawer", [g.driver_name, res.settled.length, money(res.cash)]));
		emit("settled");
		await load();
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = false;
	}
}
</script>
