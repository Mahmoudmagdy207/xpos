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
							{{ __("To hand in") }}: <b class="text-primary">{{ money(g.selectedTotal) }}</b>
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
							<span v-if="o.driver_fee" class="block text-xs text-amber-700">
								{{ __("Fee kept by driver") }}: {{ money(o.driver_fee) }}
							</span>
						</span>
						<span class="font-semibold">{{ money(o.grand_total) }}</span>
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
import { computed, ref, watch } from "vue";
import { HandCoins, Loader2 } from "lucide-vue-next";
import { Dialog, DialogDescription, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { call, showError, showSuccess } from "@/services/api";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { isElectron } from "@/services/electronBridge";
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
}

const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ (e: "close"): void; (e: "settled"): void }>();
const posStore = usePosStore();

const orders = ref<OutOrder[]>([]);
const selected = ref<string[]>([]);
const loading = ref(false);
const busy = ref(false);

const money = (v: number) => formatWithGivenSymbol(posStore.invoiceCurrency, Number(v || 0));

const groups = computed(() => {
	const map = new Map<string, { driver: string; driver_name: string; orders: OutOrder[] }>();
	for (const o of orders.value) {
		const g = map.get(o.driver) || { driver: o.driver, driver_name: o.driver_name || __("No driver"), orders: [] };
		g.orders.push(o);
		map.set(o.driver, g);
	}
	return [...map.values()].map((g) => {
		const chosen = g.orders.filter((o) => selected.value.includes(o.name));
		return { ...g, selectedCount: chosen.length, selectedTotal: chosen.reduce((s, o) => s + o.grand_total, 0) };
	});
});

async function load() {
	loading.value = true;
	try {
		orders.value = (await call<OutOrder[]>("xpos.api.delivery.get_out_orders", { pos_profile: posStore.profileName })) || [];
		selected.value = orders.value.map((o) => o.name);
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
	try {
		const shift = await serverShift();
		if (!shift) {
			showError(__("Your shift has not reached the server yet. Try again in a minute."));
			return;
		}
		const res = await call<{ settled: string[]; total: number }>("xpos.api.delivery.settle", {
			invoices: JSON.stringify(names),
			pos_opening_shift: shift,
		});
		showSuccess(__("{0}: {1} order(s) settled, {2} into the drawer", [g.driver_name, res.settled.length, money(res.total)]));
		emit("settled");
		await load();
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = false;
	}
}
</script>
