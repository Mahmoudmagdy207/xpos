<template>
	<button
		v-if="meals.length"
		type="button"
		class="h-8 px-3 flex items-center gap-1.5 rounded-lg bg-amber-100 text-amber-800 text-[13px] font-bold animate-pulse"
		@click="open = true"
	>
		🍽️ <span class="hidden sm:inline">{{ __("Staff meals") }}</span> ({{ meals.length }})
	</button>
	<StaffMealsDialog :open="open" :meals="meals" @close="open = false" @changed="load" />
</template>

<script setup lang="ts">
// Web and phone: who clocked in and has a meal waiting at the till (checked every minute).
import { onMounted, onUnmounted, ref, watch } from "vue";
import StaffMealsDialog, { type StaffMeal } from "@/components/dialogs/StaffMealsDialog.vue";
import { showSuccess } from "@/services/api";
import { usePosStore } from "@/stores/posStore";
import __ from "@/lib/translate";

const posStore = usePosStore();
const meals = ref<StaffMeal[]>([]);
const open = ref(false);
let timer: ReturnType<typeof setInterval> | undefined;
let loaded = false;

async function load() {
	// No till yet means no branch: wait for it, or every branch's meals would show.
	if (!posStore.isShiftOpen || !posStore.profileName) return;
	try {
		const before = new Set(meals.value.map((m) => m.name));
		// Offline: the last list read, with what was sent / taken off on this computer.
		const { loadMeals, mealsNow } = await import("@/services/staffMealOrders");
		meals.value = mealsNow(await loadMeals(posStore.profileName)).waiting;
		const fresh = meals.value.filter((m) => !before.has(m.name));
		if (loaded && fresh.length) showSuccess(__("{0} clocked in: {1}", [fresh[0].employee_name, fresh[0].item_name]));
		loaded = true;
	} catch {
		/* HR not installed or offline */
	}
}
onMounted(() => {
	load();
	timer = setInterval(load, 60000);
});
watch(() => posStore.profileName, () => {
	meals.value = [];
	loaded = false;
	load();
});
onUnmounted(() => clearInterval(timer));
</script>
