<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground">
		<header class="flex flex-none items-center gap-2 border-b border-border bg-card px-4 py-2">
			<router-link
				v-if="!isEmbedded()"
				to="/pos"
				class="flex items-center gap-2 rounded-lg px-2 py-1 text-sm text-muted-foreground no-underline hover:bg-muted"
			>
				<ArrowLeft class="h-4 w-4 rtl:rotate-180" /> {{ __("POS") }}
			</router-link>
			<div class="flex items-center gap-2 text-lg font-extrabold">
				<MapPinned class="h-6 w-6 text-primary" /> {{ __("Delivery zones") }}
			</div>
		</header>

		<main class="flex flex-1 overflow-hidden">
			<!-- Zones list + form -->
			<section class="w-[360px] max-w-[45%] shrink-0 overflow-y-auto border-e border-border bg-card p-3 space-y-3">
				<p v-if="!canEdit" class="rounded-lg bg-amber-50 p-2 text-sm text-amber-800">
					{{ __("Only a manager can change delivery zones.") }}
				</p>
				<button class="btn-primary w-full" :disabled="!canEdit" @click="newZone">+ {{ __("New zone") }}</button>

				<div
					v-for="z in zones"
					:key="z.name"
					class="cursor-pointer rounded-xl border p-3"
					:class="edit?.name === z.name ? 'border-primary bg-primary/5' : 'border-border'"
					@click="selectZone(z)"
				>
					<div class="flex items-center justify-between">
						<span class="flex items-center gap-2 font-bold">
							<span class="inline-block h-3 w-3 rounded-full" :style="{ background: z.color }" />{{ z.label }}
						</span>
						<span class="text-xs" :class="z.active ? 'text-green-700' : 'text-muted-foreground'">
							{{ z.active ? __("Active") : __("Stopped") }}
						</span>
					</div>
					<div class="mt-1 text-sm text-muted-foreground">
						{{ __("Delivery fee") }}: {{ money(z.fee) }}
						<span v-if="z.min_order"> · {{ __("Minimum order") }}: {{ money(z.min_order) }}</span>
						<span v-if="z.branch"> · 🏪 {{ z.branch }}</span>
					</div>
				</div>

				<div v-if="edit" class="rounded-xl border border-primary p-3 space-y-2">
					<div class="text-sm font-extrabold text-primary">{{ edit.name ? __("Edit zone") : __("New zone") }}</div>
					<input v-model.trim="edit.label" :placeholder="__('Zone name (e.g. Maadi)')" class="field" />
					<label class="row">{{ __("Delivery fee") }}<input v-model.number="edit.fee" type="number" min="0" class="field w-28" /></label>
					<label class="row">{{ __("Minimum order") }}<input v-model.number="edit.min_order" type="number" min="0" class="field w-28" /></label>
					<label v-if="branches.length > 1" class="row">{{ __("Delivered by branch") }}
						<select v-model="edit.branch" class="field w-40">
							<option :value="null">{{ __("Any branch") }}</option>
							<option v-for="b in branches" :key="b" :value="b">{{ b }}</option>
						</select>
					</label>
					<label class="row">{{ __("Colour") }}<input v-model="edit.color" type="color" class="h-8 w-14" /></label>
					<label class="row">{{ __("Active") }}<input v-model="edit.active" type="checkbox" class="h-4 w-4" /></label>
					<div class="rounded-lg bg-muted p-2 text-xs text-muted-foreground">
						{{ drawing ? __("Click on the map to add the corners of the zone, then press Finish.") : __("Press Draw, then click the corners of the zone on the map.") }}
						<b class="block mt-1">{{ __("Corners") }}: {{ edit.polygon.length }}</b>
					</div>
					<div class="flex gap-2">
						<button class="btn-ghost flex-1" :disabled="!canEdit" @click="startDraw">{{ drawing ? __("Finish") : __("Draw") }}</button>
						<button class="btn-ghost" :disabled="!canEdit || !edit.polygon.length" @click="undoPoint">{{ __("Undo") }}</button>
					</div>
					<div class="flex gap-2">
						<button class="btn-primary flex-1" :disabled="busy || !canEdit" @click="save">{{ __("Save") }}</button>
						<button v-if="edit.name" class="btn-danger" :disabled="busy || !canEdit" @click="remove">{{ __("Delete") }}</button>
					</div>
				</div>
			</section>

			<section class="relative flex-1">
				<div ref="mapEl" class="absolute inset-0" />
				<MapSearch @pick="goTo" />
			</section>
		</main>
	</div>
</template>

<script setup lang="ts">
import { isEmbedded } from "@/services/embed";
import { onBeforeUnmount, onMounted, ref, nextTick } from "vue";
import { ArrowLeft, MapPinned } from "lucide-vue-next";
import MapSearch from "@/components/MapSearch.vue";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { call, showError, showSuccess } from "@/services/api";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { hasPermission } from "@/services/userRights";
import { usePosStore } from "@/stores/posStore";
import { __ } from "@/lib/translate";

