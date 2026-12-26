<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-2 text-sm">
			<b class="text-base">📍 {{ __("Attendance place") }}</b>
			<select v-model="branch" class="field" @change="loadBranch">
				<option v-for="b in branches" :key="b.name" :value="b.name">{{ b.name }}</option>
			</select>
			<!-- A circle around a point, or the place drawn by hand -->
			<div class="flex gap-1 rounded-lg bg-muted p-1">
				<button class="rounded-md px-3 py-1 font-semibold" :class="mode === 'circle' ? 'bg-card text-primary shadow' : 'text-muted-foreground'" data-testid="place-mode-circle" @click="setMode('circle')">
					⭕ {{ __("Circle") }}
				</button>
				<button class="rounded-md px-3 py-1 font-semibold" :class="mode === 'area' ? 'bg-card text-primary shadow' : 'text-muted-foreground'" data-testid="place-mode-area" @click="setMode('area')">
					✏️ {{ __("Draw by hand") }}
				</button>
			</div>
			<label v-if="mode === 'circle'" class="flex items-center gap-2">
				{{ __("Radius") }}
				<input v-model.number="radius" type="range" min="30" max="1000" step="10" @input="draw" />
				<span class="w-16" dir="ltr">{{ radius }} m</span>
			</label>
			<template v-else>
				<span class="text-xs text-muted-foreground">{{ __("Corners: {0}", [corners.length]) }}</span>
				<button class="rounded-lg border px-3 py-1.5" :disabled="!corners.length" data-testid="place-undo" @click="undo">↶ {{ __("Undo") }}</button>
				<button class="rounded-lg border px-3 py-1.5" :disabled="!corners.length" data-testid="place-clear" @click="clearArea">🗑 {{ __("Clear the drawing") }}</button>
			</template>
			<button class="rounded-lg border px-3 py-1.5" @click="hereNow">{{ __("Use my location") }}</button>
			<div class="flex-1" />
			<button class="rounded-lg bg-primary px-4 py-1.5 font-semibold text-primary-foreground disabled:opacity-50" :disabled="!canSave || saving" data-testid="place-save" @click="save">
				{{ __("Save") }}
			</button>
		</header>
		<div class="flex-none bg-amber-50 px-4 py-1.5 text-xs text-amber-800">
			{{
				mode === "circle"
					? __("Tap the restaurant on the map. Staff can clock in only inside the circle.")
					: __("Tap the corners of the place on the map (3 at least). Staff can clock in only inside it.")
			}}
		</div>
		<div class="relative flex-1">
			<div ref="mapEl" class="absolute inset-0" />
			<MapSearch @pick="goTo" />
		</div>
	</div>
</template>

<script setup lang="ts">
// Where staff of a branch may clock in: a point and a radius, or an area drawn by hand.
import { computed, onMounted, ref } from "vue";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import MapSearch from "@/components/MapSearch.vue";
import { call, showError, showSuccess } from "@/services/api";
import { __ } from "@/lib/translate";

interface Branch { name: string; xpos_lat: number | null; xpos_lng: number | null; xpos_radius: number | null; xpos_area?: string | null }

const mapEl = ref<HTMLElement>();
const branches = ref<Branch[]>([]);
const branch = ref("");
const radius = ref(200);
const point = ref<[number, number] | null>(null);
const mode = ref<"circle" | "area">("circle");
const corners = ref<[number, number][]>([]);
const saving = ref(false);
let map: L.Map;
const layer = L.layerGroup();

const canSave = computed(() => (mode.value === "circle" ? !!point.value : corners.value.length >= 3));

