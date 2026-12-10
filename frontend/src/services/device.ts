/**
 * This browser's device id, for profiles that only allow approved devices
 * (see xpos/xpos_restaurant/devices.py). Kept in local storage and mirrored to a cookie so the
 * server sees it on every request; if the cookie is cleared it is restored from storage.
 */
import { reactive } from "vue";

const STORAGE_KEY = "xpos_device_id";
const COOKIE = "xpos_device";

function newId(): string {
	const c = globalThis.crypto as Crypto | undefined;
	if (c?.randomUUID) return c.randomUUID();
	const bytes = new Uint8Array(16);
	c?.getRandomValues?.(bytes);
	return (
		Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("") ||
		`${Date.now()}-${Math.random()}`.replace(/\D/g, "")
	);
}

export function getDeviceId(): string {
	let id = "";
	try {
		id = localStorage.getItem(STORAGE_KEY) || "";
	} catch {
		/* storage blocked */
	}
	if (!id) {
		const fromCookie = document.cookie.split("; ").find((c) => c.startsWith(`${COOKIE}=`));
		id = fromCookie ? decodeURIComponent(fromCookie.split("=")[1]) : newId();
		try {
			localStorage.setItem(STORAGE_KEY, id);
		} catch {
			/* storage blocked */
		}
	}
	return id;
}

export function ensureDeviceCookie(): void {
	const id = getDeviceId();
	const secure = location.protocol === "https:" ? "; Secure" : "";
	document.cookie = `${COOKIE}=${encodeURIComponent(id)}; path=/; max-age=${10 * 365 * 24 * 3600}; SameSite=Lax${secure}`;
}

/** Set when the server refuses this device or the hour; App shows the DeviceGate screen. */
export const deviceGate = reactive<{ reason: "" | "device" | "hours"; message: string }>({
	reason: "",
	message: "",
});

export function noteAccessError(excType: string | undefined, rawMessage: string): void {
	// Drop the "xpos.module.ClassName: " prefix the server adds to the message.
	const message = rawMessage.replace(/^[\w.]+(?:NotApproved|OpeningHours):\s*/, "");
	if (excType === "XPosDeviceNotApproved") {
		deviceGate.reason = "device";
		deviceGate.message = message;
	} else if (excType === "XPosOutsideOpeningHours") {
		deviceGate.reason = "hours";
		deviceGate.message = message;
	}
}
