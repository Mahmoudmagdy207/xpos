<template>
	<Dialog :open="open" @update:open="(val: boolean) => !val && emit('close')">
		<DialogScrollContent class="max-w-md p-0 gap-0 max-h-[94dvh] overflow-y-auto" data-testid="driver-dialog">
			<DialogHeader class="px-5 pt-5 pb-3 border-b border-border">
				<DialogTitle class="flex items-center gap-2">
					<Bike class="h-5 w-5 text-primary" />
					{{ __("Out with a driver") }}
				</DialogTitle>
				<DialogDescription>
					{{ __("The order stays unpaid until the driver comes back and you settle it.") }}
				</DialogDescription>
			</DialogHeader>

			<div class="p-4 space-y-3">
				<!-- The driver needs these: filled from the customer, editable, required. -->
				<div class="rounded-xl bg-muted/60 p-3 space-y-2">
					<div class="text-sm font-bold">{{ customerName || __("Customer") }}</div>
					<input
						v-model.trim="phone"
						dir="ltr"
						:placeholder="__('Phone')"
						class="w-full rounded-lg border bg-background px-3 py-2"
						:class="phone ? 'border-border' : 'border-destructive'"
					/>
					<textarea
						v-model.trim="address"
						rows="2"
						:placeholder="__('Address')"
						class="w-full rounded-lg border bg-background px-3 py-2"
						:class="address ? 'border-border' : 'border-destructive'"
					/>
					<input
						v-model.trim="location"
						dir="ltr"
						:placeholder="__('Location link from WhatsApp (optional)')"
						class="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
					/>
					<label class="flex items-center justify-between gap-2 text-sm">
						<span>{{ __("Payment") }}</span>
						<select v-model="prepaid" class="rounded-lg border border-border bg-background px-2 py-1.5 text-sm">
							<option value="">{{ __("Unpaid – the driver collects") }}</option>
							<option v-for="m in onlineMethods" :key="m.mode" :value="m.mode">
								{{ __("Paid before leaving") }}: {{ __(m.mode) }}
							</option>
						</select>
					</label>
					<p v-if="!contactOk" class="text-xs font-medium text-destructive">
						{{ __("Write the phone and the address to send the order.") }}
					</p>
					<!-- The receipt that goes with the driver: the notes on it only if the cashier says so. -->
					<label v-if="hasNotes" class="flex items-center gap-2 text-sm" data-testid="driver-print-notes">
						<input v-model="printNotes" type="checkbox" />
						🖨 {{ __("Print with the notes") }}
					</label>
				</div>
				<input
					v-model="search"
					:placeholder="__('Search drivers')"
					class="w-full rounded-lg border border-border bg-background px-3 py-2"
				/>
				<p v-if="loading" class="text-sm text-muted-foreground">{{ __("Loading...") }}</p>
				<div v-else class="max-h-64 overflow-y-auto space-y-1.5">
					<button
						v-for="d in filtered"
						:key="d.name"
						class="w-full flex items-center justify-between rounded-lg border border-border px-3 py-2.5 text-start hover:bg-muted disabled:opacity-50"
						:disabled="busy || !contactOk"
						@click="choose(d)"
					>
						<span>
							<span class="font-semibold">{{ d.driver_name }}</span>
							<span v-if="d.phone" class="ms-2 text-xs text-muted-foreground" dir="ltr">{{ d.phone }}</span>
						</span>
						<span
							class="rounded-full px-2 py-0.5 text-[11px] font-bold"
							:class="d.driver_type === 'External' ? 'bg-amber-100 text-amber-800' : 'bg-primary/10 text-primary'"
						>
							{{ d.driver_type === "External" ? __("External") : __("Shop driver") }}
						</span>
					</button>
					<p v-if="!filtered.length" class="text-sm text-muted-foreground">{{ __("No drivers yet. Add today's driver below.") }}</p>
				</div>

				<div class="rounded-xl border border-dashed border-border p-3 space-y-2">
					<div class="text-sm font-bold">{{ __("New driver") }}</div>
					<input v-model.trim="newName" :placeholder="__('Name')" class="w-full rounded-lg border border-border bg-background px-3 py-2" />
					<input v-model.trim="newPhone" dir="ltr" :placeholder="__('Phone')" class="w-full rounded-lg border border-border bg-background px-3 py-2" />
					<div class="flex gap-2 text-sm">
						<label class="flex flex-1 items-center gap-2 rounded-lg border border-border px-3 py-2" :class="newType === 'Shop' && 'border-primary bg-primary/5'">
							<input v-model="newType" type="radio" value="Shop" /> {{ __("Shop driver") }}
						</label>
						<label class="flex flex-1 items-center gap-2 rounded-lg border border-border px-3 py-2" :class="newType === 'External' && 'border-primary bg-primary/5'">
							<input v-model="newType" type="radio" value="External" /> {{ __("External") }}
						</label>
					</div>
					<p class="text-xs text-muted-foreground">
						{{ newType === "External" ? __("The driver keeps the delivery fee.") : __("The delivery fee goes to the shop.") }}
					</p>
					<Button class="w-full" :disabled="busy || !newName || !contactOk" @click="addAndChoose">
						<Loader2 v-if="busy" class="h-4 w-4 animate-spin" />
						{{ __("Add and send") }}
					</Button>
				</div>
			</div>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { cleanAddress } from "@/services/receiptTemplate";
