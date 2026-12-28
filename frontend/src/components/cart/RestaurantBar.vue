<template>
	<div v-if="visible" class="mb-3 flex flex-wrap items-center gap-2" data-testid="restaurant-bar">
		<div v-if="showOrderType" class="flex flex-1 rounded-lg border border-border bg-muted/40 p-0.5">
			<button
				v-for="type in ORDER_TYPES"
				:key="type"
				type="button"
				class="flex flex-1 items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-xs font-semibold transition-colors"
				:class="
					cartStore.effectiveOrderType === type
						? 'bg-background text-primary shadow-sm'
						: 'text-muted-foreground hover:text-foreground'
				"
				:data-testid="`order-type-${type}`"
				@click="pickType(type)"
			>
				<component :is="icons[type]" class="h-3.5 w-3.5" />
				{{ __(type) }}
			</button>
		</div>

		<!-- Pickup from the branch (an order taken by phone): kitchen now, paid when they come. -->
		<div v-if="showOrderType && cartStore.effectiveOrderType === 'Takeaway'" class="flex items-center gap-1.5">
			<button
				type="button"
				class="flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold"
				:class="cartStore.pickup ? 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-700 dark:bg-amber-900/20 dark:text-amber-300' : 'border-border text-muted-foreground hover:bg-muted'"
				data-testid="pickup-toggle"
				@click="cartStore.setPickup(!cartStore.pickup, cartStore.pickupAt)"
			>
				🕒 {{ __("Pickup from the branch") }}
			</button>
			<input
				v-if="cartStore.pickup"
				type="time"
				class="rounded-lg border border-border bg-background px-2 py-1 text-xs"
				:value="timeOf(cartStore.pickupAt)"
				:title="__('When the customer comes')"
				data-testid="pickup-time"
				@change="onTime(($event.target as HTMLInputElement).value)"
			/>
		</div>

		<button
			v-if="tablesEnabled"
			type="button"
			class="flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold"
			:class="
				cartStore.xposTable
					? 'border-blue-300 bg-blue-50 text-blue-700 dark:border-blue-700 dark:bg-blue-900/20 dark:text-blue-300'
					: 'border-border text-muted-foreground hover:bg-muted'
			"
			data-testid="open-tables"
			@click="router.push('/tables')"
		>
			<LayoutGrid class="h-3.5 w-3.5" />
			<span v-if="cartStore.xposTable">{{ __("Table") }} {{ cartStore.xposTable }}</span>
			<span v-else>{{ __("Tables") }}</span>
		</button>
		<span
			v-else-if="cartStore.xposTable"
			class="rounded-lg border border-blue-300 bg-blue-50 px-2.5 py-1.5 text-xs font-semibold text-blue-700"
			>{{ __("Table") }} {{ cartStore.xposTable }}</span
		>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { Bike, LayoutGrid, ShoppingBag, UtensilsCrossed } from "lucide-vue-next";
import { useCartStore } from "@/stores/cartStore";
import { usePosStore } from "@/stores/posStore";
import { showInfo } from "@/services/api";
import { __ } from "@/lib/translate";
import { ORDER_TYPES, type OrderType } from "@/services/restaurant";

const cartStore = useCartStore();
const posStore = usePosStore();
const router = useRouter();

const icons: Record<OrderType, unknown> = {
	Takeaway: ShoppingBag,
	Delivery: Bike,
	"Dine In": UtensilsCrossed,
};

const profile = computed(() => (posStore.posProfile || {}) as Record<string, unknown>);
const flag = (v: unknown) => v === 1 || v === true || v === "1";
const tablesEnabled = computed(() => flag(profile.value.xpos_enable_tables));
const showOrderType = computed(
	() =>
		!cartStore.isReturnMode &&
		flag(profile.value.xpos_show_order_type ?? 1) &&
		(flag(profile.value.xpos_enable_kitchen) ||
			tablesEnabled.value ||
			flag(profile.value.xpos_show_order_type)),
);
const visible = computed(
	() => !cartStore.isReturnMode && (showOrderType.value || tablesEnabled.value || !!cartStore.xposTable),
);

/** "HH:MM" of a stored pickup time. */
function timeOf(at: string): string {
	const m = /(\d{2}):(\d{2})/.exec(String(at || "").split(" ")[1] || "");
	return m ? `${m[1]}:${m[2]}` : "";
}

/** The time the customer said: today, or tomorrow when it is already past (after midnight). */
function onTime(hm: string) {
	if (!hm) {
		cartStore.setPickup(true, "");
		return;
	}
	const [h, m] = hm.split(":").map(Number);
	const d = new Date();
	d.setHours(h, m, 0, 0);
	if (d.getTime() < Date.now() - 60 * 60 * 1000) d.setDate(d.getDate() + 1);
	const p = (n: number) => String(n).padStart(2, "0");
	cartStore.setPickup(true, `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(h)}:${p(m)}:00`);
}

function pickType(type: OrderType) {
	if (type === "Dine In" && tablesEnabled.value && !cartStore.xposTable) {
		cartStore.setOrderType(type);
		showInfo(__("Choose a table"));
		void router.push("/tables");
		return;
	}
	cartStore.setOrderType(type);
}
</script>
