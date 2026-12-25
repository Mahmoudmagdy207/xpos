<template>
	<div class="space-y-3">
		<p class="text-sm text-muted-foreground">{{ __("Each branch: a service charge on dine-in orders and a tax on the food, each one on or off. They show on the invoice; the tax is on the food only.") }}</p>
		<div v-for="b in rows" :key="b.branch" class="card space-y-2">
			<b>🏪 {{ b.branch }}</b>
			<div class="flex flex-wrap items-center gap-3">
				<label class="flex items-center gap-2"><input v-model="b.service_enabled" type="checkbox" :true-value="1" :false-value="0" :disabled="!canEdit" /> {{ __("Dine-in service charge") }}</label>
				<label class="flex items-center gap-1">
					<input v-model.number="b.service_rate" type="number" min="0" max="100" step="0.5" class="field w-20" :disabled="!canEdit || !b.service_enabled" /> %
				</label>
			</div>
			<div class="flex flex-wrap items-center gap-3">
				<label class="flex items-center gap-2"><input v-model="b.tax_enabled" type="checkbox" :true-value="1" :false-value="0" :disabled="!canEdit" /> {{ __("Tax on the food") }}</label>
				<label class="flex items-center gap-1">
					<input v-model.number="b.tax_rate" type="number" min="0" max="100" step="0.5" class="field w-20" :disabled="!canEdit || !b.tax_enabled" /> %
				</label>
			</div>
			<button v-if="canEdit" class="btn-primary !py-1 text-sm" :disabled="busy" @click="save(b)">💾 {{ __("Save") }}</button>
		</div>
		<p class="text-xs text-muted-foreground">{{ __("A cashier takes the service off an order only with the Jobs power \"Remove the dine-in service charge\" (or the approval of someone who has it); it shows in Reports > Discounts.") }}</p>
		<p v-if="error" class="rounded bg-red-50 p-2 text-sm text-red-700">{{ error }}</p>
	</div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { call, showSuccess } from "@/services/api";
import { __ } from "@/lib/translate";

type Row = Record<string, any>;
const rows = ref<Row[]>([]);
const canEdit = ref(false);
const busy = ref(false);
const error = ref("");

async function load() {
	try {
		const r = await call<{ branches: Row[]; can_edit: boolean }>("xpos.api.charges.get_branch_charges");
		rows.value = r?.branches || [];
		canEdit.value = !!r?.can_edit;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

async function save(b: Row) {
	busy.value = true;
	error.value = "";
	try {
		const r = await call<{ branches: Row[] }>("xpos.api.charges.save_branch_charges", { branch: b.branch, data: JSON.stringify(b) });
		rows.value = r?.branches || rows.value;
		showSuccess(__("Saved"));
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

onMounted(load);
</script>
