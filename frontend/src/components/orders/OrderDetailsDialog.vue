<template>
	<div v-if="open" class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-2 sm:p-4" @click.self="close">
		<div class="flex max-h-[94dvh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl bg-card shadow-xl" data-testid="order-details">
			<!-- Header -->
			<div class="flex items-start gap-2 border-b border-border px-4 py-3">
				<div class="min-w-0 flex-1">
					<div class="flex flex-wrap items-center gap-2">
						<b class="text-base" dir="ltr">{{ order?.name || invoice }}</b>
						<span v-if="order?.order_type" class="rounded-full bg-muted px-2 py-0.5 text-xs">{{ __(order.order_type) }}</span>
						<span v-if="order?.table" class="rounded-full bg-muted px-2 py-0.5 text-xs">🪑 {{ order.table }}</span>
						<span v-if="order?.offline" class="rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-800">📴 {{ __("From this computer") }}</span>
					</div>
					<div v-if="order" class="mt-0.5 flex flex-wrap gap-x-3 text-xs text-muted-foreground">
						<span>👤 {{ order.customer_name || __("Unknown Customer") }}</span>
						<span dir="ltr">🕒 {{ order.posting_date }} {{ order.posting_time }}</span>
						<span v-if="order.cashier">🧑‍💼 {{ order.cashier }}</span>
						<span v-if="order.till">🖥 {{ order.till }}</span>
					</div>
				</div>
				<button class="rounded-lg px-2 py-1 text-lg leading-none hover:bg-muted" @click="close">✕</button>
			</div>

			<div class="min-h-0 flex-1 overflow-y-auto px-4 py-3">
				<p v-if="loading" class="py-10 text-center text-sm text-muted-foreground">{{ __("Loading...") }}</p>
				<p v-else-if="loadError" class="py-10 text-center text-sm text-red-600">{{ loadError }}</p>
				<template v-else-if="order">
					<!-- Items -->
					<table class="w-full text-sm">
						<thead>
							<tr class="border-b border-border text-xs text-muted-foreground">
								<th class="py-1 text-start font-normal">{{ __("Item") }}</th>
								<th class="py-1 text-center font-normal">{{ __("Qty") }}</th>
								<th v-if="!mode" class="py-1 text-end font-normal">{{ __("Price") }}</th>
								<th class="py-1 text-end font-normal">{{ __("Amount") }}</th>
								<th v-if="mode" class="py-1 text-center font-normal">{{ mode === "Free" ? __("Free") : __("Return") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="l in order.items" :key="key(l)" class="border-b border-dashed border-border/70 align-top" :class="left(l) <= 0 && mode ? 'opacity-50' : ''">
								<td class="py-1.5" :class="l.modifier_of ? 'ps-4 text-xs text-muted-foreground' : ''">
									{{ l.modifier_of ? "+ " : "" }}{{ l.item_name }}
									<div v-if="l.notes" class="text-xs text-amber-700">✎ {{ l.notes }}</div>
									<div v-if="l.returned" class="text-xs text-red-600">↩ {{ __("{0} returned before", [qtyText(l.returned)]) }}</div>
									<!-- back to the store, or waste -->
									<!-- A meal: each part of its recipe -->
									<div v-if="mode === 'Return' && (qty[key(l)] || 0) > 0 && l.parts?.length" class="mt-1 space-y-1 rounded-lg bg-muted/50 p-1.5">
										<div class="text-[11px] text-muted-foreground">{{ __("Its recipe: choose what goes back to the store") }}</div>
										<div v-for="pt in l.parts" :key="pt.item_code" class="flex flex-wrap items-center gap-1 text-xs">
											<span class="min-w-0 flex-1">{{ pt.item_name }} <span class="text-muted-foreground" dir="ltr">× {{ qtyText(Math.round(pt.qty * (qty[key(l)] || 0) * 1000) / 1000) }} {{ pt.uom }}</span></span>
											<button type="button" class="rounded-md border px-1.5 py-0.5" :class="partChoice(l, pt.item_code) === 'restock' ? 'border-green-600 bg-green-50 text-green-700 dark:bg-green-950/40' : 'border-border'" @click="setPart(l, pt.item_code, 'restock')">📦 {{ __("Back to the store") }}</button>
											<button type="button" class="rounded-md border px-1.5 py-0.5" :class="partChoice(l, pt.item_code) === 'waste' ? 'border-red-600 bg-red-50 text-red-700 dark:bg-red-950/40' : 'border-border'" @click="setPart(l, pt.item_code, 'waste')">🗑 {{ __("Waste") }}</button>
										</div>
									</div>
									<div v-else-if="mode === 'Return' && (qty[key(l)] || 0) > 0" class="mt-1 flex gap-1">
										<button type="button" class="rounded-md border px-2 py-0.5 text-xs" :class="action[key(l)] === 'restock' ? 'border-green-600 bg-green-50 text-green-700 dark:bg-green-950/40' : 'border-border'" @click="action[key(l)] = 'restock'">📦 {{ __("Back to the store") }}</button>
										<button type="button" class="rounded-md border px-2 py-0.5 text-xs" :class="action[key(l)] === 'waste' ? 'border-red-600 bg-red-50 text-red-700 dark:bg-red-950/40' : 'border-border'" @click="action[key(l)] = 'waste'">🗑 {{ __("Waste") }}</button>
									</div>
								</td>
								<td class="py-1.5 text-center">{{ qtyText(l.qty) }}</td>
								<td v-if="!mode" class="py-1.5 text-end" dir="ltr">{{ money(l.rate) }}</td>
								<td class="py-1.5 text-end" dir="ltr">{{ money(l.amount) }}</td>
								<td v-if="mode" class="py-1.5">
									<div v-if="left(l) > 0" class="flex items-center justify-center gap-1">
										<button type="button" class="h-7 w-7 rounded-md border border-border text-base leading-none disabled:opacity-30" :disabled="!(qty[key(l)] > 0)" @click="setQty(l, (qty[key(l)] || 0) - 1)">−</button>
										<span class="w-7 text-center font-bold">{{ qtyText(qty[key(l)] || 0) }}</span>
										<button type="button" class="h-7 w-7 rounded-md border border-border text-base leading-none disabled:opacity-30" :disabled="(qty[key(l)] || 0) >= left(l)" @click="setQty(l, (qty[key(l)] || 0) + 1)">＋</button>
									</div>
									<div v-else class="text-center text-xs text-muted-foreground">—</div>
								</td>
							</tr>
						</tbody>
					</table>

					<!-- Money -->
					<div v-if="!mode" class="mt-3 space-y-1 text-sm">
						<div v-if="order.discount" class="flex justify-between"><span>{{ __("Discount") }}</span><span dir="ltr">− {{ money(order.discount) }}</span></div>
						<div v-for="t in order.taxes" :key="t.label" class="flex justify-between"><span>{{ t.label }}</span><span dir="ltr">{{ money(t.amount) }}</span></div>
						<div class="flex justify-between border-t border-border pt-1 text-base font-bold"><span>{{ __("Total") }}</span><span dir="ltr">{{ money(order.grand_total) }}</span></div>
						<div v-for="p in order.payments" :key="p.mode" class="flex justify-between text-xs text-muted-foreground"><span>{{ __(p.mode) }}</span><span dir="ltr">{{ money(p.amount) }}</span></div>
						<div v-if="order.change" class="flex justify-between text-xs text-muted-foreground"><span>{{ __("Change") }}</span><span dir="ltr">{{ money(order.change) }}</span></div>
						<div v-if="order.refunded" class="flex justify-between text-sm font-semibold text-red-600"><span>{{ __("Paid back before") }}</span><span dir="ltr">− {{ money(order.refunded) }}</span></div>
					</div>

					<!-- Customer -->
					<div v-if="!mode && (order.contact?.xpos_delivery_address || order.contact?.xpos_contact_phone || order.contact?.contact_mobile)" class="mt-3 rounded-lg bg-muted/60 p-2 text-xs">
						<div v-if="order.contact.xpos_delivery_address">🏠 {{ order.contact.xpos_delivery_address }}</div>
						<div v-if="order.contact.xpos_contact_phone || order.contact.contact_mobile" dir="ltr" class="text-start">📞 {{ order.contact.xpos_contact_phone || order.contact.contact_mobile }}</div>
					</div>

					<!-- Earlier returns -->
					<div v-if="!mode && order.history.length" class="mt-3 space-y-1">
						<div class="text-xs font-bold text-muted-foreground">{{ __("Returns of this order") }}</div>
						<div v-for="(h, i) in order.history" :key="i" class="rounded-lg border border-red-200 p-2 text-xs dark:border-red-900">
							<div class="flex flex-wrap gap-x-2">
								<b>{{ h.kind === "Free" ? "🎁 " + __("Free") : "↩ " + __("Return") }}</b>
								<span>{{ h.user_name }}</span>
								<span dir="ltr">{{ h.at }}</span>
								<b class="ms-auto" dir="ltr">{{ money(h.refund_amount) }}</b>
							</div>
							<div class="text-muted-foreground">{{ h.items.map((x) => `${x.name} × ${qtyText(x.qty)}${x.action === "waste" ? " (" + __("Waste") + ")" : ""}`).join("، ") }}</div>
							<div v-if="h.reason" class="text-amber-700">✎ {{ h.reason }}</div>
						</div>
					</div>

					<!-- The return / free form -->
					<div v-if="mode" class="mt-3 space-y-3">
						<div class="flex flex-wrap gap-2">
							<button type="button" class="rounded-lg border border-border px-3 py-1 text-xs hover:bg-muted" @click="selectAll">{{ __("The whole order") }}</button>
							<button type="button" class="rounded-lg border border-border px-3 py-1 text-xs hover:bg-muted" @click="clearAll">{{ __("Clear") }}</button>
						</div>
						<label class="block text-sm">
							{{ __("Money back by") }}
							<select v-model="refundMode" class="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" data-testid="refund-source">
								<option v-for="sh in web ? sources.shifts || [] : []" :key="sh.name" :value="'shift:' + sh.name">💵 {{ __("Drawer of the shift of {0} · {1}", [sh.user_name, sh.till]) }}</option>
								<option v-for="m in modes" :key="m" :value="m">{{ !web && m === posStore.cashModeOfPayment ? "💵 " + __("Cash from the drawer") : m }}</option>
								<option value="__safe__">🔐 {{ __("Returns safe") }}</option>
								<option value="">{{ __("No money back") }}</option>
							</select>
						</label>
						<label class="block text-sm">
							{{ mode === "Free" ? __("Why is it free?") : needReason ? __("Why is it thrown away?") : __("Note (optional)") }}
							<textarea v-model="reason" rows="2" class="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" :placeholder="mode === 'Free' ? __('e.g. the order came cold') : ''" />
						</label>
						<div class="rounded-xl bg-muted/70 p-3 text-sm">
							<div class="flex items-center justify-between text-base font-bold">
								<span>{{ refundMode ? __("Back to the customer") : __("Value") }}</span>
								<span dir="ltr">{{ money(refund) }}</span>
							</div>
							<p v-if="refundMode === '__safe__'" class="mt-1 text-xs" :class="refund > (sources.safe?.balance || 0) ? 'text-red-600' : 'text-muted-foreground'">
								🔐 {{ __("Returns safe balance: {0}", [money(sources.safe?.balance || 0)]) }} · {{ __("the drawer does not change") }}
								<template v-if="refund > (sources.safe?.balance || 0)"><br />⚠ {{ __("Not enough in the returns safe: put money in it from the cash book.") }}</template>
							</p>
							<p v-else-if="refundMode.startsWith('shift:')" class="mt-1 text-xs text-muted-foreground">💵 {{ __("Taken from that shift's drawer: it shows in its closing and drawer count.") }}</p>
							<p v-else-if="web && refundMode" class="mt-1 text-xs text-muted-foreground">🌐 {{ __("Recorded outside any shift (no cashier drawer changes).") }}</p>
							<p v-else-if="refundMode && refundMode === posStore.cashModeOfPayment" class="mt-1 text-xs text-muted-foreground">💵 {{ oldShift ? __("Paid from this shift's drawer (the order is from an earlier shift: shown apart in the closing, not taken off this shift's sales).") : __("Paid from this shift's drawer.") }}</p>
							<p v-if="mode === 'Free' && powers.free_mode !== 'open' && !powers.owner" class="mt-1 text-xs text-amber-700">🎁 {{ powers.free_mode === "count" ? __("Free orders left for you: {0}", [qtyText(powers.free_left)]) : __("Free amount left for you: {0}", [money(powers.free_left)]) }}</p>
						</div>
						<p v-if="formError" class="text-sm text-red-600">{{ formError }}</p>
					</div>
				</template>
			</div>

			<!-- Footer -->
			<div v-if="order && !loading" class="flex flex-wrap items-center gap-2 border-t border-border px-4 py-3">
				<template v-if="!mode">
					<button v-if="powers.return" class="rounded-lg border border-amber-400 px-4 py-2 text-sm font-semibold text-amber-700 hover:bg-amber-50 disabled:opacity-40 dark:hover:bg-amber-950/40" :disabled="!canStart" @click="start('Return')">↩ {{ __("Return") }}</button>
					<button v-if="powers.free" class="rounded-lg border border-violet-400 px-4 py-2 text-sm font-semibold text-violet-700 hover:bg-violet-50 disabled:opacity-40 dark:hover:bg-violet-950/40" :disabled="!canStart || !freeLeft" @click="start('Free')">🎁 {{ __("Make it free") }}</button>
					<span v-if="blockText" class="text-xs text-muted-foreground">{{ blockText }}</span>
					<span v-else-if="actingAs && (powers.return || powers.free)" class="text-xs text-muted-foreground">👤 {{ __("In the name of {0}", [actingAs.full_name]) }}</span>
					<button class="ms-auto rounded-lg border border-border px-4 py-2 text-sm" @click="close">{{ __("Close") }}</button>
				</template>
				<template v-else>
					<button class="rounded-lg px-4 py-2 text-sm font-bold text-white disabled:opacity-40" :class="mode === 'Free' ? 'bg-violet-600' : 'bg-amber-600'" :disabled="busy || !refund && !anyQty" @click="confirm">
						{{ busy ? __("Saving...") : mode === "Free" ? __("Confirm free order") : __("Confirm return") }}
					</button>
					<button class="rounded-lg border border-border px-4 py-2 text-sm" :disabled="busy" @click="mode = null">{{ __("Back") }}</button>
				</template>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import __ from "@/lib/translate";
import { useMoney } from "@/composables/useMoney";
import { usePosStore } from "@/stores/posStore";
import { showError, showSuccess } from "@/services/api";
import { isNetworkError } from "@/utils";
import { loadOrder, loadSources, managerReturnPowers, myReturnPowers, refundFor, type ReturnSources, submitReturn, type OrderDetails, type OrderLine, type ReturnKind, type ReturnPowers } from "@/services/orderReturns";

const props = defineProps<{
	open: boolean;
	invoice: string;
	localData?: Record<string, any> | null;
	localId?: string;
	modes?: string[];
	web?: boolean;
	/** The manager / owner who opened the invoices: returns are done with their powers, in their name. */
	actingAs?: { user: string; full_name: string } | null;
}>();
const emit = defineEmits<{ (e: "close"): void; (e: "done"): void }>();

const { money } = useMoney();
const posStore = usePosStore();
const order = ref<OrderDetails | null>(null);
const loading = ref(false);
const loadError = ref("");
const powers = ref<ReturnPowers>({ return: false, hours: 0, free: false, free_mode: "count", free_left: 0, owner: false });
const mode = ref<ReturnKind | null>(null);
const qty = reactive<Record<string, number>>({});
const action = reactive<Record<string, "restock" | "waste">>({});
const partAction = reactive<Record<string, Record<string, "restock" | "waste">>>({});
const partChoice = (l: OrderLine, code: string) => partAction[key(l)]?.[code] || "waste";
function setPart(l: OrderLine, code: string, v: "restock" | "waste") {
	partAction[key(l)] = { ...(partAction[key(l)] || {}), [code]: v };
}
const refundMode = ref("");
const reason = ref("");
const busy = ref(false);
const formError = ref("");

const key = (l: OrderLine) => l.row || l.uid;
const left = (l: OrderLine) => Math.max(0, l.qty - l.returned);
const qtyText = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, ""));