import { computed, ref, watch } from "vue";
import { Bike, Loader2 } from "lucide-vue-next";
import { Dialog, DialogDescription, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { call, showError } from "@/services/api";
import { addDriverOffline, cachedDrivers, cachedMethods, keepDrivers, keepMethods } from "@/services/offlineDrivers";
import { isNetworkError } from "@/utils";
import { useOfflineStore } from "@/stores/offlineStore";
import __ from "@/lib/translate";

export interface Driver {
	name: string;
	driver_name: string;
	phone?: string;
	driver_type: "Shop" | "External";
}

const props = defineProps<{
	open: boolean;
	busy?: boolean;
	customer?: string;
	customerName?: string;
	posProfile?: string;
	/** From the order itself (web orders): wins over the customer's saved details. */
	initial?: { phone?: string; address?: string; location?: string } | null;
	/** The order or an item has a note ("print with the notes" shows). */
	hasNotes?: boolean;
}>();
const emit = defineEmits<{
	(e: "close"): void;
	(e: "choose", driver: Driver, contact: { phone: string; address: string; prepaid?: string; location?: string; printNotes?: boolean }): void;
}>();

const phone = ref("");
const address = ref("");
const prepaid = ref("");
const location = ref("");
const printNotes = ref(false);
const onlineMethods = ref<{ mode: string; type: string }[]>([]);
const contactOk = computed(() => !!phone.value && !!address.value);
function choose(d: Driver) {
	if (!contactOk.value) return;
	emit("choose", d, {
		phone: phone.value,
		address: address.value,
		prepaid: prepaid.value || undefined,
		location: location.value || undefined,
		printNotes: printNotes.value,
	});
}

const drivers = ref<Driver[]>([]);
const loading = ref(false);
const search = ref("");
const newName = ref("");
const newPhone = ref("");
const newType = ref<"Shop" | "External">("Shop");

const filtered = computed(() => {
	const q = search.value.trim();
	return q ? drivers.value.filter((d) => d.driver_name.includes(q) || (d.phone || "").includes(q)) : drivers.value;
});

const offlineStore = useOfflineStore();

watch(
	() => props.open,
	async (open) => {
		if (!open) return;
		loading.value = true;
		phone.value = address.value = prepaid.value = location.value = "";
		printNotes.value = false;
		if (props.posProfile) {
			call<{ mode: string; type: string }[]>("xpos.api.delivery.get_payment_methods", { pos_profile: props.posProfile })
				.then((ms) => {
					keepMethods(props.posProfile!, ms || []);
					onlineMethods.value = (ms || []).filter((m) => m.type !== "Cash");
				})
				// No internet: the methods this till keeps (paid online works offline too).
				.catch(() => (onlineMethods.value = cachedMethods(props.posProfile!).filter((m) => m.type !== "Cash")));
		}
		const useCache = () => {
			drivers.value = props.posProfile ? (cachedDrivers(props.posProfile) as never) : [];
			phone.value = props.initial?.phone || "";
			address.value = cleanAddress(props.initial?.address || "");
			location.value = props.initial?.location || "";
			// The customer's phone and address as this computer keeps them.
			if (props.customer && window.electronAPI?.db?.getCustomer) {
				void window.electronAPI.db
					.getCustomer(props.customer)
					.then((c) => {
						const row = (c || {}) as { mobile_no?: string; xpos_delivery_address?: string; xpos_delivery_location?: string };
						if (!phone.value) phone.value = row.mobile_no || "";
						if (!address.value) address.value = cleanAddress(row.xpos_delivery_address);
						// Its place on the map (the QR code on the receipt).
						if (!location.value) location.value = row.xpos_delivery_location || "";
					})
					.catch(() => undefined);
			}
		};
		// No internet: straight to the drivers this till keeps, without waiting on the server.
		if (!navigator.onLine || !offlineStore.isOnline) {
			useCache();
			loading.value = false;
			return;
		}
		try {
			const [list, contact] = await Promise.all([
				call<Driver[]>("xpos.api.delivery.get_drivers", { pos_profile: props.posProfile }),
				props.customer
					? call<{ phone: string; address: string; location?: string }>("xpos.api.delivery.get_customer_contact", { customer: props.customer })
					: Promise.resolve({ phone: "", address: "", location: "" }),
			]);
			drivers.value = list || [];
			if (props.posProfile) keepDrivers(props.posProfile, drivers.value as never);
			phone.value = props.initial?.phone || contact?.phone || "";
			address.value = cleanAddress(props.initial?.address || contact?.address || "");
			location.value = props.initial?.location || contact?.location || "";
		} catch (error) {
			const kept = props.posProfile ? cachedDrivers(props.posProfile) : [];
			if ((isNetworkError(error) || !navigator.onLine) && props.posProfile) {
				// No internet: the drivers this till last saw (shop drivers can still go out).
				useCache();
			} else if (kept.length && !offlineStore.isOnline) {
				useCache();
			} else showError(error instanceof Error ? error.message : String(error));
		} finally {
			loading.value = false;
		}
	},
	{ immediate: true },
);

async function addAndChoose() {
	// No internet: kept on this computer and used at once; added on the server later.
	const offlineAdd = () => {
		const d = addDriverOffline(props.posProfile || "", newName.value, newPhone.value, newType.value);
		newName.value = newPhone.value = "";
		choose(d as never);
	};
	if (!newName.value.trim()) {
		showError(__("Write the driver's name."));
		return;
	}
	if ((!navigator.onLine || !offlineStore.isOnline) && props.posProfile) return offlineAdd();
	try {
		const d = await call<Driver>("xpos.api.delivery.add_driver", {
			driver_name: newName.value,
			phone: newPhone.value,
			driver_type: newType.value,
			pos_profile: props.posProfile,
		});
		newName.value = newPhone.value = "";
		choose(d);
	} catch (error) {
		if (isNetworkError(error) && props.posProfile) return offlineAdd();
		showError(error instanceof Error ? error.message : String(error));
	}
}
</script>
