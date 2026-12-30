<template>
	<button
		type="button"
		class="fixed bottom-3 inset-s-3 z-50 flex h-9 min-w-9 items-center justify-center gap-1 rounded-full border border-border bg-card/95 px-3 text-sm font-bold text-foreground shadow-md backdrop-blur hover:bg-muted disabled:opacity-60 print:hidden"
		:title="isArabic ? 'English' : 'العربية'"
		:disabled="busy"
		data-testid="language-toggle"
		@click="toggle"
	>
		<Languages class="h-4 w-4" />
		<span>{{ isArabic ? "EN" : "ع" }}</span>
	</button>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { Languages } from "lucide-vue-next";
import { call } from "@/services/api";

const busy = ref(false);
const onLogin = () => location.pathname.includes("/login");
const isArabic = computed(() =>
	onLogin() ? localStorage.getItem("xpos_login_lang") !== "en" : (document.documentElement.lang || "").startsWith("ar"),
);

async function toggle() {
	if (busy.value) return;
	busy.value = true;
	const next = isArabic.value ? "en" : "ar";
	// Remembered on this computer: the sign-in screen follows it.
	try {
		localStorage.setItem("xpos_login_lang", next);
	} catch {
		/* storage blocked */
	}
	if (!onLogin()) {
		try {
			await call("xpos.api.restaurant.set_language", { lang: next });
		} catch {
			// Offline or not allowed: nothing to switch.
			busy.value = false;
			return;
		}
	}
	window.location.reload();
}
</script>