const modes = computed(() => {
	if (props.web) return sources.value.modes || [];
	if (props.modes?.length) return props.modes;
	const list = posStore.paymentMethods.map((m) => m.mode_of_payment);
	return list.length ? list : [posStore.cashModeOfPayment];
});
const tooOld = computed(() => !!order.value && !powers.value.owner && powers.value.hours > 0 && order.value.age_hours > powers.value.hours);
const nothingLeft = computed(() => !!order.value && order.value.items.every((l) => left(l) <= 0));
const freeLeft = computed(() => powers.value.owner || powers.value.free_mode === "open" || powers.value.free_left > 0);
const canStart = computed(() => !tooOld.value && !nothingLeft.value);
const blockText = computed(() => {
	if (nothingLeft.value) return __("Everything in this order was returned.");
	if (tooOld.value) return __("This order is older than your job allows ({0} hours).", [qtyText(powers.value.hours)]);
	if (powers.value.free && !freeLeft.value) return __("You have no free orders left. Ask the owner.");
	return "";
});
const anyQty = computed(() => Object.values(qty).some((n) => n > 0));
const refund = computed(() => (order.value ? refundFor(order.value, qty) : 0));
const needReason = computed(
	() =>
		mode.value === "Free" ||
		(mode.value === "Return" &&
			order.value?.items.some((l) => (qty[key(l)] || 0) > 0 && (l.parts?.length ? l.parts.some((pt) => partChoice(l, pt.item_code) === "waste") : action[key(l)] === "waste"))),
);
const oldShift = computed(() => {
	const s = String(order.value?.shift || "");
	return !!s && s !== String(posStore.posOpeningShift?.name || "") && s !== serverShift.value;
});
const serverShift = ref("");
const sources = ref<ReturnSources>({ safe: { name: "", balance: 0 } });

