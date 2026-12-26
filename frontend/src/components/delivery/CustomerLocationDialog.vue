<template>
	<Dialog :open="open" @update:open="(v: boolean) => !v && emit('close')">
		<DialogScrollContent class="max-w-4xl gap-0 overflow-hidden p-0" data-testid="customer-location-dialog">
			<DialogHeader class="border-b border-border px-5 pb-3 pt-5">
				<DialogTitle>📍 {{ __("Customer's location") }}</DialogTitle>
				<DialogDescription>{{ __("Tap the customer's door inside the delivery area, or paste the location link they sent.") }}</DialogDescription>
			</DialogHeader>

			<div class="space-y-2 p-3">
				<div class="flex flex-wrap gap-2">
					<div class="relative min-w-[220px] flex-1">
						<input
							v-model="q"
							dir="auto"
							class="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
							:placeholder="__('Search: street, building number, place…')"
							data-testid="loc-search"
							@keydown.enter.prevent="search"
						/>
						<div v-if="hits.length || note" class="absolute inset-x-0 top-full z-[1001] mt-1 max-h-64 overflow-y-auto rounded-lg border border-border bg-card text-sm shadow">
							<p v-if="note" class="p-2 text-muted-foreground">{{ note }}</p>
							<button v-for="(h, i) in hits" :key="i" class="block w-full border-b border-border p-2 text-start last:border-0 hover:bg-muted" @click="goHit(h)">
								{{ h.label }}
							</button>
						</div>
					</div>
					<button class="rounded-lg bg-primary px-3 text-sm font-semibold text-primary-foreground" @click="search">🔍</button>
					<input
						v-model="link"
						dir="ltr"
						class="min-w-[220px] flex-1 rounded-lg border border-border bg-background px-3 py-2 text-sm"
						:placeholder="__('Location link from WhatsApp (optional)')"
						data-testid="loc-link"
						@change="useLink"
						@paste="onPaste"
					/>
				</div>
				<p v-if="error" class="rounded-lg bg-red-50 p-2 text-sm text-red-700">{{ error }}</p>
				<p v-if="!zones.length && !loading" class="rounded-lg bg-amber-50 p-2 text-sm text-amber-800">
					{{ __("No delivery area is drawn for this branch yet (Delivery zones on the web).") }}
				</p>
				<div class="relative h-[60vh] overflow-hidden rounded-lg border border-border">
					<div ref="mapEl" class="absolute inset-0" />
				</div>
				<div class="flex flex-wrap items-center gap-2 text-sm">
					<span v-if="picked" class="font-semibold">
						✓ {{ pickedZone?.label }} — {{ money(pickedZone?.fee || 0) }}
						<span class="ms-1 text-xs text-muted-foreground" dir="ltr">{{ picked[0].toFixed(6) }}, {{ picked[1].toFixed(6) }}</span>
					</span>
					<span v-else class="text-muted-foreground">{{ __("No point yet.") }}</span>
					<div class="flex-1" />
					<button v-if="initial" class="rounded-lg border px-3 py-1.5 text-sm" @click="emit('picked', '', '')">{{ __("Remove the location") }}</button>
					<button class="rounded-lg border px-3 py-1.5 text-sm" @click="emit('close')">{{ __("Cancel") }}</button>
					<button class="rounded-lg bg-primary px-4 py-1.5 text-sm font-semibold text-primary-foreground disabled:opacity-50" :disabled="!picked" data-testid="loc-save" @click="save">
						{{ __("Save") }}
					</button>
				</div>
			</div>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Dialog, DialogDescription, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { call } from "@/services/api";
import { inside, loadZoneMaps, parseLocation, type ZoneMap } from "@/services/zoneMap";
import { useMoney } from "@/composables/useMoney";
import __ from "@/lib/translate";

const props = defineProps<{ open: boolean; posProfile: string; initial?: string; customer?: string }>();
const emit = defineEmits<{ close: []; picked: [location: string, zone: string] }>();
const { money } = useMoney();

