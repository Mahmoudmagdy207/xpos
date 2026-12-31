import { __ } from "@/lib/translate";
import "@fontsource/cairo/arabic-400.css";
import "@fontsource/cairo/arabic-600.css";
import "@fontsource/cairo/arabic-700.css";
import "./style.css";
import { createApp } from "vue";
import { createPinia } from "pinia";
import App from "./App.vue";
import { router } from "./router";
import { showError } from "@/services/api";
import { captureError } from "@/services/errorLog";
import { isElectron, getApiBaseUrl, warmApiCredentials } from "@/services/electronBridge";
import { usePosStore } from "./stores/posStore";
import { initializeNamespaces } from "./utils";
import { dayjs } from "@/utils/datetime";
import translate from "./lib/translate";

if (!isElectron() && import.meta.env.PROD) {
	if ("serviceWorker" in navigator) {
		navigator.serviceWorker
			.register("/xpos/sw.js", { scope: "/xpos/" })
			.then((registration) => {
				console.log("[XPOS PWA] Service worker registered for", registration.scope);

				registration.addEventListener("updatefound", () => {
					const installing = registration.installing;
					if (!installing) return;
					installing.addEventListener("statechange", () => {
						if (installing.state === "installed" && navigator.serviceWorker.controller) {
							// Inside the desk (manager screens) update quietly; the POS asks first.
							const embedded = window.self !== window.top;
							if (embedded || confirm("A new version of X POS is available. Reload to update?")) {
								installing.postMessage({ type: "SKIP_WAITING" });
								window.location.reload();
							}
						}
					});
				});

				setInterval(
					() => {
						registration.update();
					},
					60 * 60 * 1000,
				);
			})
			.catch((error) => {
				console.error("[XPOS PWA] Service worker registration failed:", error);
			});
	}
} else {
	getApiBaseUrl().then((url) => {
		console.log("[XPOS Electron] Server URL:", url);
	});
	warmApiCredentials().then(() => {
		console.log("[XPOS Electron] API credentials cache warmed");
	});
	// A new version downloaded in the background installs when the app is next closed.
	window.electronAPI?.update?.onStatus?.((status) => {
		if (status?.status !== "downloaded") return;
		import("@/services/api").then(({ showSuccess }) =>
			showSuccess(__("A new version is ready. It installs the next time you close the app.")),
		);
	});
	// Currency symbols arrive with the first sync; refresh them whenever a sync finishes.
	window.electronAPI?.onSyncComplete?.((summary) => {
		import("@/stores/posStore").then(async ({ usePosStore }) => {
			const pos = usePosStore();
			await pos.reloadLocalProfile();
			// New prices / items show on the till without closing and opening the app.
			if (summary?.pulled && pos.profileName) {
				const { useItemStore } = await import("@/stores/itemStore");
				await useItemStore().fetchItems(pos.profileName);
				await useItemStore().fetchCategories();
			}
		});
		import("@/composables/useCurrency").then(({ resetCurrencyCache, primeCurrencyCache }) => {
			resetCurrencyCache();
			return primeCurrencyCache();
		});
	});
	window.electronAPI?.onMainError?.((err) => {
		captureError({
			source: "main",
			title: `Main process: ${err.message}`,
			message: err.message,
			traceback: err.stack,
		});
	});
}

async function initializeBrowserStorage(): Promise<void> {
	if (isElectron()) return;
	if (!usePosStore().useOfflineMode) return;

	try {
		const { ensureDatabaseReady } = await import("@/services/idbService");
		await ensureDatabaseReady();
	} catch (error) {
		console.warn("[XPOS] Browser storage initialization failed", error);
	}
}

interface DesktopBoot {
	lang?: string;
	rtl?: boolean;
	messages?: Record<string, string>;
	currencies?: unknown[];
}

function applyDesktopBoot(boot: DesktopBoot): void {
	window.xpos = window.xpos || ({} as typeof window.xpos);
	const target = window.xpos as unknown as { boot?: Record<string, unknown>; _messages?: Record<string, string> };
	target.boot = { ...(target.boot || {}), currencies: boot.currencies || [] };
	target._messages = boot.messages || {};
	if (boot.lang) document.documentElement.lang = boot.lang;
	document.documentElement.dir = boot.rtl ? "rtl" : "ltr";
}

/**
 * The web page gets translations and currency symbols in its server-rendered boot data; the
 * desktop app has no such page, so it asks the server once and keeps a copy for offline starts.
 */
