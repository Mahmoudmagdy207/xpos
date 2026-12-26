<template>
	<!-- Find a place by name (OpenStreetMap search, inside Egypt) and move the map there. -->
	<div class="pointer-events-auto absolute start-14 top-3 z-[1000] w-[min(360px,calc(100%-5rem))]" dir="auto" @click.stop @dblclick.stop @mousedown.stop>
		<div class="flex gap-1 rounded-xl border border-border bg-card p-1 shadow">
			<input
				v-model="q"
				class="min-w-0 flex-1 rounded-lg bg-transparent px-2 py-1.5 text-sm focus:outline-none"
				:placeholder="__('Search for a place (e.g. Dijla compound, 6th of October)')"
				data-testid="map-search-input"
				@keydown.enter.prevent="search"
				@keydown.escape="results = []"
			/>
			<button class="rounded-lg bg-primary px-3 text-sm font-semibold text-primary-foreground disabled:opacity-50" :disabled="busy || !q.trim()" data-testid="map-search-go" @click="search">
				{{ busy ? "…" : "🔍" }}
			</button>
		</div>
		<div v-if="results.length || note" class="mt-1 max-h-72 overflow-y-auto rounded-xl border border-border bg-card text-sm shadow">
			<p v-if="note" class="p-2 text-muted-foreground">{{ note }}</p>
			<button
				v-for="(r, i) in results"
				:key="i"
				class="block w-full border-b border-border p-2 text-start last:border-0 hover:bg-muted"
				data-testid="map-search-result"
				@click="pick(r)"
			>
				{{ r.display_name }}
			</button>
		</div>
	</div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import __ from "@/lib/translate";

interface Hit {
	display_name: string;
	lat: string;
	lon: string;
	boundingbox?: [string, string, string, string];
}

const emit = defineEmits<{ pick: [lat: number, lng: number, bounds: [[number, number], [number, number]] | null] }>();
const q = ref("");
const results = ref<Hit[]>([]);
const busy = ref(false);
const note = ref("");

async function search() {
	const text = q.value.trim();
	if (!text) return;
	busy.value = true;
	note.value = "";
	results.value = [];
	try {
		const url = `https://nominatim.openstreetmap.org/search?format=json&limit=7&countrycodes=eg&accept-language=ar&q=${encodeURIComponent(text)}`;
		const r = await fetch(url, { headers: { Accept: "application/json" } });
		results.value = ((await r.json()) as Hit[]) || [];
		if (!results.value.length) note.value = __("Not found: try a nearby well-known place and zoom in.");
	} catch {
		note.value = __("The search needs the internet.");
	} finally {
		busy.value = false;
	}
}

function pick(r: Hit) {
	const b = r.boundingbox;
	emit(
		"pick",
		Number(r.lat),
		Number(r.lon),
		b ? [[Number(b[0]), Number(b[2])], [Number(b[1]), Number(b[3])]] : null,
	);
	results.value = [];
	note.value = "";
}
</script>
