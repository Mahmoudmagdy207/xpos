<template>
	<Dialog :open="open" @update:open="(v) => !v && emit('close')">
		<DialogScrollContent class="max-w-lg">
			<DialogHeader>
				<DialogTitle class="flex items-center gap-2"><UtensilsCrossed class="h-5 w-5" /> {{ __("Staff meals") }}</DialogTitle>
				<DialogDescription>{{ __("Staff who clocked in. Hand over the meal; it leaves stock.") }}</DialogDescription>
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
					<Button size="sm" :disabled="busy === m.name" @click="give(m, 0)">
						<Loader2 v-if="busy === m.name" class="h-4 w-4 animate-spin" />
						{{ __("Handed over") }}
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
import { call, showError, showSuccess } from "@/services/api";
import { usePosStore } from "@/stores/posStore";
import __ from "@/lib/translate";

export interface StaffMeal {
	name: string;
	employee_name: string;
	item_name: string;
	qty: number;
}

const props = defineProps<{ open: boolean; meals: StaffMeal[] }>();
const emit = defineEmits<{ close: []; changed: [] }>();
const posStore = usePosStore();
const busy = ref("");

async function give(m: StaffMeal, skip: number) {
	busy.value = m.name;
	try {
		const args = { name: m.name, pos_profile: posStore.profileName, skip };
		try {
			await call("xpos.api.staff_meals.give", args);
		} catch (error) {
			const { isNetworkError } = await import("@/utils");
			const { isElectron } = await import("@/services/electronBridge");
			if (!isNetworkError(error) || !isElectron()) throw error;
			// No internet: recorded on this computer, sent when the server answers.
			const { queueAction } = await import("@/services/offlineActions");
			queueAction({ kind: "staff_meal", method: "xpos.api.staff_meals.give", args, label: m.employee_name });
		}
		if (!skip) showSuccess(__("{0}'s meal handed over", [m.employee_name]));
		emit("changed");
		if (props.meals.length <= 1) emit("close");
	} catch (e) {
		showError(e instanceof Error ? e.message : String(e));
	} finally {
		busy.value = "";
	}
}
</script>
