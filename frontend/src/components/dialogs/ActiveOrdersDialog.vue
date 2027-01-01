<template>
	<Dialog :open="cartStore.showActiveOrders" @update:open="(v: boolean) => !v && close()">
		<DialogScrollContent class="max-w-2xl p-0 gap-0 overflow-hidden" data-testid="active-orders-dialog">
			<DialogHeader class="px-5 pt-5 pb-3 border-b border-border">
				<DialogTitle class="flex items-center gap-2">
					<ListOrdered class="h-5 w-5 text-primary" />
					{{ __("Active orders") }}
					<span class="text-sm font-normal text-muted-foreground">({{ shown.length }})</span>
				</DialogTitle>
				<DialogDescription>
					{{ __("Dine-in and delivery orders placed and not paid yet, and the online orders taken. Open one to add to it, pay it or send it out.") }}
				</DialogDescription>
				<div class="flex flex-wrap gap-1 pt-2">
					<button
						v-for="f in FILTERS"
						:key="f.id"
						class="rounded-lg px-3 py-1 text-sm"
						:class="filter === f.id ? 'bg-primary text-primary-foreground' : 'bg-muted'"
						@click="filter = f.id"
					>
						{{ f.icon }} {{ __(f.label) }}
					</button>
					<span v-if="!online" class="ms-auto self-center text-xs text-amber-700">📴 {{ __("No internet: the orders as last seen, plus those kept on this computer") }}</span>
				</div>
			</DialogHeader>

			<div class="max-h-[60vh] overflow-y-auto p-4 space-y-2">
				<p v-if="loading" class="text-sm text-muted-foreground">{{ __("Loading...") }}</p>
				<p v-else-if="!shown.length" class="rounded-lg bg-muted p-4 text-center text-sm text-muted-foreground">
					{{ __("No active orders.") }}
				</p>
				<button
					v-for="o in shown"
					:key="o.name"
					class="w-full rounded-xl border border-border p-3 text-start hover:border-primary/50"
					:disabled="opening"
					@click="open(o)"
				>
					<div class="flex flex-wrap items-center gap-2">
						<span class="text-lg">{{ icon(o) }}</span>
						<b v-if="o.xpos_table">{{ tableLabel(o.xpos_table) }}</b>
						<b v-else>{{ o.customer_name }}</b>
						<span v-if="o.xpos_table && o.customer_name" class="text-sm text-muted-foreground">· {{ o.customer_name }}</span>
						<span v-if="o.xpos_source === 'WhatsApp'" class="rounded bg-green-100 px-1.5 text-xs text-green-800">🌐 {{ __("Online orders") }}</span>
						<span v-if="o.local && !o.staff_meal" class="rounded bg-amber-100 px-1.5 text-xs text-amber-800">📴 {{ __("On this computer") }}</span>
						<span v-if="o.staff_meal" class="text-sm text-muted-foreground">· {{ o.staff_meal.item_name }} × {{ o.staff_meal.qty }}</span>
						<span v-if="o.staff_meal" class="ms-auto rounded bg-emerald-100 px-1.5 text-xs text-emerald-800">{{ __("No money") }}</span>
						<span v-else class="ms-auto font-bold">{{ money(o.grand_total) }}</span>
					</div>
					<div v-if="isPickup(o)" class="mt-1 text-xs font-semibold text-amber-700">
						🕒 {{ pickupText(o) || __("Pickup from the branch") }}
						<span v-if="o.scheduled" class="ms-1 rounded bg-violet-100 px-1.5 text-violet-800">{{ __("Scheduled: not in the kitchen yet") }}</span>
					</div>
					<div class="mt-1 flex flex-wrap gap-2 text-xs text-muted-foreground">
						<span v-if="o.xpos_contact_phone" dir="ltr">📞 {{ o.xpos_contact_phone }}</span>
						<span v-if="o.xpos_delivery_address">{{ o.xpos_delivery_address }}</span>
						<span class="ms-auto" :class="minutes(o) >= 45 ? 'text-red-600 font-semibold' : ''">⏱ {{ __("{0} min", [minutes(o)]) }}</span>
						<span
							v-if="o.staff_meal"
							role="button"
							class="rounded border border-emerald-300 bg-emerald-50 px-2 font-semibold text-emerald-700 hover:bg-emerald-100"
							data-testid="meal-handed-over"
							@click.stop="handOver(o)"
						>
							✓ {{ __("Handed over") }}
						</span>
						<span
							v-if="isPickup(o) && !o.local && !o.scheduled"
							role="button"
							class="rounded border border-emerald-300 bg-emerald-50 px-2 font-semibold text-emerald-700 hover:bg-emerald-100"
							data-testid="pickup-ready"
							@click.stop="markReady(o)"
						>
							✅ {{ __("Ready") }}
						</span>
						<span
							role="button"
							class="rounded border border-red-200 px-2 text-red-600 hover:bg-red-50"
							data-testid="delete-active-order"
							@click.stop="askDelete(o)"
						>
							🗑 {{ __("Delete") }}
						</span>
					</div>
				</button>
			</div>
		</DialogScrollContent>
	</Dialog>
	<ApprovalDialog
		:open="!!deleting"
		action="delete"
		:invoice="deleting?.name || ''"
		:title="__('Delete the active order')"
		@close="deleting = null"
		@approved="doDelete"
	/>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { ListOrdered } from "lucide-vue-next";
