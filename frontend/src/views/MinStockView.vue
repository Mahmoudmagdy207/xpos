<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">📦 {{ __("Minimum stock") }}</div>
			<select v-if="data.branches.length > 1" v-model="branch" class="field w-auto" @change="load">
				<option v-for="b in data.branches" :key="b" :value="b">🏪 {{ b }}</option>
			</select>
			<span v-if="data.warehouse" class="text-xs text-muted-foreground">{{ __("Store") }}: {{ data.warehouse }}</span>
			<div class="flex-1" />
			<input v-model.trim="search" class="field w-48" :placeholder="__('Search')" />
			<label class="flex items-center gap-1 text-sm"><input v-model="onlyLow" type="checkbox" /> {{ __("Running low only") }}</label>
			<button class="btn-primary" :disabled="busy || !dirty.size" @click="save">{{ __("Save") }} <span v-if="dirty.size">({{ dirty.size }})</span></button>
		</header>
		<main class="flex-1 overflow-y-auto p-4 pb-24">
			<p v-if="error" class="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</p>
			<p v-if="!loading && !data.warehouse" class="text-sm text-amber-700">{{ __("This branch has no till with a store yet.") }}</p>
			<p class="mb-2 text-xs text-muted-foreground">
				{{ __("Write the minimum for each material in this branch. When the stock reaches it, it shows on the dashboard under \"Running low\". Leave 0 for no alert.") }}
			</p>
			<table class="tbl">
				<thead>
					<tr><th>{{ __("Material") }}</th><th>{{ __("Group") }}</th><th>{{ __("In stock now") }}</th><th>{{ __("Minimum") }}</th><th>{{ __("Usual order qty") }}</th></tr>
				</thead>
				<tbody>
					<tr v-for="r in shown" :key="r.item" :class="r.min && r.qty <= r.min ? 'bg-red-50 dark:bg-red-950/30' : ''">
						<td><b>{{ r.item_name }}</b></td>
						<td class="text-xs text-muted-foreground">{{ r.group }}</td>
						<td :class="r.min && r.qty <= r.min ? 'font-bold text-red-600' : ''">{{ r.qty }} {{ r.uom }}</td>
						<td><input v-model.number="r.min" type="number" min="0" step="any" class="field w-28" @input="dirty.add(r.item)" /></td>
						<td><input v-model.number="r.order_qty" type="number" min="0" step="any" class="field w-28" @input="dirty.add(r.item)" /></td>
					</tr>
				</tbody>
			</table>
			<p v-if="!loading && !shown.length" class="mt-3 text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
		</main>
	</div>
</template>

<script setup lang="ts">
// Minimum stock per material for each branch's store (owner: every branch, manager: theirs).
import { computed, onMounted, reactive, ref } from "vue";
import { call, showSuccess } from "@/services/api";
import { __ } from "@/lib/translate";

interface Row { item: string; item_name: string; uom: string; group: string; qty: number; min: number; order_qty: number }
const data = ref<{ branches: string[]; branch: string | null; warehouse: string | null; rows: Row[] }>({ branches: [], branch: null, warehouse: null, rows: [] });
const branch = ref(localStorage.getItem("xpos_admin_branch") || "");
const search = ref("");
const onlyLow = ref(false);
const busy = ref(false);
const loading = ref(false);
const error = ref("");
const dirty = reactive(new Set<string>());

const shown = computed(() => {
	const q = search.value.toLowerCase();
	return data.value.rows.filter(
		(r) => (!q || r.item_name.toLowerCase().includes(q) || r.item.toLowerCase().includes(q)) && (!onlyLow.value || (r.min && r.qty <= r.min)),
	);
});

async function load() {
	if (dirty.size && !confirm(__("Leave without saving?"))) return;
	loading.value = true;
	error.value = "";
	try {
		data.value = (await call<typeof data.value>("xpos.api.min_stock.get_min_stock", { branch: branch.value || null })) || data.value;
		branch.value = data.value.branch || "";
		dirty.clear();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		loading.value = false;
	}
}

async function save() {
	busy.value = true;
	error.value = "";
	try {
		const rows = data.value.rows.filter((r) => dirty.has(r.item)).map((r) => ({ item: r.item, min: r.min || 0, order_qty: r.order_qty || 0 }));
		await call("xpos.api.min_stock.save_min_stock", { branch: branch.value, rows: JSON.stringify(rows) });
		dirty.clear();
		showSuccess(__("Saved"));
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

onMounted(load);
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 4px 8px; font-size: 14px; }
.btn-primary { border-radius: 10px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 6px 14px; font-weight: 600; font-size: 14px; }
.btn-primary:disabled { opacity: 0.5; }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; }
.tbl th { text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); padding: 6px; border-bottom: 1px solid hsl(var(--border)); }
.tbl td { padding: 5px 6px; border-bottom: 1px solid hsl(var(--border)); }
</style>
