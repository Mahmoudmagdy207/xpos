/**
 * The till's delivery zones with their own map pictures (made on the server from OpenStreetMap
 * data), kept on this computer so the cashier can pick the customer's door without internet.
 */
import { call } from "@/services/api";
import { mediaUrl } from "@/services/electronBridge";

export interface ZoneMap {
	name: string;
	label: string;
	fee: number;
	color: string;
	polygon: [number, number][];
	image: string;
	bounds: [[number, number], [number, number]] | null;
	names: [number, number, string][];
	numbers: [number, number, string][];
	at: string;
	/** An object URL of the picture kept here (works without internet). */
	imageUrl?: string;
}

const DB = "xpos_zone_maps";
function db(): Promise<IDBDatabase> {
	return new Promise((resolve, reject) => {
		const req = indexedDB.open(DB, 1);
		req.onupgradeneeded = () => req.result.createObjectStore("kv");
		req.onsuccess = () => resolve(req.result);
		req.onerror = () => reject(req.error);
	});
}
async function put(key: string, value: unknown) {
	const d = await db();
	await new Promise<void>((res, rej) => {
		const tx = d.transaction("kv", "readwrite");
		tx.objectStore("kv").put(value, key);
		tx.oncomplete = () => res();
		tx.onerror = () => rej(tx.error);
	});
}
async function get<T>(key: string): Promise<T | undefined> {
	const d = await db();
	return new Promise((res, rej) => {
		const req = d.transaction("kv").objectStore("kv").get(key);
		req.onsuccess = () => res(req.result as T);
		req.onerror = () => rej(req.error);
	});
}

/** Online: from the server (pictures kept here); offline: what was kept. */
export async function loadZoneMaps(profile: string): Promise<ZoneMap[]> {
	let zones: ZoneMap[] | undefined;
	try {
		const r = await call<{ zones: ZoneMap[] }>("xpos.api.zone_maps.get_branch_map", { pos_profile: profile });
		zones = r?.zones || [];
		await put(`zones:${profile}`, zones).catch(() => undefined);
		// Each picture once per version (the time it was made).
		await Promise.all(
			zones.map(async (z) => {
				if (!z.image) return;
				const key = `img:${z.name}:${z.at}`;
				if (await get<Blob>(key).catch(() => undefined)) return;
				try {
					const blob = await (await fetch(mediaUrl(z.image) || z.image)).blob();
					if (blob.type.startsWith("image")) await put(key, blob);
				} catch {
					/* next time */
				}
			}),
		);
	} catch {
		zones = await get<ZoneMap[]>(`zones:${profile}`).catch(() => undefined);
	}
	const list = zones || [];
	for (const z of list) {
		const blob = z.image ? await get<Blob>(`img:${z.name}:${z.at}`).catch(() => undefined) : undefined;
		if (blob) z.imageUrl = URL.createObjectURL(blob);
		// The desktop program keeps a copy of server pictures itself (works offline once seen).
		else if (z.image) z.imageUrl = mediaUrl(z.image) || z.image;
	}
	return list;
}

/** Is the point inside the polygon of [lat, lng] corners? */
export function inside(lat: number, lng: number, polygon: [number, number][]): boolean {
	let ins = false;
	for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
		const [yi, xi] = polygon[i];
		const [yj, xj] = polygon[j];
		if (yi > lat !== yj > lat && lng < ((xj - xi) * (lat - yi)) / (yj - yi || 1e-12) + xi) ins = !ins;
	}
	return ins;
}

/** '30.05,31.23', a Google Maps link (…/@30.05,31.23,17z or ?q=30.05,31.23) or geo: → [lat, lng]. */
export function parseLocation(text: string): [number, number] | null {
	const t = String(text || "");
	const m = t.match(/(-?\d{1,2}\.\d{3,})\s*,\s*(-?\d{1,3}\.\d{3,})/) || t.match(/@(-?\d{1,2}\.\d+),(-?\d{1,3}\.\d+)/);
	return m ? [Number(m[1]), Number(m[2])] : null;
}
