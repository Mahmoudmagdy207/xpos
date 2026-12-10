<template>
	<div v-if="orders.length" class="relative">
		<button
			class="relative flex items-center gap-1.5 rounded-lg border border-green-300 bg-green-50 px-2.5 py-1.5 text-sm font-semibold text-green-700 hover:bg-green-100 dark:border-green-700 dark:bg-green-900/20 dark:text-green-300"
			data-testid="web-orders"
			@click="open = !open"
		>
			<MessageCircle class="h-4 w-4" />
			<span class="hidden lg:inline">{{ __("WhatsApp") }}</span>
			<span class="rounded-full bg-green-600 px-1.5 text-xs text-white">{{ orders.length }}</span>
		</button>
		<div
			v-if="open"
			class="absolute end-0 top-full z-[60] mt-1 w-80 overflow-hidden rounded-xl border border-border bg-card shadow-xl"
		>
			<div class="border-b border-border px-3 py-2 text-sm font-bold">
				{{ __("Open WhatsApp orders") }}
			</div>
			<ul class="max-h-96 divide-y divide-border overflow-y-auto">
				<li v-for="order in orders" :key="order.name">
					<button
						class="w-full px-3 py-2 text-start hover:bg-muted"
						data-testid="web-order"
						@click="openOrder(order.name)"
					>
						<div class="flex justify-between gap-2">
							<span class="truncate font-semibold" dir="auto">{{ order.customer_name }}</span>
							<span class="font-bold">{{ money(order.grand_total) }}</span>
						</div>
						<div class="flex justify-between gap-2 text-xs text-muted-foreground">
							<span dir="ltr">{{ order.xpos_contact_phone }}</span>
							<span>{{ __(order.xpos_order_type || "") }}</span>
						</div>
						<div
							v-if="order.xpos_delivery_address"
							class="truncate text-xs text-muted-foreground"
							dir="auto"
						>
							📍 {{ order.xpos_delivery_address }}
						</div>
					</button>
				</li>
			</ul>
		</div>
	</div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { MessageCircle } from "lucide-vue-next";
import { call, showError, showInfo } from "@/services/api";
import { usePosStore } from "@/stores/posStore";
import { useCartStore } from "@/stores/cartStore";
import { useMoney } from "@/composables/useMoney";
import { __ } from "@/lib/translate";

interface WebOrder {
	name: string;
	customer_name: string;
	grand_total: number;
	creation: string;
	xpos_order_type?: string;
	xpos_contact_phone?: string;
	xpos_delivery_address?: string;
}

const posStore = usePosStore();
const cartStore = useCartStore();
const router = useRouter();
const { money } = useMoney();
const orders = ref<WebOrder[]>([]);
const open = ref(false);
let known: Set<string> | null = null;
let timer: ReturnType<typeof setInterval> | null = null;

async function load() {
	if (!posStore.profileName || !navigator.onLine) return;
	try {
		const list =
			(await call<WebOrder[]>("xpos.api.whatsapp.get_open_web_orders", {
				pos_profile: posStore.profileName,
			})) || [];
		const fresh = known ? list.filter((o) => !known!.has(o.name)) : [];
		if (fresh.length) showInfo(__("New WhatsApp order from {0}", [fresh[0].customer_name]));
		known = new Set(list.map((o) => o.name));
		orders.value = list;
	} catch {
		/* not configured or offline: no badge */
	}
}

async function openOrder(name: string) {
	open.value = false;
	if (!cartStore.isEmpty && !cartStore.currentDraftName) {
		showError(__("Save the current order as draft (or clear it) before opening another one"));
		return;
	}
	if (await cartStore.loadDraftInvoice(name)) void router.push("/pos");
	else showError(__("Could not open order {0}", [name]));
}

onMounted(() => {
	void load();
	timer = setInterval(() => void load(), 20000);
});
onBeforeUnmount(() => {
	if (timer) clearInterval(timer);
});
</script>