import { Dialog, DialogDescription, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { call, showError, showSuccess } from "@/services/api";
import ApprovalDialog from "@/components/dialogs/ApprovalDialog.vue";
import { deleteActiveOrder, type Approval } from "@/services/activeApproval";
import { useAuthStore } from "@/stores/authStore";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { fetchActiveOrders, type ActiveOrder } from "@/services/activeOrders";
import { useCartStore } from "@/stores/cartStore";
import { usePosStore } from "@/stores/posStore";
import { isOnline } from "@/utils";
import { useRouter } from "vue-router";
import __ from "@/lib/translate";

const cartStore = useCartStore();
const router = useRouter();
const authStore = useAuthStore();
const posStore = usePosStore();
const FILTERS = [
	{ id: "all", label: "All", icon: "📋" },
	{ id: "Dine In", label: "Dine in", icon: "🪑" },
	{ id: "Delivery", label: "Delivery", icon: "🛵" },
	{ id: "pickup", label: "Pickup from the branch", icon: "🕒" },
	{ id: "online", label: "Online orders", icon: "🌐" },
];
const filter = ref("all");
const orders = ref<ActiveOrder[]>([]);
const loading = ref(false);
const opening = ref(false);
const online = ref(isOnline());
const nowMs = ref(Date.now());
let timer: ReturnType<typeof setInterval> | null = null;

const money = (v: number) => formatWithGivenSymbol(posStore.invoiceCurrency, Number(v || 0));
// A table named "Table 1" is not shown as "Table Table 1".
const tableLabel = (t: string) => (/^\d+$/.test(String(t).trim()) ? `${__("Table")} ${t}` : t);
/** Pickup ready (no kitchen screen): the customer is told on WhatsApp. */
async function markReady(o: ActiveOrder) {
	try {
		const r = await call<{ result: string }>("xpos.api.wa_receipts.mark_ready", { invoice: o.name, pos_profile: posStore.profileName });
		const said: Record<string, string> = {
			sent: __("The customer was told the order is ready"),
			off: __("WhatsApp messages for this are off"),
			no_phone: __("This order has no customer number"),
			failed: __("The message didn't go out"),
		};
		(r?.result === "sent" ? showSuccess : showError)(said[r?.result || ""] || __("Nothing to send for this order"));
	} catch (e) {
		showError(e instanceof Error ? e.message : __("The message didn't go out"));
	}
}
const isPickup = (o: ActiveOrder) => !!Number(o.xpos_pickup || 0) && o.xpos_order_type === "Takeaway";
const icon = (o: ActiveOrder) => (o.staff_meal ? "🍽️" : o.xpos_order_type === "Delivery" ? "🛵" : isPickup(o) ? "🕒" : o.xpos_table || o.xpos_order_type === "Dine In" ? "🪑" : "🛍");
/** "9:30 PM" of the pickup time, and the minutes until it (negative: late). */
function pickupText(o: ActiveOrder): string {
	const t = Date.parse(String(o.xpos_pickup_at || "").replace(" ", "T"));
	if (!Number.isFinite(t)) return "";
	const left = Math.round((t - nowMs.value) / 60000);
	const at = new Date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
	return left >= 0 ? __("Comes at {0} (in {1} min)", [at, left]) : __("Was due at {0} ({1} min late)", [at, -left]);
}
function minutes(o: ActiveOrder): number {
	const t = Date.parse(String(o.creation || "").replace(" ", "T"));
	return Number.isFinite(t) ? Math.max(0, Math.round((nowMs.value - t) / 60000)) : 0;
}

const shown = computed(() =>
	orders.value.filter((o) =>
		filter.value === "all"
			? true
			: filter.value === "online"
				? o.xpos_source === "WhatsApp"
				: filter.value === "pickup"
				? isPickup(o)
				: filter.value === "Dine In"
					? o.xpos_order_type === "Dine In" || !!o.xpos_table
					: o.xpos_order_type === filter.value,
	),
);

async function load() {
	loading.value = true;
	online.value = isOnline();
	try {
		orders.value = await fetchActiveOrders(posStore.profileName || "");
	} finally {
		loading.value = false;
	}
}

async function open(o: ActiveOrder) {
	if (o.staff_meal) return; // handed over or taken off with its own buttons
	if (!cartStore.isEmpty && cartStore.currentDraftName !== o.name) {
		showError(__("Place or clear the order on the cart first."));
		return;
	}
	opening.value = true;
	try {
		const ok = await cartStore.loadDraftInvoice(o.name);
		if (!ok) {
			showError(
				isOnline()
					? __("Could not open the order.")
					: __("This order was not read on this computer before the internet dropped; it opens when it is back."),
			);
			return;
		}
		close();
		// Opened from another page (orders, tables...): the order shows on the sale screen.
		if (router.currentRoute.value.path !== "/pos") void router.push("/pos");
	} finally {
		opening.value = false;
	}
}

const deleting = ref<ActiveOrder | null>(null);
function askDelete(o: ActiveOrder) {
	if (!o.staff_meal && cartStore.currentDraftName === o.name) {
		showError(__("Close the order on the cart first."));
		return;
	}
	deleting.value = o;
}
async function doDelete(a: Approval) {
	const o = deleting.value;
	deleting.value = null;
	if (!o) return;
	if (o.staff_meal) {
		try {
			const { returnMeal } = await import("@/services/staffMealOrders");
			await returnMeal(posStore.posProfile as never, String(posStore.posOpeningShift?.name || ""), o.staff_meal, a, authStore.userFullName);
			showSuccess(__("{0}'s meal taken off (approved by {1}): it waits at the till again.", [o.staff_meal.employee_name, a.approver_name]));
			await load();
		} catch (e) {
			showError(e instanceof Error ? e.message : String(e));
		}
		return;
	}
	try {
		const { table } = await deleteActiveOrder(posStore.posProfile as never, o, a, authStore.userFullName);
		if (table) void import("@/services/lanTables").then(({ announceTable }) => announceTable(table, "Free", o.name));
		showSuccess(__("Order deleted (approved by {0}).", [a.approver_name]));
		await load();
	} catch (e) {
		showError(e instanceof Error ? e.message : String(e));
	}
}

async function handOver(o: ActiveOrder) {
	if (!o.staff_meal || opening.value) return;
	opening.value = true;
	try {
		const { deliverMeal } = await import("@/services/staffMealOrders");
		await deliverMeal(posStore.posProfile as never, String(posStore.posOpeningShift?.name || ""), o.staff_meal);
		showSuccess(__("{0}'s meal handed over", [o.staff_meal.employee_name]));
		await load();
	} catch (e) {
		showError(e instanceof Error ? e.message : String(e));
	} finally {
		opening.value = false;
	}
}

function close() {
	cartStore.showActiveOrders = false;
}

onMounted(() => {
	void load();
	timer = setInterval(() => {
		nowMs.value = Date.now();
		void load();
	}, 30000);
});
onBeforeUnmount(() => timer && clearInterval(timer));
</script>