interface Zone {
	name?: string;
	label: string;
	fee: number;
	min_order: number;
	branch?: string | null;
	active: boolean;
	color: string;
	polygon: [number, number][];
}

const posStore = usePosStore();
const mapEl = ref<HTMLElement | null>(null);
const zones = ref<Zone[]>([]);
const edit = ref<Zone | null>(null);
const branches = ref<string[]>([]);
call<string[]>("xpos.api.staff.get_branches").then((b) => (branches.value = b || [])).catch(() => undefined);
const drawing = ref(false);
const busy = ref(false);
const canEdit = hasPermission("view_expected_amount");
const money = (v: number) => formatWithGivenSymbol(posStore.invoiceCurrency, Number(v || 0));

let map: L.Map | null = null;
/** A place found by the search: the map goes there (drawing stays by hand). */
function goTo(lat: number, lng: number, bounds: [[number, number], [number, number]] | null) {
	if (!map) return;
	if (bounds) map.fitBounds(bounds, { maxZoom: 17 });
	else map.setView([lat, lng], 16);
}
const layers = L.layerGroup();
let editLayer: L.Polygon | L.Polyline | null = null;

function drawAll() {
	layers.clearLayers();
	for (const z of zones.value) {
		if (z.polygon.length < 3 || edit.value?.name === z.name) continue;
		L.polygon(z.polygon, { color: z.color, weight: 2, fillOpacity: z.active ? 0.2 : 0.05, dashArray: z.active ? undefined : "6" })
			.bindTooltip(`${z.label} · ${money(z.fee)}`, { sticky: true })
			.on("click", () => selectZone(z))
			.addTo(layers);
	}
	drawEdit();
}

function drawEdit() {
	if (editLayer) editLayer.remove();
	editLayer = null;
	if (!map || !edit.value || !edit.value.polygon.length) return;
	const pts = edit.value.polygon;
	editLayer = (pts.length >= 3 && !drawing.value ? L.polygon(pts, { color: edit.value.color, weight: 3, fillOpacity: 0.3 }) : L.polyline(pts, { color: edit.value.color, weight: 3, dashArray: "4" })).addTo(map);
}

async function load() {
	try {
		zones.value = (await call<Zone[]>("xpos.api.zones.get_zones")) || [];
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	}
	drawAll();
	const all = zones.value.flatMap((z) => z.polygon);
	if (map && all.length) map.fitBounds(L.latLngBounds(all), { padding: [30, 30] });
}

function newZone() {
	edit.value = { label: "", fee: 20, min_order: 0, active: true, color: "#EB5C0D", polygon: [], branch: branches.value.length === 1 ? branches.value[0] : null };
	drawing.value = true;
	drawAll();
}

function selectZone(z: Zone) {
	edit.value = JSON.parse(JSON.stringify(z));
	drawing.value = false;
	drawAll();
	if (map && z.polygon.length) map.fitBounds(L.latLngBounds(z.polygon), { padding: [40, 40] });
}

function startDraw() {
	if (!edit.value) return;
	if (!drawing.value) edit.value.polygon = [];
	drawing.value = !drawing.value;
	drawEdit();
}

function undoPoint() {
	edit.value?.polygon.pop();
	drawEdit();
}

async function save() {
	if (!edit.value) return;
	busy.value = true;
	try {
		drawing.value = false;
		await call("xpos.api.zones.save_zone", { zone: JSON.stringify(edit.value) });
		showSuccess(__("Zone saved"));
		edit.value = null;
		await load();
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = false;
	}
}

async function remove() {
	if (!edit.value?.name) return;
	busy.value = true;
	try {
		await call("xpos.api.zones.delete_zone", { name: edit.value.name });
		edit.value = null;
		await load();
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = false;
	}
}

onMounted(async () => {
	await nextTick();
	if (!mapEl.value) return;
	map = L.map(mapEl.value).setView([30.0444, 31.2357], 12);
	L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(map);
	layers.addTo(map);
	map.on("click", (e: L.LeafletMouseEvent) => {
		if (!drawing.value || !edit.value) return;
		edit.value.polygon.push([+e.latlng.lat.toFixed(6), +e.latlng.lng.toFixed(6)]);
		drawEdit();
	});
	await load();
});

onBeforeUnmount(() => {
	map?.remove();
	map = null;
});
</script>

<style scoped>
.field { width: 100%; border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; }
.row { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 14px; }
.btn-primary { border-radius: 8px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 7px 14px; font-size: 14px; font-weight: 700; }
.btn-ghost { border-radius: 8px; border: 1px solid hsl(var(--border)); padding: 7px 12px; font-size: 14px; }
.btn-danger { border-radius: 8px; background: hsl(var(--destructive)); color: hsl(var(--destructive-foreground)); padding: 7px 12px; font-size: 14px; }
button:disabled { opacity: .5; }
</style>
