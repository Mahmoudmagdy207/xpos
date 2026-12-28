<template>
	<div v-if="orders.length" class="relative">
		<button
			class="relative flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-sm font-semibold"
			:class="
				kind === 'phone'
					? 'border-orange-300 bg-orange-50 text-orange-700 hover:bg-orange-100 dark:border-orange-700 dark:bg-orange-900/20 dark:text-orange-300'
					: 'border-green-300 bg-green-50 text-green-700 hover:bg-green-100 dark:border-green-700 dark:bg-green-900/20 dark:text-green-300'
			"
			:data-testid="kind === 'phone' ? 'phone-orders' : 'web-orders'"
			@click="open = !open"
		>
			<Bike v-if="kind === 'phone'" class="h-4 w-4" />
			<MessageCircle v-else class="h-4 w-4" />
			<span class="hidden lg:inline">{{ kind === "phone" ? __("Delivery") : __("Online") }}</span>
			<span
				class="rounded-full px-1.5 text-xs text-white"
				:class="kind === 'phone' ? 'bg-orange-600' : 'bg-green-600'"
				>{{ orders.length }}</span
			>
		</button>
		<div
			v-if="open"
			class="absolute end-0 top-full z-[60] mt-1 w-96 overflow-hidden rounded-xl border border-border bg-card shadow-xl"
		>
			<div class="border-b border-border px-3 py-2 text-sm font-bold">
				{{ kind === "phone" ? __("Delivery orders waiting for a driver") : __("New online orders: open one and press Pay to take it") }}
			</div>
			<ul class="max-h-[28rem] divide-y divide-border overflow-y-auto">
				<li v-for="order in orders" :key="order.name" class="px-3 py-2">
					<button class="w-full text-start" data-testid="web-order" @click="openOrder(order.name)">
						<div class="flex justify-between gap-2">
							<span class="truncate font-semibold" dir="auto">{{ order.customer_name }}</span>
							<span class="font-bold">{{ money(order.grand_total) }}</span>
						</div>
						<div class="flex justify-between gap-2 text-xs text-muted-foreground">
							<span dir="ltr">{{ order.xpos_contact_phone }}</span>
							<span>{{ timeOf(order.creation) }}</span>
						</div>
						<div v-if="order.xpos_delivery_address" class="truncate text-xs text-muted-foreground" dir="auto">
							📍 {{ order.xpos_delivery_address }}
						</div>
						<div v-if="Number(order.xpos_pickup || 0)" class="text-xs font-semibold text-amber-700">
							🕒 {{ __("Pickup from the branch") }}<template v-if="order.xpos_pickup_at"> · {{ clock(order.xpos_pickup_at) }}</template>
						</div>
					</button>
					<div class="mt-1.5 flex items-center gap-2">
						<!-- Taking it = opening it on the cashier and pressing Pay (kitchen + bill + active orders). -->
						<button
							class="flex-1 rounded-md bg-primary px-2 py-1 text-xs font-bold text-primary-foreground hover:opacity-90"
							data-testid="take-order"
							@click="openOrder(order.name)"
						>
							📥 {{ __("Open on the cashier") }}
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
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { Bike, MessageCircle } from "lucide-vue-next";
import { call, showError, showInfo, showSuccess } from "@/services/api";
import { usePosStore } from "@/stores/posStore";
import { useCartStore } from "@/stores/cartStore";
import { useMoney } from "@/composables/useMoney";
import { __ } from "@/lib/translate";

const props = withDefaults(defineProps<{ kind?: "web" | "phone" }>(), { kind: "web" });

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
}

const posStore = usePosStore();
const cartStore = useCartStore();
const router = useRouter();
const { money } = useMoney();
const orders = ref<WaitingOrder[]>([]);
const open = ref(false);
const busy = ref("");
let known: Set<string> | null = null;
let timer: ReturnType<typeof setInterval> | null = null;

const timeOf = (v?: string | null) => (v ? String(v).slice(11, 16) : "");
/** "9:30 PM" of a pickup time. */
const clock = (v?: string | null) => {
	const t = Date.parse(String(v || "").replace(" ", "T"));
	return Number.isFinite(t) ? new Date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "";
};

async function load() {
	if (!posStore.profileName || !navigator.onLine) return;
	try {
		const list =
			(await call<WaitingOrder[]>("xpos.api.delivery.get_waiting_orders", {
				pos_profile: posStore.profileName,
				kind: props.kind,
			})) || [];
		const fresh = known ? list.filter((o) => !known!.has(o.name)) : [];
		if (fresh.length && props.kind === "web") showInfo(__("New online order from {0}", [fresh[0].customer_name]));
		known = new Set(list.map((o) => o.name));
		orders.value = list;
	} catch {
		/* not configured or offline: no badge */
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

onMounted(() => {
	void load();
	timer = setInterval(() => void load(), 20000);
});
onBeforeUnmount(() => {
	if (timer) clearInterval(timer);
});
</script>