const mapEl = ref<HTMLElement | null>(null);
const zones = ref<ZoneMap[]>([]);
const loading = ref(false);
const picked = ref<[number, number] | null>(null);
const error = ref("");
const q = ref("");
const link = ref("");
const note = ref("");
const hits = ref<{ label: string; lat: number; lng: number }[]>([]);
let map: L.Map | null = null;
let marker: L.Marker | null = null;
const nameLayer = L.layerGroup();
const numberLayer = L.layerGroup();

const zoneOf = (lat: number, lng: number) => zones.value.find((z) => inside(lat, lng, z.polygon));
const pickedZone = computed(() => (picked.value ? zoneOf(picked.value[0], picked.value[1]) : undefined));

function place(lat: number, lng: number, fly = false): boolean {
	error.value = "";
	if (!zoneOf(lat, lng)) {
		error.value = __("This place is outside the delivery areas.");
		return false;
	}
	picked.value = [lat, lng];
	if (!map) return true;
	if (marker) marker.setLatLng([lat, lng]);
	else {
		marker = L.marker([lat, lng], {
			draggable: true,
			icon: L.divIcon({ className: "", html: '<div style="font-size:30px;line-height:30px;transform:translate(-8px,-26px)">📍</div>' }),
		}).addTo(map);
		marker.on("dragend", () => {
			const p = marker!.getLatLng();
			if (!place(p.lat, p.lng) && picked.value) marker!.setLatLng(picked.value);
		});
	}
	if (fly) map.setView([lat, lng], Math.max(map.getZoom(), 18));
	return true;
}

function useLink() {
	if (!link.value.trim()) return;
	const p = parseLocation(link.value);
	if (!p) {
		error.value = __("No location found in this link: open it and copy the link with the numbers, or tap on the map.");
		return;
	}
	place(p[0], p[1], true);
}
function onPaste() {
	setTimeout(useLink, 0);
}

/** This branch's names first (work offline), then OpenStreetMap inside the area (online). */
async function search() {
	const text = q.value.trim().toLowerCase();
	note.value = "";
	hits.value = [];
	if (!text) return;
	const local: { label: string; lat: number; lng: number }[] = [];
	for (const z of zones.value) {
		for (const [lat, lng, n] of z.numbers) if (String(n).toLowerCase() === text || String(n).toLowerCase().includes(text)) local.push({ label: `🏢 ${n}`, lat, lng });
		for (const [lat, lng, n] of z.names) if (n.toLowerCase().includes(text)) local.push({ label: n, lat, lng });
	}
	hits.value = local.slice(0, 20);
	if (navigator.onLine && map) {
		try {
			const b = areaBounds();
			if (b) {
				const vb = `${b.getWest()},${b.getNorth()},${b.getEast()},${b.getSouth()}`;
				const r = await fetch(
					`https://nominatim.openstreetmap.org/search?format=json&limit=8&countrycodes=eg&accept-language=ar&bounded=1&viewbox=${vb}&q=${encodeURIComponent(q.value.trim())}`,
				);
				const rows = ((await r.json()) as { display_name: string; lat: string; lon: string }[]) || [];
				for (const row of rows) {
					const lat = Number(row.lat);
					const lng = Number(row.lon);
					if (zoneOf(lat, lng)) hits.value.push({ label: row.display_name, lat, lng });
				}
			}
		} catch {
			/* offline search only */
		}
	}
	if (!hits.value.length) note.value = __("Not found: write the address by hand and tap the door on the map.");
}
function goHit(h: { lat: number; lng: number }) {
	hits.value = [];
	note.value = "";
	map?.setView([h.lat, h.lng], 18);
}

function areaBounds(): L.LatLngBounds | null {
	const pts = zones.value.flatMap((z) => z.polygon);
	return pts.length ? L.latLngBounds(pts) : null;
}

