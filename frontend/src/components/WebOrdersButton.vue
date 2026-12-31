<template>
	<div v-if="orders.length" class="relative">
		<button
			class="relative flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-sm font-semibold"
			:class="[look.button, lateCount ? 'animate-pulse' : '']"
			:data-testid="kind === 'phone' ? 'phone-orders' : kind === 'scheduled' ? 'scheduled-orders' : 'web-orders'"
			@click="open = !open"
		>
			<Bike v-if="kind === 'phone'" class="h-4 w-4" />
			<Clock v-else-if="kind === 'scheduled'" class="h-4 w-4" />
			<MessageCircle v-else class="h-4 w-4" />
			<span class="hidden lg:inline">{{ kind === "phone" ? __("By phone") : kind === "scheduled" ? __("Scheduled") : __("Online") }}</span>
			<span class="rounded-full px-1.5 text-xs text-white" :class="lateCount ? 'bg-red-600' : look.count">{{ orders.length }}</span>
		</button>
		<div
			v-if="open"
			class="absolute end-0 top-full z-[60] mt-1 w-96 overflow-hidden rounded-xl border border-border bg-card shadow-xl"
		>
			<div class="border-b border-border px-3 py-2 text-sm font-bold">
				{{
					kind === "phone"
						? __("Orders by phone: delivery waiting for a driver, pickups due now")
						: kind === "scheduled"
							? __("Pickups for later: each shows in the orders shortly before its time")
							: __("New online orders: open one and press Pay to take it")
				}}
			</div>
			<ul class="max-h-[28rem] divide-y divide-border overflow-y-auto">
				<li v-for="order in orders" :key="order.name" class="px-3 py-2" :class="isLate(order) ? 'bg-red-50 dark:bg-red-900/10' : ''">
					<button class="w-full text-start" data-testid="web-order" @click="openOrder(order.name)">
						<div class="flex justify-between gap-2">
							<span class="truncate font-semibold" dir="auto">{{ order.customer_name }}</span>
							<span class="font-bold">{{ money(order.grand_total) }}</span>
						</div>
						<div class="flex justify-between gap-2 text-xs text-muted-foreground">
							<span dir="ltr">{{ order.xpos_contact_phone }}</span>
							<span>{{ timeOf(order.creation) }}</span>
						</div>
						<div v-if="isPickup(order)" class="text-xs font-semibold" :class="isLate(order) ? 'text-red-700' : 'text-amber-700'">
							🕒 {{ __("Pickup from the branch") }}<template v-if="order.xpos_pickup_at"> · {{ clock(order.xpos_pickup_at) }}</template>
							<template v-if="kind === 'scheduled' && order.due_at"> · {{ __("shows at {0}", [clock(order.due_at)]) }}</template>
							<template v-if="isLate(order)"> · {{ __("late") }}</template>
						</div>
						<div v-if="order.xpos_delivery_address" class="truncate text-xs text-muted-foreground" dir="auto">
							📍 {{ order.xpos_delivery_address }}
						</div>
					</button>
					<div class="mt-1.5 flex items-center gap-2">
						<!-- Taking it = opening it on the cashier and pressing Pay (kitchen + bill + active orders). -->
						<button
							class="flex-1 rounded-md bg-primary px-2 py-1 text-xs font-bold text-primary-foreground hover:opacity-90"
							data-testid="take-order"
							@click="openOrder(order.name)"
						>
							📥 {{ kind === "scheduled" ? __("Open it now") : __("Open on the cashier") }}
						</button>
						<button
							class="rounded-md border border-red-300 px-2 py-1 text-xs font-bold text-red-600 hover:bg-red-50 disabled:opacity-60 dark:border-red-700 dark:hover:bg-red-900/20"
							:disabled="busy === order.name"
							data-testid="cancel-order"
							@click="cancelOrder(order)"
						>
							✕ {{ __("Cancel") }}
						</button>
					</div>
				</li>
			</ul>
		</div>
	</div>
</template>

<script setup lang="ts">
// Orders waiting to go out: online/WhatsApp orders ("web") or delivery orders taken by phone
// ("phone"). Each can be sent to the kitchen once (then only what was added) and goes out with a
// driver; it leaves the list when it goes out.
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { Bike, Clock, MessageCircle } from "lucide-vue-next";
import { call, showError, showInfo, showSuccess } from "@/services/api";
import { usePosStore } from "@/stores/posStore";
import { useCartStore } from "@/stores/cartStore";
import { useOfflineStore } from "@/stores/offlineStore";
import { useMoney } from "@/composables/useMoney";
import { __ } from "@/lib/translate";

const props = withDefaults(defineProps<{ kind?: "web" | "phone" | "scheduled" }>(), { kind: "web" });

interface WaitingOrder {
	name: string;
	customer_name: string;
	grand_total: number;
	creation: string;
	xpos_order_type?: string;
	xpos_contact_phone?: string;
	xpos_pickup?: number;
	xpos_pickup_at?: string;
	xpos_delivery_address?: string;
	kitchen_sent_at?: string | null;
	kitchen_pending?: boolean;
	/** A pickup: when it shows to the cashier (its time minus the branch's minutes). */
	due_at?: string;
}

