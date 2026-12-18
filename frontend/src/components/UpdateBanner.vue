<template>
	<div
		v-if="state === 'downloading' || state === 'downloaded'"
		class="fixed bottom-3 start-3 z-[90] flex items-center gap-3 rounded-xl border border-border bg-card px-4 py-2 text-sm shadow-xl"
		data-testid="update-banner"
	>
		<template v-if="state === 'downloading'">
			<span>⬇️ {{ __("Downloading the new version") }} {{ percent }}%</span>
		</template>
		<template v-else>
			<span>✅ {{ __("A new version is ready") }}</span>
			<button class="rounded-lg bg-primary px-3 py-1 font-semibold text-primary-foreground" @click="install">
				{{ __("Restart now") }}
			</button>
		</template>
	</div>
</template>

<script setup lang="ts">
// Desktop only: shows the download of a new version and a "Restart now" button, so nobody has
// to guess when closing the app will install it.
import { onBeforeUnmount, onMounted, ref } from "vue";
import { __ } from "@/lib/translate";

type UpdateApi = {
	check: () => Promise<unknown>;
	install: () => Promise<void>;
	onStatus: (cb: (s: Record<string, unknown>) => void) => () => void;
};

const state = ref("");
const percent = ref(0);
let off: (() => void) | undefined;
let timer: ReturnType<typeof setInterval> | undefined;

const api = (): UpdateApi | undefined =>
	(window as unknown as { electronAPI?: { update?: UpdateApi } }).electronAPI?.update;

function install() {
	void api()?.install();
}

onMounted(() => {
	const u = api();
	if (!u) return;
	off = u.onStatus((s) => {
		const st = String(s.status || "");
		if (st === "downloading") percent.value = Number(s.percent || 0);
		if (st === "downloading" || st === "downloaded") state.value = st;
	});
	// Look again every 10 minutes while the app is open.
	timer = setInterval(() => void u.check().catch(() => undefined), 10 * 60 * 1000);
});
onBeforeUnmount(() => {
	off?.();
	if (timer) clearInterval(timer);
});
</script>