watch(
	() => [props.open, props.invoice],
	async () => {
		if (!props.open) return;
		mode.value = null;
		order.value = null;
		loadError.value = "";
		loading.value = true;
		serverShift.value = await posStore.knownServerShift().catch(() => "");
		try {
			const [o, p] = await Promise.all([loadOrder(props.invoice, props.localData, props.localId), props.actingAs ? managerReturnPowers(props.actingAs.user) : myReturnPowers()]);
			order.value = o;
			powers.value = p;
			sources.value = await loadSources(o.name, !!props.web);
		} catch (error) {
			const msg = error instanceof Error ? error.message : String(error);
			loadError.value = msg === "__offline__" || isNetworkError(error) ? __("This order needs the internet (it was never opened on this computer).") : msg;
		} finally {
			loading.value = false;
		}
	},
	{ immediate: true },
);

function start(kind: ReturnKind) {
	if (!order.value) return;
	mode.value = kind;
	formError.value = "";
	reason.value = "";
	for (const k of Object.keys(qty)) delete qty[k];
	for (const k of Object.keys(partAction)) delete partAction[k];
	for (const l of order.value.items) {
		// Cooked food (a recipe) can't go back on the shelf; a closed can can.
		action[key(l)] = l.stock && !l.recipe ? "restock" : "waste";
	}
	const paid = order.value.payments[0]?.mode;
	if (props.web) {
		// From the web: an open shift's drawer of the branch if there is one, else the returns safe.
		const sh = sources.value.shifts?.[0];
		refundMode.value = paid && paid !== posStore.cashModeOfPayment && modes.value.includes(paid) ? paid : sh ? `shift:${sh.name}` : "__safe__";
	} else refundMode.value = paid && modes.value.includes(paid) ? paid : modes.value.includes(posStore.cashModeOfPayment) ? posStore.cashModeOfPayment : modes.value[0] || "";
	if (kind === "Free") selectAll();
}