const posStore = usePosStore();
const cartStore = useCartStore();
const offlineStore = useOfflineStore();
const router = useRouter();
const { money } = useMoney();
const orders = ref<WaitingOrder[]>([]);
const open = ref(false);
const busy = ref("");
let known: Set<string> | null = null;
let timer: ReturnType<typeof setInterval> | null = null;

const timeOf = (v?: string | null) => (v ? String(v).slice(11, 16) : "");
const looks = {
	web: { button: "border-green-300 bg-green-50 text-green-700 hover:bg-green-100 dark:border-green-700 dark:bg-green-900/20 dark:text-green-300", count: "bg-green-600" },
	phone: { button: "border-orange-300 bg-orange-50 text-orange-700 hover:bg-orange-100 dark:border-orange-700 dark:bg-orange-900/20 dark:text-orange-300", count: "bg-orange-600" },
	scheduled: { button: "border-slate-300 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900/20 dark:text-slate-300", count: "bg-slate-500" },
};
const look = computed(() => looks[props.kind]);
const isPickup = (o: WaitingOrder) => !!Number(o.xpos_pickup || 0) && o.xpos_order_type === "Takeaway";
/** A pickup whose time came and nobody sent it to the kitchen yet. */
const isLate = (o: WaitingOrder) => props.kind !== "scheduled" && isPickup(o) && !!o.xpos_pickup_at && Date.parse(String(o.xpos_pickup_at).replace(" ", "T")) < Date.now();
const lateCount = computed(() => orders.value.filter(isLate).length);
/** "9:30 PM" of a pickup time. */
const clock = (v?: string | null) => {
	const t = Date.parse(String(v || "").replace(" ", "T"));
	return Number.isFinite(t) ? new Date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "";
};

/** No internet: online orders nobody took yet are hidden (they can't be taken here now); they
 * come back by themselves with the connection. */
function hideWhileOffline() {
	if (props.kind === "phone") return;
	orders.value = [];
	open.value = false;
}

async function load() {
	if (!posStore.profileName) return;
	if (!navigator.onLine || !offlineStore.isOnline) {
		hideWhileOffline();
		return;
	}
	try {
		const list =
			(await call<WaitingOrder[]>("xpos.api.delivery.get_waiting_orders", {
				pos_profile: posStore.profileName,
				kind: props.kind,
			})) || [];
		const fresh = known ? list.filter((o) => !known!.has(o.name)) : [];
		// A light note (never stops the cashier): a new online order, or a pickup whose time came.
		if (fresh.length && props.kind !== "scheduled") {
			const o = fresh[0];
			if (isPickup(o)) showInfo(__("🕒 Pickup at {0} for {1}: open it and send it to the kitchen", [clock(o.xpos_pickup_at), o.customer_name]));
			else if (props.kind === "web") showInfo(__("New online order from {0}", [o.customer_name]));
		}
		known = new Set(list.map((o) => o.name));
		orders.value = list;
	} catch (e) {
		/* not configured: no badge; the connection dropped: online orders hidden */
		const { isNetworkError } = await import("@/services/api");
		if (isNetworkError(e)) hideWhileOffline();
	}
}

async function cancelOrder(order: WaitingOrder) {
	// Only before the kitchen has it: after that the button is gone and the server refuses too.
	if (!window.confirm(__("Cancel the order of {0}?", [order.customer_name]))) return;
	busy.value = order.name;
	try {
		await call("xpos.api.delivery.cancel_waiting_order", { name: order.name, pos_profile: posStore.profileName });
		if (cartStore.currentDraftName === order.name) cartStore.clearCart();
		orders.value = orders.value.filter((o) => o.name !== order.name);
		showSuccess(__("Order cancelled"));
	} catch (e) {
		showError(e instanceof Error ? e.message : __("Could not cancel the order"));
	} finally {
		busy.value = "";
		void load();
	}
}

async function openOrder(name: string): Promise<boolean> {
	open.value = false;
	if (!cartStore.isEmpty && !cartStore.currentDraftName) {
		showError(__("Save the current order as draft (or clear it) before opening another one"));
		return false;
	}
	if (await cartStore.loadDraftInvoice(name)) {
		void router.push("/pos");
		return true;
	}
	showError(__("Could not open order {0}", [name]));
	return false;
}

const onOnline = () => void load();
watch(
	() => offlineStore.isOnline,
	(on) => (on ? void load() : hideWhileOffline()),
);
onMounted(() => {
	window.addEventListener("offline", hideWhileOffline);
	window.addEventListener("online", onOnline);
	void load();
	timer = setInterval(() => void load(), 20000);
});
onBeforeUnmount(() => {
	window.removeEventListener("offline", hideWhileOffline);
	window.removeEventListener("online", onOnline);
	if (timer) clearInterval(timer);
});
</script>