async function initializeDesktopBoot(): Promise<void> {
	if (!isElectron()) return;
	const { getDb } = { getDb: () => window.electronAPI!.db };
	let hadCache = false;
	try {
		const cached = await getDb().getMeta("desktop_boot");
		if (cached) {
			applyDesktopBoot(JSON.parse(cached));
			hadCache = true;
		}
	} catch {
		/* first start */
	}
	const refresh = async () => {
		try {
			const { call } = await import("@/services/api");
			const boot = await call<DesktopBoot>("xpos.api.settings.get_desktop_boot");
			if (!boot) return;
			const text = JSON.stringify(boot);
			const before = await getDb().getMeta("desktop_boot");
			await getDb().setMeta("desktop_boot", text);
			// New words (after an update) are used right away by the screens opened from now on.
			if (before !== text) applyDesktopBoot(boot);
			// First time (or the language changed): reload once so every screen uses it.
			if (before !== text && (!hadCache || JSON.parse(before || "{}").lang !== boot.lang)) {
				window.location.reload();
			}
		} catch (error) {
			console.warn("[XPOS] Desktop boot refresh failed", error);
		}
	};
	void refresh();
}

async function initializeCurrencyMeta(): Promise<void> {
	try {
		const { primeCurrencyCache } = await import("@/composables/useCurrency");
		await primeCurrencyCache();
	} catch (error) {
		console.warn("[XPOS] Currency metadata initialization failed", error);
	}
}

async function initializeNumberFormat(): Promise<void> {
	try {
		const { numberFormatSettings, setNumberFormatSettings } = await import("@/utils/numberFormat");
		if ((window.xpos?.boot as any)?.xpos_number_format) {
			numberFormatSettings();
			return;
		}

		const { getCachedERPSettings } = await import("@/services/dbBridge");
		const cached = (await getCachedERPSettings()) as { number_format?: unknown } | null;
		if (cached?.number_format) {
			setNumberFormatSettings(cached.number_format as Parameters<typeof setNumberFormatSettings>[0]);
		}
	} catch (error) {
		console.warn("[XPOS] Number format initialization failed", error);
	}
}

(async () => {
	// Desktop: values missing from the browser storage come back from the local database first.
	if (isElectron()) {
		try {
			const { startDatabaseStorage, startStorageMirror } = await import("@/services/storageMirror");
			// Phase 3: the database only; if that cannot start, phase 2 (mirror) so nothing stops.
			if (!(await startDatabaseStorage().catch(() => false))) await startStorageMirror();
		} catch (error) {
			console.warn("[XPOS] Storage mirror failed to start", error);
		}
	}
	const app = createApp(App);
	const pinia = createPinia();
	window.__ = translate;
	app.use(pinia);
	app.use(router);
	initializeNamespaces();
	await initializeBrowserStorage();
	await initializeDesktopBoot();
	await initializeCurrencyMeta();
	await initializeNumberFormat();
	app.config.globalProperties.$dayjs = dayjs;
	app.config.errorHandler = (err: unknown, _instance: unknown, info: string) => {
		console.error("X POS Error:", err, info);
		const message = err instanceof Error ? err.message : String(err);
		captureError({
			source: "renderer",
			title: `Vue error: ${message}`,
			message,
			traceback: err instanceof Error ? err.stack : undefined,
			meta: { info },
		});
		showError(`Error: ${message}`);
	};

	window.addEventListener("error", (event) => {
		const err = event.error;
		captureError({
			source: "renderer",
			title: `Uncaught: ${event.message}`,
			message: err instanceof Error ? err.message : event.message,
			traceback: err instanceof Error ? err.stack : undefined,
			meta: { filename: event.filename, lineno: event.lineno, colno: event.colno },
		});
	});
	window.addEventListener("unhandledrejection", (event) => {
		const reason = event.reason;
		const message = reason instanceof Error ? reason.message : String(reason);
		captureError({
			source: "promise",
			title: `Unhandled rejection: ${message}`,
			message,
			traceback: reason instanceof Error ? reason.stack : undefined,
		});
	});

	app.mount("#app");

	// Closings made while the server was unreachable are sent once it answers again (browser and desktop).
	import("@/services/pendingClosings").then(({ startPendingClosingSync, requestPersistentStorage }) => {
		if (!isElectron()) requestPersistentStorage();
		startPendingClosingSync();
	});
})();