function draw() {
	layer.clearLayers();
	if (mode.value === "circle") {
		if (!point.value) return;
		L.circleMarker(point.value, { radius: 7, color: "#ea580c", fillColor: "#ea580c", fillOpacity: 1 }).addTo(layer);
		L.circle(point.value, { radius: radius.value, color: "#ea580c", fillOpacity: 0.15 }).addTo(layer);
		return;
	}
	for (const c of corners.value) L.circleMarker(c, { radius: 5, color: "#ea580c", fillColor: "#fff", fillOpacity: 1 }).addTo(layer);
	if (corners.value.length >= 3) L.polygon(corners.value, { color: "#ea580c", fillOpacity: 0.18 }).addTo(layer);
	else if (corners.value.length === 2) L.polyline(corners.value, { color: "#ea580c" }).addTo(layer);
}

function setMode(m: "circle" | "area") {
	mode.value = m;
	draw();
}
function undo() {
	corners.value.pop();
	draw();
}
function clearArea() {
	corners.value = [];
	draw();
}
function goTo(lat: number, lng: number, bounds: [[number, number], [number, number]] | null) {
	if (bounds) map.fitBounds(bounds, { maxZoom: 18 });
	else map.setView([lat, lng], 17);
}

function parseArea(raw?: string | null): [number, number][] {
	try {
		const pts = JSON.parse(raw || "[]") as number[][];
		return pts.filter((p) => p.length >= 2).map((p) => [Number(p[0]), Number(p[1])] as [number, number]);
	} catch {
		return [];
	}
}

function loadBranch() {
	const b = branches.value.find((x) => x.name === branch.value);
	radius.value = b?.xpos_radius || 200;
	point.value = b?.xpos_lat && b?.xpos_lng ? [b.xpos_lat, b.xpos_lng] : null;
	corners.value = parseArea(b?.xpos_area);
	mode.value = corners.value.length >= 3 ? "area" : "circle";
	draw();
	if (corners.value.length >= 3) map.fitBounds(L.latLngBounds(corners.value), { maxZoom: 18 });
	else if (point.value) map.setView(point.value, 17);
}

function hereNow() {
	navigator.geolocation?.getCurrentPosition(
		(p) => {
			const here: [number, number] = [p.coords.latitude, p.coords.longitude];
			map.setView(here, 18);
			if (mode.value === "circle") {
				point.value = here;
				draw();
			}
		},
		() => showError(__("Turn on the location on this device.")),
		{ enableHighAccuracy: true, timeout: 15000 },
	);
}

async function save() {
	if (!canSave.value) return;
	saving.value = true;
	try {
		const area = mode.value === "area" ? corners.value : null;
		const at = mode.value === "area" ? corners.value[0] : point.value!;
		await call("xpos.api.staff.save_branch_place", { branch: branch.value, lat: at[0], lng: at[1], radius: radius.value, area: area ? JSON.stringify(area) : "" });
		const b = branches.value.find((x) => x.name === branch.value);
		if (b) {
			if (area) {
				const lat = area.reduce((s, p) => s + p[0], 0) / area.length;
				const lng = area.reduce((s, p) => s + p[1], 0) / area.length;
				Object.assign(b, { xpos_lat: lat, xpos_lng: lng, xpos_area: JSON.stringify(area) });
			} else Object.assign(b, { xpos_lat: point.value![0], xpos_lng: point.value![1], xpos_radius: radius.value, xpos_area: null });
		}
		showSuccess(__("Saved"));
	} catch (e) {
		showError(e instanceof Error ? e.message : String(e));
	} finally {
		saving.value = false;
	}
}

onMounted(async () => {
	map = L.map(mapEl.value!).setView([30.0444, 31.2357], 12);
	L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(map);
	layer.addTo(map);
	map.on("click", (e: L.LeafletMouseEvent) => {
		const at: [number, number] = [e.latlng.lat, e.latlng.lng];
		if (mode.value === "circle") point.value = at;
		else corners.value.push(at);
		draw();
	});
	branches.value = (await call<Branch[]>("xpos.api.staff.get_branch_places")) || [];
	const saved = localStorage.getItem("xpos_admin_branch");
	branch.value = branches.value.find((b) => b.name === saved)?.name || branches.value[0]?.name || "";
	loadBranch();
});
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 6px 10px; }
</style>
