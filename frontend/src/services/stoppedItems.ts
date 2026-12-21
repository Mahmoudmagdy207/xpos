/**
 * Items stopped in this till's branch (set by the manager on the "Stop items" screen).
 * Refreshed every minute while online; the last list is kept for offline use.
 */
import { ref } from "vue";
import { call } from "@/services/api";

const KEY = "xpos_stopped_items";
function cached(): string[] {
	try {
		return JSON.parse(localStorage.getItem(KEY) || "[]");
	} catch {
		return [];
	}
}

export const stoppedItems = ref<Set<string>>(new Set(cached()));
let timer: ReturnType<typeof setInterval> | undefined;
let profile = "";

export function isStopped(itemCode?: string | null): boolean {
	return !!itemCode && stoppedItems.value.has(itemCode);
}

export async function refreshStoppedItems(): Promise<void> {
	if (!profile) return;
	try {
		const list = (await call<string[]>("xpos.api.stopped_items.get_stopped_items", { pos_profile: profile })) || [];
		stoppedItems.value = new Set(list);
		localStorage.setItem(KEY, JSON.stringify(list));
	} catch {
		/* offline or an older server: keep the last list */
	}
}

export function watchStoppedItems(posProfile: string | null | undefined): void {
	if (!posProfile || posProfile === profile) return;
	profile = posProfile;
	void refreshStoppedItems();
	if (timer) clearInterval(timer);
	timer = setInterval(() => void refreshStoppedItems(), 60_000);
}
