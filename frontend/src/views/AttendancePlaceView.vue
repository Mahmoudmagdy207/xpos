<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-2 text-sm">
			<b class="text-base">📍 {{ __("Attendance place") }}</b>
			<select v-model="branch" class="field" @change="loadBranch">
				<option v-for="b in branches" :key="b.name" :value="b.name">{{ b.name }}</option>
			</select>
			<label class="flex items-center gap-2">
				{{ __("Radius") }}
				<input v-model.number="radius" type="range" min="30" max="1000" step="10" @input="draw" />
				<span class="w-16" dir="ltr">{{ radius }} m</span>
			</label>
			<button class="rounded-lg border px-3 py-1.5" @click="hereNow">{{ __("Use my location") }}</button>
			<div class="flex-1" />
			<button class="rounded-lg bg-primary px-4 py-1.5 font-semibold text-primary-foreground disabled:opacity-50" :disabled="!point || saving" @click="save">
				{{ __("Save") }}
			</button>
		</header>
		<div class="flex-none bg-amber-50 px-4 py-1.5 text-xs text-amber-800">
			{{ __("Tap the restaurant on the map. Staff can clock in only inside the circle.") }}
		</div>
		<div ref="mapEl" class="flex-1" />
	</div>
</template>

<script setup lang="ts">
// Where staff of a branch may clock in: a point and a radius, set by the manager on a map.
import { onMounted, ref } from "vue";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { call, showError, showSuccess } from "@/services/api";
import { __ } from "@/lib/translate";

interface Branch { name: string; xpos_lat: number | null; xpos_lng: number | null; xpos_radius: number | null }

const mapEl = ref<HTMLElement>();
const branches = ref<Branch[]>([]);
const branch = ref("");
const radius = ref(200);
const point = ref<[number, number] | null>(null);
const saving = ref(false);
let map: L.Map;
let marker: L.CircleMarker | null = null;
let circle: L.Circle | null = null;

function draw() {
	marker?.remove();
	circle?.remove();
	if (!point.value) return;
	marker = L.circleMarker(point.value, { radius: 7, color: "#ea580c", fillColor: "#ea580c", fillOpacity: 1 }).addTo(map);
	circle = L.circle(point.value, { radius: radius.value, color: "#ea580c", fillOpacity: 0.15 }).addTo(map);
}

function loadBranch() {
	const b = branches.value.find((x) => x.name === branch.value);
	radius.value = b?.xpos_radius || 200;
	point.value = b?.xpos_lat && b?.xpos_lng ? [b.xpos_lat, b.xpos_lng] : null;
	draw();
	if (point.value) map.setView(point.value, 17);
}

function hereNow() {
	navigator.geolocation?.getCurrentPosition(
		(p) => {
			point.value = [p.coords.latitude, p.coords.longitude];
			map.setView(point.value, 17);
			draw();
		},
		() => showError(__("Turn on the location on this device.")),
		{ enableHighAccuracy: true, timeout: 15000 },
	);
}

async function save() {
	if (!point.value) return;
	saving.value = true;
	try {
		await call("xpos.api.staff.save_branch_place", { branch: branch.value, lat: point.value[0], lng: point.value[1], radius: radius.value });
		const b = branches.value.find((x) => x.name === branch.value);
		if (b) Object.assign(b, { xpos_lat: point.value[0], xpos_lng: point.value[1], xpos_radius: radius.value });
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
	map.on("click", (e: L.LeafletMouseEvent) => {
		point.value = [e.latlng.lat, e.latlng.lng];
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
