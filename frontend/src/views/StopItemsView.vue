<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">⛔ {{ __("Stop items") }}</div>
			<select v-if="data.branches.length > 1" v-model="branch" class="field w-auto" @change="load">
				<option v-for="b in data.branches" :key="b" :value="b">🏪 {{ b }}</option>
			</select>
			<div class="flex-1" />
			<input v-model.trim="search" class="field w-48" :placeholder="__('Search')" />
			<label class="flex items-center gap-1 text-sm"><input v-model="onlyStopped" type="checkbox" /> {{ __("Stopped only") }} ({{ stoppedCount }})</label>
		</header>
		<main class="flex-1 overflow-y-auto p-4 pb-24">
			<p v-if="error" class="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</p>
			<p class="mb-2 text-xs text-muted-foreground">
				{{ __("A stopped item can't be sold in this branch: the cashiers see it greyed out. The other branches still sell it. The cashier screens update within a minute.") }}
			</p>
			<table class="tbl">
				<thead><tr><th>{{ __("Item") }}</th><th>{{ __("Group") }}</th><th>{{ __("In this branch") }}</th></tr></thead>
				<tbody>
					<tr v-for="r in shown" :key="r.item" :class="r.stopped ? 'bg-red-50 dark:bg-red-950/30' : ''">
						<td><b>{{ r.item_name }}</b></td>
						<td class="text-xs text-muted-foreground">{{ r.group }}</td>
						<td>
							<button
								class="rounded-full px-3 py-1 text-xs font-bold"
								:class="r.stopped ? 'bg-red-600 text-white' : 'bg-green-100 text-green-800'"
								:disabled="busy === r.item"
								@click="toggle(r)"
							>
								{{ r.stopped ? "⛔ " + __("Stopped — press to sell again") : "✓ " + __("Selling — press to stop") }}
							</button>
						</td>
					</tr>
				</tbody>
			</table>
			<p v-if="!loading && !shown.length" class="mt-3 text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
		</main>
	</div>
</template>

<script setup lang="ts">
// Stop (or allow again) a menu item in one branch.
import { computed, onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";

interface Row { item: string; item_name: string; group: string; stopped: boolean }
const data = ref<{ branches: string[]; branch: string | null; rows: Row[] }>({ branches: [], branch: null, rows: [] });
const branch = ref(localStorage.getItem("xpos_admin_branch") || "");
const search = ref("");
const onlyStopped = ref(false);
const busy = ref("");
const loading = ref(false);
const error = ref("");

const stoppedCount = computed(() => data.value.rows.filter((r) => r.stopped).length);
const shown = computed(() => {
	const q = search.value.toLowerCase();
	return data.value.rows.filter((r) => (!q || r.item_name.toLowerCase().includes(q)) && (!onlyStopped.value || r.stopped));
});

async function load() {
	loading.value = true;
	error.value = "";
	try {
		data.value = (await call<typeof data.value>("xpos.api.stopped_items.get_menu_stops", { branch: branch.value || null })) || data.value;
		branch.value = data.value.branch || "";
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		loading.value = false;
	}
}

async function toggle(r: Row) {
	busy.value = r.item;
	error.value = "";
	try {
		await call("xpos.api.stopped_items.set_item_stopped", { item: r.item, branch: branch.value, stopped: r.stopped ? 0 : 1 });
		r.stopped = !r.stopped;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = "";
	}
}

onMounted(load);
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 4px 8px; font-size: 14px; }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; }
.tbl th { text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); padding: 6px; border-bottom: 1px solid hsl(var(--border)); }
.tbl td { padding: 5px 6px; border-bottom: 1px solid hsl(var(--border)); }
</style>
