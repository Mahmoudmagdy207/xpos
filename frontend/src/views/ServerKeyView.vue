<template>
	<div class="flex h-dvh flex-col bg-muted/40 text-foreground">
		<header class="flex items-center gap-2 border-b border-border bg-card px-4 py-2">
			<router-link
				to="/pos"
				class="flex items-center gap-2 rounded-lg px-2 py-1 text-sm text-muted-foreground no-underline hover:bg-muted"
			>
				<ArrowLeft class="h-4 w-4 rtl:rotate-180" /> {{ __("POS") }}
			</router-link>
			<div class="flex items-center gap-2 text-lg font-extrabold">
				<KeyRound class="h-6 w-6 text-primary" /> {{ __("Server key") }}
			</div>
		</header>

		<main class="mx-auto mt-8 w-full max-w-md rounded-xl border border-border bg-card p-5">
			<p class="mb-4 text-sm text-muted-foreground">
				{{ __("Paste the key of the desktop user (kak-desktop@kak.local). It can only read the menu and prices; sales run as the signed-in cashier.") }}
			</p>
			<p class="mb-3 text-xs text-muted-foreground">{{ __("Server") }}: <span dir="ltr">{{ serverUrl }}</span></p>
			<label class="mb-1 block text-sm font-medium">API Key</label>
			<input v-model.trim="apiKey" dir="ltr" autocomplete="off" class="field" />
			<label class="mb-1 mt-3 block text-sm font-medium">API Secret</label>
			<input v-model.trim="apiSecret" dir="ltr" type="password" autocomplete="new-password" class="field" />

			<p v-if="message" class="mt-3 rounded-lg p-2 text-sm" :class="ok ? 'bg-green-50 text-green-800' : 'bg-red-50 text-red-700'">
				{{ message }}
			</p>

			<div class="mt-4 flex gap-2">
				<button class="btn-ghost" :disabled="busy || !apiKey || !apiSecret" @click="test">{{ __("Test Connection") }}</button>
				<button class="btn-primary" :disabled="busy || !tested" @click="save">{{ __("Save and restart") }}</button>
			</div>
		</main>
	</div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ArrowLeft, KeyRound } from "lucide-vue-next";
import { __ } from "@/lib/translate";
import { getApiBaseUrl } from "@/services/electronBridge";

const serverUrl = ref("");
const apiKey = ref("");
const apiSecret = ref("");
const busy = ref(false);
const tested = ref(false);
const ok = ref(false);
const message = ref("");

onMounted(async () => {
	serverUrl.value = (await getApiBaseUrl()) || "";
});

async function test() {
	busy.value = true;
	message.value = "";
	try {
		const result = await window.electronAPI!.testErpNext({
			url: serverUrl.value,
			apiKey: apiKey.value,
			apiSecret: apiSecret.value,
		});
		ok.value = tested.value = !!result.success;
		message.value = result.success ? __("The key works.") : result.error || __("The key did not work.");
	} finally {
		busy.value = false;
	}
}

async function save() {
	busy.value = true;
	try {
		await window.electronAPI!.db.setMeta("api_key", apiKey.value);
		await window.electronAPI!.db.setMeta("api_secret", apiSecret.value);
		apiSecret.value = "";
		message.value = __("Saved. The app restarts now.");
		ok.value = true;
		setTimeout(() => void (window.electronAPI as unknown as { relaunch: () => Promise<void> }).relaunch(), 1200);
	} finally {
		busy.value = false;
	}
}
</script>

<style scoped>
.field { width: 100%; border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 8px 10px; font-size: 14px; }
.btn-primary { border-radius: 8px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 8px 16px; font-size: 14px; font-weight: 700; }
.btn-ghost { border-radius: 8px; border: 1px solid hsl(var(--border)); padding: 8px 14px; font-size: 14px; }
button:disabled { opacity: .5; }
</style>
