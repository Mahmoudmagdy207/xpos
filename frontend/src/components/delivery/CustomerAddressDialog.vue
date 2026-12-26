<template>
	<Dialog :open="open" @update:open="(v: boolean) => !v && emit('close')">
		<DialogScrollContent class="max-w-lg gap-0 p-0 max-h-[94dvh] overflow-y-auto" data-testid="customer-address-dialog">
			<DialogHeader class="border-b border-border px-5 pb-3 pt-5">
				<DialogTitle>🏠 {{ __("Delivery address") }} — {{ customerName }}</DialogTitle>
				<DialogDescription>{{ __("Choose one of the customer's addresses, or add a new one.") }}</DialogDescription>
			</DialogHeader>

			<div class="space-y-3 p-4">
				<p v-if="loading" class="text-sm text-muted-foreground">{{ __("Loading...") }}</p>
				<template v-else-if="!form">
					<button
						v-for="a in addresses"
						:key="a.name"
						class="block w-full rounded-xl border p-3 text-start hover:border-primary"
						:class="a.is_default ? 'border-primary bg-primary/5' : 'border-border'"
						data-testid="address-row"
						@click="choose(a)"
					>
						<div class="flex items-center gap-2 text-sm font-bold">
							{{ a.title || __("Address") }}
							<span v-if="a.location" class="text-xs font-normal text-emerald-700">📍 {{ __("on the map") }}</span>
							<span class="flex-1" />
							<span role="button" class="text-xs font-normal text-primary hover:underline" @click.stop="edit(a)">✎ {{ __("Edit") }}</span>
						</div>
						<div class="mt-1 text-sm text-muted-foreground" dir="auto">{{ a.text }}</div>
					</button>
					<p v-if="!addresses.length" class="text-sm text-muted-foreground">{{ __("No saved address yet.") }}</p>
					<button class="w-full rounded-xl border border-dashed border-primary p-3 text-sm font-semibold text-primary" data-testid="address-new" @click="edit(null)">
						＋ {{ __("New address") }}
					</button>
				</template>

				<!-- A new / changed address: clear parts, and its door on the map -->
				<div v-else class="space-y-2">
					<div class="grid grid-cols-2 gap-2">
						<input v-model.trim="form.title" class="field col-span-2" :placeholder="__('Name of the address (Home, Work…)')" />
						<input v-model.trim="form.area" class="field col-span-2" :placeholder="__('Area / compound')" data-testid="addr-area" />
						<input v-model.trim="form.street" class="field" :placeholder="__('Street')" />
						<input v-model.trim="form.building" class="field" :placeholder="__('Building')" data-testid="addr-building" />
						<input v-model.trim="form.floor" class="field" :placeholder="__('Floor')" />
						<input v-model.trim="form.apartment" class="field" :placeholder="__('Apartment')" />
						<input v-model.trim="form.landmark" class="field col-span-2" :placeholder="__('Landmark (e.g. next to the mosque)')" />
					</div>
					<button
						class="flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-sm font-semibold"
						:class="form.location ? 'border-emerald-300 bg-emerald-50 text-emerald-800' : 'border-border'"
						@click="showMap = true"
					>
						📍 {{ form.location ? __("Location set — change") : __("Customer's location on the map") }}
					</button>
					<p v-if="error" class="rounded-lg bg-red-50 p-2 text-sm text-red-700">{{ error }}</p>
					<div class="flex gap-2">
						<button class="flex-1 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground disabled:opacity-50" :disabled="busy || !filled" data-testid="addr-save" @click="save">
							{{ __("Save and use") }}
						</button>
						<button class="rounded-lg border px-4 py-2 text-sm" @click="form = null">{{ __("Back") }}</button>
					</div>
				</div>
			</div>
		</DialogScrollContent>
	</Dialog>
	<CustomerLocationDialog
		:open="showMap"
		:pos-profile="posProfile"
		:initial="form?.location || ''"
		@close="showMap = false"
		@picked="onPicked"
	/>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Dialog, DialogDescription, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import CustomerLocationDialog from "@/components/delivery/CustomerLocationDialog.vue";
import { call } from "@/services/api";
import { isNetworkError } from "@/utils";
import { queueAction } from "@/services/offlineActions";
import __ from "@/lib/translate";

export interface CustomerAddress {
	name: string;
	title: string;
	area: string;
	street: string;
	building: string;
	floor: string;
	apartment: string;
	landmark: string;
	location: string;
	text: string;
	is_default?: boolean;
}

const props = defineProps<{ open: boolean; customer: string; customerName?: string; posProfile: string }>();
const emit = defineEmits<{ close: []; chosen: [a: { text: string; location: string; name: string }] }>();

const addresses = ref<CustomerAddress[]>([]);
const loading = ref(false);
const busy = ref(false);
const error = ref("");
const showMap = ref(false);
const form = ref<Partial<CustomerAddress> | null>(null);
const filled = computed(() => !!form.value && ["area", "street", "building", "landmark"].some((k) => String((form.value as Record<string, unknown>)[k] || "").trim()));

/** The same line the server writes (for an address kept offline until it is sent). */
function textOf(a: Partial<CustomerAddress>): string {
	const parts: string[] = [];
	if (a.area) parts.push(a.area);
	if (a.street) parts.push(__("Street {0}", [a.street]));
	if (a.building) parts.push(__("Building {0}", [a.building]));
	if (a.floor) parts.push(__("Floor {0}", [a.floor]));
	if (a.apartment) parts.push(__("Flat {0}", [a.apartment]));
	let t = parts.join("، ");
	if (a.landmark) t += (t ? " — " : "") + __("Near {0}", [a.landmark]);
	return t;
}

async function load() {
	loading.value = true;
	error.value = "";
	form.value = null;
	addresses.value = ((await call<CustomerAddress[]>("xpos.api.customer_addresses.get_customer_addresses", { customer: props.customer }).catch(() => [])) || []) as CustomerAddress[];
	loading.value = false;
	if (!addresses.value.length) edit(null);
}

function edit(a: CustomerAddress | null) {
	error.value = "";
	form.value = a ? { ...a } : { title: "", area: "", street: "", building: "", floor: "", apartment: "", landmark: "", location: "" };
}

function choose(a: CustomerAddress) {
	emit("chosen", { text: a.text, location: a.location || "", name: a.name });
	void call("xpos.api.customer_addresses.use_customer_address", { customer: props.customer, name: a.name }).catch(() => undefined);
}

function onPicked(location: string) {
	showMap.value = false;
	if (form.value) form.value.location = location;
}

async function save() {
	if (!form.value || !filled.value) return;
	busy.value = true;
	error.value = "";
	const a = form.value;
	const args = { customer: props.customer, address: JSON.stringify(a), make_default: 1 };
	try {
		const r = await call<{ name: string; text: string; location: string }>("xpos.api.customer_addresses.save_customer_address", args);
		emit("chosen", { text: r.text, location: r.location || "", name: r.name });
	} catch (e) {
		if (isNetworkError(e)) {
			// No internet: used on this order now, kept on the customer when the connection returns.
			queueAction({ kind: "address_save", method: "xpos.api.customer_addresses.save_customer_address", args, label: props.customerName || props.customer } as never);
			emit("chosen", { text: textOf(a), location: a.location || "", name: a.name || "" });
		} else error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

watch(
	() => props.open,
	(o) => {
		if (o) void load();
	},
);
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 8px 10px; font-size: 14px; width: 100%; }
</style>