function labels() {
	if (!map) return;
	const z = map.getZoom();
	if (z >= 16) nameLayer.addTo(map);
	else nameLayer.remove();
	if (z >= 18) numberLayer.addTo(map);
	else numberLayer.remove();
}

async function build() {
	await nextTick();
	if (!mapEl.value) return;
	loading.value = true;
	zones.value = await loadZoneMaps(props.posProfile).catch(() => []);
	loading.value = false;
	map?.remove();
	marker = null;
	map = L.map(mapEl.value, { zoomSnap: 0.5 });
	const b = areaBounds() || L.latLngBounds([[30.0, 31.2], [30.1, 31.3]]);
	// The zone's own picture underneath (works without internet), the live map on top when online.
	for (const z of zones.value) if (z.imageUrl && z.bounds) L.imageOverlay(z.imageUrl, z.bounds, { opacity: 1 }).addTo(map);
	L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
		maxZoom: 19,
		attribution: "© OpenStreetMap",
		// Without internet the tiles fail: nothing over the zone's own picture.
		errorTileUrl: "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7",
	}).addTo(map);
	// Only the delivery area shows: everything around it is covered.
	const world: [number, number][] = [[-89, -179], [-89, 179], [89, 179], [89, -179]];
	L.polygon([world, ...zones.value.map((z) => z.polygon)], { stroke: false, fillColor: "#6b7280", fillOpacity: 0.85, interactive: false }).addTo(map);
	for (const z of zones.value) L.polygon(z.polygon, { color: z.color, weight: 2, fill: false, interactive: false }).addTo(map);
	nameLayer.clearLayers();
	numberLayer.clearLayers();
	const tag = (text: string, cls: string) => L.divIcon({ className: "", html: `<span class="${cls}">${text.replace(/[<>&]/g, "")}</span>`, iconSize: undefined });
	for (const z of zones.value) {
		for (const [lat, lng, n] of z.names) L.marker([lat, lng], { icon: tag(n, "zm-name"), interactive: false }).addTo(nameLayer);
		for (const [lat, lng, n] of z.numbers) L.marker([lat, lng], { icon: tag(n, "zm-num"), interactive: false }).addTo(numberLayer);
	}
	map.fitBounds(b, { padding: [10, 10] });
	map.setMaxBounds(b.pad(0.15));
	map.setMinZoom(Math.max(map.getZoom() - 1, 3));
	map.on("zoomend", labels);
	labels();
	map.on("click", (e: L.LeafletMouseEvent) => place(e.latlng.lat, e.latlng.lng));
	// The customer's door kept from an earlier order (online), when this order has none yet.
	let saved = props.initial || "";
	if (!saved && props.customer && navigator.onLine) {
		saved = await call<{ location?: string }>("xpos.api.delivery.get_customer_contact", { customer: props.customer })
			.then((r) => r?.location || "")
			.catch(() => "");
	}
	const start = saved ? parseLocation(saved) : null;
	picked.value = null;
	if (start && zoneOf(start[0], start[1])) place(start[0], start[1], true);
	setTimeout(() => map?.invalidateSize(), 200);
}

function save() {
	if (!picked.value || !pickedZone.value) return;
	emit("picked", `${picked.value[0].toFixed(6)},${picked.value[1].toFixed(6)}`, pickedZone.value.name);
}

watch(
	() => props.open,
	(o) => {
		if (!o) return;
		error.value = note.value = q.value = link.value = "";
		hits.value = [];
		void build();
	},
);
onBeforeUnmount(() => map?.remove());
</script>

<style>
.zm-name { display: inline-block; white-space: nowrap; transform: translate(-50%, -50%); font: 600 11px sans-serif; color: #374151; text-shadow: 0 0 3px #fff, 0 0 3px #fff; }
.zm-num { display: inline-block; transform: translate(-50%, -50%); font: 700 10px sans-serif; color: #7c2d12; background: rgba(255, 255, 255, 0.8); border-radius: 3px; padding: 0 2px; }
</style>
