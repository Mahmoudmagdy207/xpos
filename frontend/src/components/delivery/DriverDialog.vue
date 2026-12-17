<template>
	<Dialog :open="open" @update:open="(val: boolean) => !val && emit('close')">
		<DialogScrollContent class="max-w-md p-0 gap-0 overflow-hidden" data-testid="driver-dialog">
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
						:disabled="busy"
						@click="emit('choose', d)"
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
					<Button class="w-full" :disabled="busy || !newName" @click="addAndChoose">
						<Loader2 v-if="busy" class="h-4 w-4 animate-spin" />
						{{ __("Add and send") }}
					</Button>
				</div>
			</div>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Bike, Loader2 } from "lucide-vue-next";
import { Dialog, DialogDescription, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { call, showError } from "@/services/api";
import __ from "@/lib/translate";

export interface Driver {
	name: string;
	driver_name: string;
	phone?: string;
	driver_type: "Shop" | "External";
}

const props = defineProps<{ open: boolean; busy?: boolean }>();
const emit = defineEmits<{ (e: "close"): void; (e: "choose", driver: Driver): void }>();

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

watch(
	() => props.open,
	async (open) => {
		if (!open) return;
		loading.value = true;
		try {
			drivers.value = (await call<Driver[]>("xpos.api.delivery.get_drivers")) || [];
		} catch (error) {
			showError(error instanceof Error ? error.message : String(error));
		} finally {
			loading.value = false;
		}
	},
	{ immediate: true },
);

async function addAndChoose() {
	try {
		const d = await call<Driver>("xpos.api.delivery.add_driver", {
			driver_name: newName.value,
			phone: newPhone.value,
			driver_type: newType.value,
		});
		newName.value = newPhone.value = "";
		emit("choose", d);
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	}
}
</script>
