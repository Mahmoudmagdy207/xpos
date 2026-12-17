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
			<h2 class="mb-1 text-base font-extrabold">{{ __("Link this computer") }}</h2>
			<p class="mb-4 text-sm text-muted-foreground">
				{{ __("A manager signs in once. The server gives this computer its own safe key: it only reads the menu and prices, and sales run as the signed-in cashier.") }}
			</p>
			<p class="mb-3 text-xs text-muted-foreground">{{ __("Server") }}: <span dir="ltr">{{ serverUrl }}</span></p>
			<label class="mb-1 block text-sm font-medium">{{ __("Manager email") }}</label>
			<input v-model.trim="usr" dir="ltr" autocomplete="off" class="field" />
			<label class="mb-1 mt-3 block text-sm font-medium">{{ __("Password") }}</label>
			<input v-model="pwd" dir="ltr" type="password" autocomplete="new-password" class="field" @keyup.enter="link" />

			<p v-if="message" class="mt-3 rounded-lg p-2 text-sm" :class="ok ? 'bg-green-50 text-green-800' : 'bg-red-50 text-red-700'">
				{{ message }}
			</p>

			<button class="btn-primary mt-4 w-full" :disabled="busy || !usr || !pwd" @click="link">
				{{ busy ? __("Linking...") : __("Link and restart") }}
			</button>
		</main>
	</div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ArrowLeft, KeyRound } from "lucide-vue-next";
import { __ } from "@/lib/translate";
import { getApiBaseUrl } from "@/services/electronBridge";

const serverUrl = ref("");
const usr = ref("");
const pwd = ref("");
const busy = ref(false);
const ok = ref(false);
const message = ref("");

onMounted(async () => {
	serverUrl.value = (await getApiBaseUrl()) || "";
});

async function link() {
	busy.value = true;
	message.value = "";
	const api = window.electronAPI as unknown as {
		linkDevice: (u: string, p: string) => Promise<{ ok: boolean; error?: string }>;
		relaunch: () => Promise<void>;
	};
	try {
		const result = await api.linkDevice(usr.value, pwd.value);
		pwd.value = "";
		ok.value = result.ok;
		if (result.ok) {
			message.value = __("Linked. The app restarts now.");
			setTimeout(() => void api.relaunch(), 1200);
		} else {
			message.value =
				result.error === "invalid"
					? __("Wrong email or password.")
					: result.error === "offline"
						? __("Can't reach the server.")
						: __(result.error || "Linking failed.");
		}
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
