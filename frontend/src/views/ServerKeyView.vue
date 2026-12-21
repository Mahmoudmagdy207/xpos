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
				{{ __("The admin signs in once. The server gives this computer its own safe key: it only reads the menu and prices, and sales run as the signed-in cashier.") }}
			</p>
			<p class="mb-3 text-xs text-muted-foreground">{{ __("Server") }}: <span dir="ltr">{{ serverUrl }}</span></p>
			<label class="mb-1 block text-sm font-medium">{{ __("Admin email") }}</label>
			<input v-model.trim="usr" dir="ltr" autocomplete="off" class="field" />
			<label class="mb-1 mt-3 block text-sm font-medium">{{ __("Password") }}</label>
			<input v-model="pwd" dir="ltr" type="password" autocomplete="new-password" class="field" @keyup.enter="next" />

			<!-- Step 2 (owner): which device is this computer? -->
			<div v-if="choices.length" class="mt-4 space-y-2" data-testid="link-choices">
				<p class="text-sm font-bold">{{ __("Which cashier device is this computer?") }}</p>
				<label
					v-for="c in choices"
					:key="c.name"
					class="flex cursor-pointer items-center gap-2 rounded-lg border p-2 text-sm"
					:class="pick === c.name ? 'border-primary bg-primary/5' : 'border-border'"
				>
					<input v-model="pick" type="radio" :value="c.name" />
					<b dir="ltr">{{ c.code }}</b>
					<span class="flex-1 truncate">{{ c.device_name }}</span>
					<span v-if="c.branch" class="text-xs">🏪 {{ c.branch }}</span>
					<span v-if="c.this" class="text-xs text-green-700">{{ __("this computer") }}</span>
					<span v-else-if="c.removed" class="text-xs text-muted-foreground">{{ __("removed") }}</span>
				</label>
				<label
					class="flex cursor-pointer items-center gap-2 rounded-lg border p-2 text-sm"
					:class="pick === '' ? 'border-primary bg-primary/5' : 'border-border'"
				>
					<input v-model="pick" type="radio" value="" />
					<b>{{ __("A new device") }}</b>
				</label>
				<p class="text-xs text-muted-foreground">
					{{ __("Pick the old one when this computer replaces it or was installed again: it keeps its code, branch and receipt numbers.") }}
				</p>
			</div>

			<p v-if="message" class="mt-3 rounded-lg p-2 text-sm" :class="ok ? 'bg-green-50 text-green-800' : 'bg-red-50 text-red-700'">
				{{ message }}
			</p>

			<button class="btn-primary mt-4 w-full" :disabled="busy || !usr || !pwd" @click="next">
				{{ busy ? __("Linking...") : choices.length || listed ? __("Link and restart") : __("Next") }}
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

interface Choice {
	name: string;
	code: string;
	device_name: string;
	branch: string;
	removed: number;
	this: boolean;
}
const choices = ref<Choice[]>([]);
const pick = ref("");
const listed = ref(false);

type LinkApi = {
	linkDevice: (
		u: string,
		p: string,
		o?: { list?: boolean; replace?: string },
	) => Promise<{ ok: boolean; error?: string; choices?: Choice[] }>;
	relaunch: () => Promise<void>;
};

async function next() {
	if (listed.value) return link();
	busy.value = true;
	message.value = "";
	try {
		const res = await (window.electronAPI as unknown as LinkApi).linkDevice(usr.value, pwd.value, { list: true });
		if (!res.ok) {
			ok.value = false;
			message.value = res.error === "invalid" ? __("Wrong email or password.") : __("Can't reach the server.");
			return;
		}
		listed.value = true;
		choices.value = res.choices || [];
		pick.value = choices.value.find((c) => c.this)?.name || "";
		if (!choices.value.length) await link(); // only the owner chooses; others link as this computer
	} finally {
		busy.value = false;
	}
}

async function link() {
	busy.value = true;
	message.value = "";
	const api = window.electronAPI as unknown as LinkApi;
	try {
		const chosen = choices.value.find((c) => c.name === pick.value);
		const result = await api.linkDevice(usr.value, pwd.value, chosen && !chosen.this ? { replace: chosen.name } : {});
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