function setQty(l: OrderLine, n: number) {
	const v = Math.max(0, Math.min(left(l), n));
	qty[key(l)] = v;
	// Its extras follow the item.
	if (!l.modifier_of && l.uid && order.value) {
		for (const m of order.value.items.filter((x) => x.modifier_of === l.uid)) {
			const share = l.qty ? (m.qty / l.qty) * v : 0;
			qty[key(m)] = Math.max(0, Math.min(left(m), Math.round(share * 100) / 100));
		}
	}
}
function selectAll() {
	for (const l of order.value?.items || []) qty[key(l)] = left(l);
}
function clearAll() {
	for (const k of Object.keys(qty)) qty[k] = 0;
}

async function confirm() {
	if (!order.value || !mode.value) return;
	formError.value = "";
	if (!anyQty.value) {
		formError.value = __("Choose what comes back.");
		return;
	}
	if (needReason.value && !reason.value.trim()) {
		formError.value = mode.value === "Free" ? __("Write why the order is free.") : __("Write why it is thrown away.");
		return;
	}
	if (mode.value === "Free" && !powers.value.owner && powers.value.free_mode === "amount" && refund.value > powers.value.free_left + 1e-6) {
		formError.value = __("More than the free amount left for you.");
		return;
	}
	busy.value = true;
	try {
		const sh = refundMode.value.startsWith("shift:") ? sources.value.shifts?.find((x) => `shift:${x.name}` === refundMode.value) : null;
		const res = await submitReturn({
			manager: props.actingAs?.user,
			kind: mode.value,
			order: order.value,
			qty: { ...qty },
			action: { ...action },
			partAction: JSON.parse(JSON.stringify(partAction)),
			mode: sh ? sh.cash_mode : refundMode.value,
			webShift: sh?.name,
			reason: reason.value.trim(),
		});
		showSuccess(res.queued ? __("Saved on this computer: it goes to the server when the internet is back.") : mode.value === "Free" ? __("The order is free now.") : __("The return is done."));
		emit("done");
		// Still "busy" here, so close() would refuse: the form stayed open with Confirm working.
		busy.value = false;
		close();
	} catch (error) {
		const msg = error instanceof Error ? error.message : String(error);
		formError.value = msg === "__offline__" ? __("This needs the internet.") : msg;
		showError(formError.value);
	} finally {
		busy.value = false;
	}
}

function close() {
	if (busy.value) return;
	emit("close");
}
</script>
