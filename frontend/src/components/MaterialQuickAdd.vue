<template>
	<span class="inline-block">
		<button v-if="!open" type="button" class="qa-btn" @click="start">＋ {{ __("New material") }}</button>
		<span v-else class="qa-box">
			<input ref="nameInput" v-model="name" class="qa-field" :placeholder="__('Material name, e.g. Chicken breast')" @keydown.enter.prevent="save" />
			<span class="flex flex-wrap gap-1">
				<button
					v-for="u in units"
					:key="u.uom"
					type="button"
					class="qa-chip"
					:class="uom === u.uom ? 'on' : ''"
					@click="uom = u.uom"
				>{{ u.label }}</button>
			</span>
			<span class="flex items-center gap-2">
				<button type="button" class="qa-save" :disabled="busy || !name.trim() || !uom" @click="save">{{ __("Add") }}</button>
				<button type="button" class="qa-btn" @click="open = false">{{ __("Cancel") }}</button>
				<span v-if="error" class="text-xs text-red-600">{{ error }}</span>
			</span>
		</span>
	</span>
</template>

<script setup lang="ts">
// "+ New material": a raw material with just a name and a unit, from the stock, purchases and
// recipe screens, so nobody has to go to the ERPNext item form.
import { nextTick, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";

export interface NewMaterial {
	item: string;
	item_name: string;
	uom: string;
	rate: number;
}

const emit = defineEmits<{ added: [m: NewMaterial] }>();

let unitsCache: { uom: string; label: string }[] | null = null;
const open = ref(false);
const name = ref("");
const uom = ref("");
const units = ref<{ uom: string; label: string }[]>([]);
const busy = ref(false);
const error = ref("");
const nameInput = ref<HTMLInputElement | null>(null);

async function start() {
	open.value = true;
	error.value = "";
	name.value = "";
	try {
		if (!unitsCache) unitsCache = (await call<{ uom: string; label: string }[]>("xpos.api.stock_simple.get_material_units")) || [];
		units.value = unitsCache;
		if (!uom.value) uom.value = units.value[0]?.uom || "";
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
	await nextTick();
	nameInput.value?.focus();
}

async function save() {
	if (!name.value.trim() || !uom.value) return;
	busy.value = true;
	error.value = "";
	try {
		const m = await call<NewMaterial>("xpos.api.stock_simple.add_material", { item_name: name.value.trim(), uom: uom.value });
		if (m) emit("added", m);
		open.value = false;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}
</script>

<style scoped>
.qa-btn { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; font-size: 13px; background: hsl(var(--card)); }
.qa-box { display: flex; flex-direction: column; gap: 6px; border: 1px dashed hsl(var(--border)); border-radius: 12px; padding: 8px; background: hsl(var(--muted)); }
.qa-field { border: 1px solid hsl(var(--border)); border-radius: 10px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; color: hsl(var(--foreground)); min-width: 220px; }
.qa-chip { border-radius: 999px; padding: 2px 10px; font-size: 13px; background: hsl(var(--background)); border: 1px solid hsl(var(--border)); }
.qa-chip.on { background: rgb(220 252 231); color: rgb(22 101 52); border-color: rgb(134 239 172); }
.qa-save { border-radius: 10px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 5px 14px; font-weight: 700; font-size: 14px; }
.qa-save:disabled { opacity: 0.45; }
</style>
