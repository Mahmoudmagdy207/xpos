<template>
	<Dialog :open="open" @update:open="(v) => !v && emit('close')">
		<DialogScrollContent class="max-w-lg">
			<DialogHeader>
				<DialogTitle class="flex items-center gap-2"><UtensilsCrossed class="h-5 w-5" /> {{ __("Staff meals") }}</DialogTitle>
				<DialogDescription>{{ __("Staff who clocked in. Send the meal to the kitchen: it goes to the active orders until it is handed over.") }}</DialogDescription>
			</DialogHeader>
			<div v-if="!meals.length" class="rounded-lg bg-muted p-4 text-center text-sm text-muted-foreground">
				{{ __("No meals waiting.") }}
			</div>
			<div v-for="m in meals" :key="m.name" class="flex items-center justify-between gap-3 rounded-xl border p-3">
				<div>
					<div class="font-bold">{{ m.employee_name }}</div>
					<div class="text-sm text-muted-foreground">🍽️ {{ m.item_name }} <span v-if="m.qty > 1">× {{ m.qty }}</span></div>
				</div>
				<div class="flex gap-2">
					<!-- Bought from outside: nothing for the kitchen to make, handed over now. -->
					<Button v-if="m.source === 'Outside'" size="sm" variant="outline" :disabled="busy === m.name" data-testid="meal-give-now" @click="giveNow(m)">
						<Loader2 v-if="busy === m.name" class="h-4 w-4 animate-spin" />
						🤝 {{ __("Hand over") }}
					</Button>
					<Button v-else size="sm" :disabled="busy === m.name" data-testid="meal-send-kitchen" @click="send(m)">
						<Loader2 v-if="busy === m.name" class="h-4 w-4 animate-spin" />
						🍳 {{ __("Send to the kitchen") }}
					</Button>
				</div>
			</div>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { Loader2, UtensilsCrossed } from "lucide-vue-next";
import { Dialog, DialogDescription, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { showError, showSuccess } from "@/services/api";
import { usePosStore } from "@/stores/posStore";
import { useAuthStore } from "@/stores/authStore";
import type { ServerMeal } from "@/services/staffMealOrders";
import __ from "@/lib/translate";

export type StaffMeal = ServerMeal;

const props = defineProps<{ open: boolean; meals: StaffMeal[] }>();
const emit = defineEmits<{ close: []; changed: [] }>();
const posStore = usePosStore();
const authStore = useAuthStore();
const busy = ref("");

/** A meal bought from outside: handed over at once (one leaves stock). Needs the internet. */
async function giveNow(m: StaffMeal) {
	if (!posStore.posOpeningShift?.name) {
		showError(__("Open a shift first."));
		return;
	}
	busy.value = m.name;
	try {
		const { giveWaitingMeal } = await import("@/services/staffMealOrders");
		await giveWaitingMeal(posStore.posProfile as never, String(posStore.posOpeningShift.name), m);
		showSuccess(__("{0}'s meal handed over", [m.employee_name]));
		emit("changed");
		if (props.meals.length <= 1) emit("close");
	} catch (e) {
		showError(e instanceof Error ? e.message : String(e));
		emit("changed"); // taken by another till: the list is read again
	} finally {
		busy.value = "";
	}
}

/** Kitchen paper (and screens) now; an active order until it is handed over. Needs the internet. */
async function send(m: StaffMeal) {
	if (!posStore.posOpeningShift?.name) {
		showError(__("Open a shift first."));
		return;
	}
	busy.value = m.name;
	try {
		const { sendMeal } = await import("@/services/staffMealOrders");
		await sendMeal(posStore.posProfile as never, String(posStore.posOpeningShift.name), m, authStore.userFullName);
		showSuccess(__("{0}'s meal sent to the kitchen (Active orders)", [m.employee_name]));
		emit("changed");
		if (props.meals.length <= 1) emit("close");
	} catch (e) {
		showError(e instanceof Error ? e.message : String(e));
		emit("changed"); // taken by another till: the list is read again
	} finally {
		busy.value = "";
	}
}
</script>
