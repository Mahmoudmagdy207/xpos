<template>
	<div
		ref="menuBarRef"
		class="h-10 flex items-center gap-1 bg-background shrink-0 z-50 px-3 select-none border-b border-border shadow-sm"
		@click.self="closeAll"
	>
		<button
			v-if="staffMeals.length"
			class="order-last ms-auto h-8 px-3 flex items-center gap-1.5 rounded-lg bg-amber-100 text-amber-800 text-[13px] font-bold animate-pulse"
			@click.stop="showStaffMeals = true"
		>
			🍽️ {{ __("Staff meals") }} ({{ staffMeals.length }})
		</button>
		<!-- Temporary (owner): try the till as if the internet were down. -->
		<button
			v-if="canTestOffline"
			class="order-last h-8 px-3 flex items-center gap-1.5 rounded-lg text-[13px] font-bold"
			:class="testOffline ? 'bg-red-600 text-white animate-pulse' : 'bg-muted text-foreground hover:bg-muted/70'"
			data-testid="test-offline"
			@click.stop="toggleTestOffline"
		>
			📴 {{ testOffline ? __("Test without internet: ON (tap to end)") : __("Test without internet") }}
		</button>
		<button
			v-if="canTestOffline"
			class="order-last h-8 px-3 flex items-center gap-1.5 rounded-lg text-[13px] font-bold"
			:class="testNoPrint ? 'bg-red-600 text-white' : 'bg-muted text-foreground hover:bg-muted/70'"
			data-testid="test-no-print"
			@click.stop="toggleTestNoPrint"
		>
			🖨️ {{ testNoPrint ? __("Test without printing: ON ({0} papers)", [testPrintCount]) : __("Test without printing") }}
		</button>
		<div v-if="showPrintLog" class="fixed inset-0 z-[300] flex items-center justify-center bg-black/40" @click.self="showPrintLog = false">
			<div class="max-h-[80vh] w-[42rem] overflow-y-auto rounded-xl bg-card p-4 shadow-xl">
				<div class="mb-2 flex items-center gap-2">
					<b>🖨️ {{ __("Papers that would have printed") }} ({{ printLog.length }})</b>
					<button class="ms-auto rounded-md border border-border px-2 py-1 text-xs" @click="openTestPapers()">📂 {{ __("PDF folder") }}</button>
					<button class="rounded-md border border-border px-2 py-1 text-xs" @click="clearPrintLog">{{ __("Clear the list") }}</button>
					<button class="rounded-md bg-red-600 px-2 py-1 text-xs font-bold text-white" @click="endTestNoPrint">{{ __("End the test") }}</button>
					<button class="rounded-md border border-border px-2 py-1 text-xs" @click="showPrintLog = false">✕</button>
				</div>
				<p v-if="!printLog.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
				<div v-for="(p, i) in printLog" :key="i" class="border-t border-border py-2 text-xs">
					<div class="flex gap-2 font-semibold">
						<span dir="ltr">{{ p.at.slice(11, 19) }}</span><span>{{ __(p.kind) }}</span><span class="text-muted-foreground" dir="ltr">{{ p.target }}</span>
						<button v-if="p.file" class="ms-auto text-primary underline" @click="openTestPapers(p.file)">📄 PDF</button>
					</div>
					<div class="text-muted-foreground" dir="auto">{{ p.text }}</div>
				</div>
			</div>
		</div>
		<div v-if="askTestPassword" class="fixed inset-0 z-[300] flex items-center justify-center bg-black/40" @click.self="askTestPassword = false">
			<form class="w-80 space-y-2 rounded-xl bg-card p-4 shadow-xl" autocomplete="off" @submit.prevent="confirmTestOffline">
				<b>{{ testTarget === "print" ? `🖨️ ${__("Test without printing")}` : `📴 ${__("Test without internet")}` }}</b>
				<p class="text-xs text-muted-foreground">
					{{
						testTarget === "print"
							? __("The owner's user and password. Nothing is printed (no print window); each paper is listed instead, until you end it, restart the program, or two hours pass.")
							: __("The owner's user and password. The till then works as if the internet were down (the computer stays online) until you end it, restart the program, or two hours pass.")
					}}
				</p>
				<input v-model.trim="testUsr" class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm" dir="ltr" :placeholder="__('User (e-mail)')" autocomplete="off" />
				<input v-model="testPwd" type="password" class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm" dir="ltr" :placeholder="__('Password')" autocomplete="new-password" />
				<p v-if="testError" class="rounded bg-red-50 p-2 text-xs text-red-700">{{ testError }}</p>
				<div class="flex gap-2">
					<button type="submit" class="flex-1 rounded-md bg-red-600 px-3 py-2 text-sm font-bold text-white disabled:opacity-50" :disabled="!testUsr || !testPwd">{{ __("Start the test") }}</button>
					<button type="button" class="rounded-md border border-border px-3 py-2 text-sm" @click="askTestPassword = false">{{ __("Cancel") }}</button>
				</div>
			</form>
		</div>
		<!-- Desktop: one clean menu button; everything drops down from it. -->
		<div v-if="compact" class="relative">
			<button
				class="h-8 px-3 flex items-center gap-2 rounded-lg text-[14px] font-semibold transition-colors"
				:class="activeMenu === 'all' ? 'bg-primary/10 text-primary' : 'text-foreground hover:bg-muted'"
				@click.stop="activeMenu = activeMenu === 'all' ? null : 'all'"
			>
				<MenuIcon class="w-4 h-4" />
				<span>{{ __("Menu") }}</span>
				<ChevronDown class="w-3.5 h-3.5 transition-transform" :class="activeMenu === 'all' && 'rotate-180'" />
				<span v-if="needsAttention" class="w-2 h-2 rounded-full bg-destructive" />
			</button>
			<Transition name="menu-drop">
				<div
					v-if="activeMenu === 'all'"
					class="absolute top-full start-0 mt-1 w-[280px] max-h-[80vh] overflow-y-auto bg-popover text-popover-foreground border border-border rounded-xl shadow-xl py-2 z-[200]"
				>
					<template v-for="menu in menus" :key="menu.label">
						<template v-if="visibleItems(menu).length">
							<div class="px-4 pt-2 pb-1 text-[11px] font-bold uppercase tracking-wide text-muted-foreground">
								{{ __(menu.label) }}
							</div>
							<button
								v-for="item in visibleItems(menu)"
								:key="item.id"
								class="w-[calc(100%-12px)] mx-1.5 rounded-lg flex items-center gap-2.5 px-3 py-2 text-[14px] text-start transition-colors"
								:class="item.disabled?.() ? 'text-muted-foreground/50 cursor-default' : 'text-foreground hover:bg-muted'"
								:disabled="item.disabled?.()"
								@click.stop="!item.disabled?.() && run(item)"
							>
								<component :is="item.icon" v-if="item.icon" class="w-4 h-4 flex-shrink-0 text-muted-foreground" />
								<span>{{ __(item.label!) }}</span>
							</button>
						</template>
					</template>
					<!-- A cashier sees the sales still on this computer (and the ones that need attention). -->
					<template v-if="!showDiagnostics && (offlineStore.deadLetterCount > 0 || offlineStore.pendingCount > 0)">
						<div class="h-px bg-border mx-3 my-2" />
						<button
							class="w-[calc(100%-12px)] mx-1.5 rounded-lg flex items-center justify-between px-3 py-2 text-[14px] hover:bg-muted"
							@click.stop="activeMenu = null; showOfflinePanel = true"
						>
							<span class="flex items-center gap-2.5">
								<RefreshCw class="w-4 h-4 text-muted-foreground" />
								{{ __("Offline invoices") }}
							</span>
							<span class="text-[11px] font-bold rounded-full px-2" :class="offlineStore.deadLetterCount > 0 ? 'bg-destructive text-destructive-foreground' : 'bg-muted'">{{ offlineStore.deadLetterCount || offlineStore.pendingCount }}</span>
						</button>
					</template>
					<template v-if="showDiagnostics">
						<div class="h-px bg-border mx-3 my-2" />
						<div class="px-4 pb-1 text-[11px] font-bold uppercase tracking-wide text-muted-foreground">
							{{ __("Sync") }}
						</div>
						<button
							class="w-[calc(100%-12px)] mx-1.5 rounded-lg flex items-center justify-between px-3 py-2 text-[14px] hover:bg-muted"
							@click.stop="activeMenu = null; showOfflinePanel = true"
						>
							<span class="flex items-center gap-2.5">
								<RefreshCw class="w-4 h-4 text-muted-foreground" />
								{{ offlineStore.isOnline ? __("Sync status") : __("Offline") }}
							</span>
							<span
								v-if="offlineStore.deadLetterCount > 0"
								class="text-[11px] font-bold rounded-full bg-destructive text-destructive-foreground px-2"
								>{{ offlineStore.deadLetterCount }}</span
							>
						</button>
						<button
							v-if="errorCount > 0"
							class="w-[calc(100%-12px)] mx-1.5 rounded-lg flex items-center justify-between px-3 py-2 text-[14px] hover:bg-muted"
							@click.stop="activeMenu = null; openErrors()"
						>
							<span class="flex items-center gap-2.5">
								<Info class="w-4 h-4 text-muted-foreground" />
								{{ __("Errors") }}
							</span>
							<span class="text-[11px] font-bold rounded-full bg-muted px-2">{{ errorCount }}</span>
						</button>
					</template>
				</div>
			</Transition>
		</div>
		<template v-else>
		<div v-for="(menu, menuIndex) in menus" :key="menu.label" class="relative">
			<button
				class="px-3 h-8 flex items-center text-[14px] font-semibold rounded-lg transition-colors duration-75 outline-none"
				:class="
					activeMenu === menu.label
						? 'bg-primary/10 text-primary'
						: focusedMenuIndex === menuIndex && isMenuBarFocused && activeMenu === null
							? 'bg-muted text-foreground'
							: 'text-muted-foreground hover:bg-muted hover:text-foreground'
				"
				@click.stop="toggleMenu(menu.label, menuIndex)"
				@mouseenter="handleMenuHover(menu.label, menuIndex)"
			>
				{{ __(menu.label) }}
			</button>

			<Transition name="menu-drop">
				<div
					v-if="activeMenu === menu.label"
					class="absolute top-full start-0 min-w-[230px] bg-popover text-popover-foreground border border-border rounded-xl shadow-xl py-1.5 mt-1 z-[200]"
				>
					<template v-for="item in menu.items" :key="item.id">
						<template v-if="item.hidden?.()" />
						<div v-else-if="item.separator" class="h-px bg-border mx-2 my-1" />
						<button
							v-else
							class="w-[calc(100%-12px)] mx-1.5 rounded-lg flex items-center justify-between px-3 py-2 text-[14px] transition-colors duration-75 outline-none"
							:class="
								item.disabled?.()
									? 'text-muted-foreground/50 cursor-default'
									: focusedItemId === item.id
										? 'bg-primary/10 text-primary cursor-pointer'
										: 'text-foreground hover:bg-muted cursor-pointer'
							"
							:disabled="item.disabled?.()"
							@click.stop="!item.disabled?.() && run(item)"
							@mouseenter="!item.disabled?.() && handleItemHover(item.id)"
						>
							<div class="flex items-center gap-2.5">
								<component
									:is="item.icon"
									v-if="item.icon"
									class="w-3.5 h-3.5 flex-shrink-0"
								/>
								<span>{{ __(item.label!) }}</span>
							</div>
							<span v-if="item.shortcut" class="ms-8 text-[11px] text-muted-foreground">{{
								item.shortcut
							}}</span>
						</button>
					</template>
				</div>
			</Transition>
		</div>
		</template>
		<!-- Restaurant: WhatsApp orders waiting, as in the web POS header. -->
		<div class="flex-1" @click.self="closeAll"></div>
		<!-- Which computer and who is working: POS02 · محمد -->
		<div
			v-if="posStore.isShiftOpen"
			class="me-2 hidden items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-2 py-1 text-xs font-semibold sm:flex"
			data-testid="till-identity"
		>
			<span v-if="posStore.deviceCode" dir="ltr">💻 {{ posStore.deviceCode }}</span>
			<span v-if="posStore.deviceCode" class="text-muted-foreground">·</span>
			<span>👤 {{ authStore.userFullName || authStore.userName }}</span>
			<!-- The program's version (to check an update is installed). -->
			<span v-if="appVersion" class="font-normal text-muted-foreground" dir="ltr" data-testid="app-version">· v{{ appVersion }}</span>
		</div>
		<WebOrdersButton v-if="posStore.profileName" class="me-1 scale-90" />
		<WebOrdersButton kind="phone" v-if="posStore.profileName" class="me-1 scale-90" />
		<WebOrdersButton kind="scheduled" v-if="posStore.profileName" class="me-1 scale-90" />
	</div>

	<!-- "Sync now": how many jobs are done and which one is running. -->
	<Transition name="menu-drop">
		<div
			v-if="syncJob.active"
			class="fixed top-12 start-3 z-[300] w-72 rounded-xl border border-border bg-popover p-3 shadow-xl"
		>
			<div class="flex items-center justify-between text-sm font-bold">
				<span class="flex items-center gap-2"><RefreshCw class="h-4 w-4 animate-spin text-primary" />{{ __("Sync Now") }}</span>
				<span v-if="syncJob.total" class="text-xs text-muted-foreground">{{ syncJob.done }} / {{ syncJob.total }}</span>
			</div>
			<div class="mt-2 h-1.5 overflow-hidden rounded-full bg-muted">
				<div
					class="h-full rounded-full bg-primary transition-all"
					:style="{ width: (syncJob.total ? (syncJob.done / syncJob.total) * 100 : 5) + '%' }"
				/>
			</div>
			<div class="mt-1.5 text-xs text-muted-foreground">
				{{ __("Done") }}: {{ syncJob.done }} · {{ __("Remaining") }}: {{ Math.max(syncJob.total - syncJob.done, 0) }}
				<span v-if="syncJob.label"> · {{ __(syncJob.label) }}</span>
			</div>
		</div>
	</Transition>

	<DriverSettleDialog :open="showDriverSettle" @close="showDriverSettle = false" />
	<StaffMealsDialog :open="showStaffMeals" :meals="staffMeals" @close="showStaffMeals = false" @changed="loadStaffMeals" />
	<DriverReportDialog :open="showDriverReport" @close="showDriverReport = false" />

	<ManagerDrawerCountDialog v-if="showManagerCount" :open="showManagerCount" @close="showManagerCount = false" />
	<AboutDialog :open="showAboutDialog" @close="showAboutDialog = false" />
	<KeyboardShortcutsDialog :open="showShortcutsDialog" @close="showShortcutsDialog = false" />
	<OfflinePendingPanel :open="showOfflinePanel" @close="showOfflinePanel = false" />
</template>

<script setup lang="ts">
import { testOffline, setTestOffline, testNoPrint, testPrintCount, setTestNoPrint, testPrintLog, clearTestPrintLog, openTestPapers } from "@/services/testOffline";

import { ref, computed, inject, onMounted, onUnmounted, type Ref } from "vue";
const appVersion = ref("");
onMounted(() => {
	void (window as unknown as { electronAPI?: { getPlatformInfo?: () => Promise<{ version: string }> } }).electronAPI
		?.getPlatformInfo?.()
		.then((i) => (appVersion.value = i?.version || ""))
		.catch(() => undefined);
});
import OfflinePendingPanel from "@/components/offline/OfflinePendingPanel.vue";
import ManagerDrawerCountDialog from "@/components/dialogs/ManagerDrawerCountDialog.vue";
import WebOrdersButton from "@/components/WebOrdersButton.vue";
import { useRouter } from "vue-router";
import { usePosStore } from "@/stores/posStore";
import { useCartStore } from "@/stores/cartStore";
import { usePaymentStore } from "@/stores/paymentStore";
import { useCustomerStore } from "@/stores/customerStore";
import { useAuthStore } from "@/stores/authStore";
import { isElectron } from "@/services/electronBridge";
import { getCurrentRole, hasPermission } from "@/services/userRights";
import { call, showSuccess } from "@/services/api";
import __ from "@/lib/translate";
import { usePrintInvoice } from "@/composables/usePrintInvoice";
import AboutDialog from "@/components/dialogs/AboutDialog.vue";
import KeyboardShortcutsDialog from "@/components/dialogs/KeyboardShortcutsDialog.vue";
import {
	ShoppingCart,
	Printer,
	LogOut,
	Monitor,
	Sun,
	Moon,
	Maximize2,
	Minimize2,
	LayoutGrid,
	Calculator,
	ClipboardList,
	ArrowUpCircle,
	ArrowDownCircle,
	HelpCircle,
	Keyboard,
	Power,
	FileText,
	Receipt,
	PackageCheck,
	Barcode,
	Settings,
	Wallet,
	Landmark,
	RotateCcw,
	Repeat,
	CreditCard,
	Users,
	Pause,
	RefreshCw,
	Info,
	BarChart3,
	ShieldCheck,
	ChevronDown,
	MapPinned,
	Bike,
	KeyRound,
	Menu as MenuIcon,
	UtensilsCrossed,
	ListOrdered,
} from "lucide-vue-next";
import { useOfflineStore } from "@/stores/offlineStore";
import DriverSettleDialog from "@/components/delivery/DriverSettleDialog.vue";
import StaffMealsDialog, { type StaffMeal } from "@/components/dialogs/StaffMealsDialog.vue";
import DriverReportDialog from "@/components/delivery/DriverReportDialog.vue";
import { unseenCount as errorCount } from "@/services/errorLog";

const router = useRouter();
const posStore = usePosStore();
const { openInvoicePrintView, printLast } = usePrintInvoice();
const cartStore = useCartStore();
const paymentStore = usePaymentStore();
const customerStore = useCustomerStore();
const authStore = useAuthStore();

// ---- Test without internet (owner, temporary)
// Shown to every cashier; turning a test on needs the owner's user and password.
const canTestOffline = computed(() => isElectron());
const testTarget = ref<"offline" | "print">("offline");
const showPrintLog = ref(false);
const printLog = ref<{ at: string; kind: string; target: string; text: string; file?: string }[]>([]);
async function toggleTestNoPrint() {
	if (testNoPrint.value) {
		printLog.value = await testPrintLog();
		showPrintLog.value = true;
		return;
	}
	// The owner / admin signed in on this till: no password asked again.
	if (isOwner.value || (await ownerSignedIn())) {
		await setTestNoPrint(true);
		return;
	}
	testTarget.value = "print";
	testUsr.value = testPwd.value = testError.value = "";
	askTestPassword.value = true;
}
async function clearPrintLog() {
	await clearTestPrintLog();
	printLog.value = [];
}
async function endTestNoPrint() {
	await setTestNoPrint(false);
	showPrintLog.value = false;
}
const askTestPassword = ref(false);
const testUsr = ref("");
const testPwd = ref("");
const testError = ref("");
async function toggleTestOffline() {
	if (testOffline.value) {
		await setTestOffline(false);
		showSuccess(__("Test ended: the till is online again and sends what was kept."));
		return;
	}
	if (isOwner.value || (await ownerSignedIn())) {
		await setTestOffline(true);
		return;
	}
	testTarget.value = "offline";
	testUsr.value = testPwd.value = testError.value = "";
	askTestPassword.value = true;
}
/** The owner is the one signed in on the till: no password asked again (he is signed in). */
async function ownerSignedIn(): Promise<boolean> {
	try {
		return !!(await call<{ ok?: boolean }>("xpos.api.test_mode.may_start", {}))?.ok;
	} catch {
		return false;
	}
}
async function confirmTestOffline() {
	testError.value = "";
	try {
		await call("xpos.api.test_mode.check_admin", { usr: testUsr.value, pwd: testPwd.value });
		testPwd.value = "";
		askTestPassword.value = false;
		if (testTarget.value === "print") await setTestNoPrint(true);
		else await setTestOffline(true);
	} catch (e) {
		testError.value = e instanceof Error ? e.message : String(e);
	}
}
const toggleDarkMode = inject<() => void>("toggleDarkMode")!;
const theme = inject<Ref<"light" | "dark" | "system">>("theme")!;

const menuBarRef = ref<HTMLElement | null>(null);
const activeMenu = ref<string | null>(null);
const focusedMenuIndex = ref<number>(-1);
const focusedItemId = ref<string | null>(null);
const isMenuBarFocused = ref(false);
const isFullscreen = ref(false);
const showAboutDialog = ref(false);
const showShortcutsDialog = ref(false);

const activeMenuIdx = computed(() => {
	if (!activeMenu.value) return -1;
	return menus.value.findIndex((m) => m.label === activeMenu.value);
});

function getNavigableItems(): MenuItem[] {
	const idx = activeMenuIdx.value;
	if (idx < 0) return [];
	return menus.value[idx].items.filter((item) => !item.separator && !item.hidden?.() && !item.disabled?.());
}

function toggleMenu(label: string, menuIndex: number) {
	if (activeMenu.value === label) {
		activeMenu.value = null;
		focusedItemId.value = null;
		focusedMenuIndex.value = menuIndex;
		isMenuBarFocused.value = true;
	} else {
		activeMenu.value = label;
		focusedMenuIndex.value = menuIndex;
		focusedItemId.value = null;
		isMenuBarFocused.value = true;
	}
}

function handleMenuHover(label: string, menuIndex: number) {
	focusedMenuIndex.value = menuIndex;
	if (activeMenu.value !== null && activeMenu.value !== label) {
		activeMenu.value = label;
		focusedItemId.value = null;
	}
}

function handleItemHover(itemId: string) {
	focusedItemId.value = itemId;
}

function closeAll() {
	activeMenu.value = null;
	focusedMenuIndex.value = -1;
	focusedItemId.value = null;
	isMenuBarFocused.value = false;
}

function run(item: MenuItem) {
	closeAll();
	item.action?.();
}

function navigateMenus(delta: number) {
	const total = menus.value.length;
	const current =
		activeMenuIdx.value >= 0
			? activeMenuIdx.value
			: focusedMenuIndex.value >= 0
				? focusedMenuIndex.value
				: 0;
	const next = (((current + delta) % total) + total) % total;
	focusedMenuIndex.value = next;
	isMenuBarFocused.value = true;
	if (activeMenu.value !== null) {
		activeMenu.value = menus.value[next].label;
		focusedItemId.value = null;
	}
}

function navigateItems(delta: number) {
	if (!activeMenu.value) {
		const idx = focusedMenuIndex.value >= 0 ? focusedMenuIndex.value : 0;
		activeMenu.value = menus.value[idx]?.label ?? null;
		focusedMenuIndex.value = idx;
		isMenuBarFocused.value = true;
		const items = getNavigableItems();
		focusedItemId.value =
			items.length > 0 ? (delta > 0 ? items[0].id : items[items.length - 1].id) : null;
		return;
	}
	const items = getNavigableItems();
	if (items.length === 0) return;
	const currentIdx = focusedItemId.value ? items.findIndex((i) => i.id === focusedItemId.value) : -1;
	let next = currentIdx + delta;
	if (next < 0) next = items.length - 1;
	if (next >= items.length) next = 0;
	focusedItemId.value = items[next].id;
}

function handleKeyDown(e: KeyboardEvent) {
	if (!isMenuBarFocused.value && !activeMenu.value) return;

	const target = e.target as HTMLElement;
	if (target.tagName === "INPUT" || target.tagName === "TEXTAREA") return;

	switch (e.key) {
		case "ArrowLeft":
			e.preventDefault();
			e.stopImmediatePropagation();
			navigateMenus(-1);
			break;
		case "ArrowRight":
			e.preventDefault();
			e.stopImmediatePropagation();
			navigateMenus(1);
			break;
		case "ArrowDown":
			e.preventDefault();
			e.stopImmediatePropagation();
			navigateItems(1);
			break;
		case "ArrowUp":
			e.preventDefault();
			e.stopImmediatePropagation();
			navigateItems(-1);
			break;
		case "Enter":
		case " ":
			if (activeMenu.value && focusedItemId.value) {
				const item = getNavigableItems().find((i) => i.id === focusedItemId.value);
				if (item) {
					e.preventDefault();
					e.stopImmediatePropagation();
					run(item);
				}
			} else if (!activeMenu.value && isMenuBarFocused.value && focusedMenuIndex.value >= 0) {
				e.preventDefault();
				e.stopImmediatePropagation();
				activeMenu.value = menus.value[focusedMenuIndex.value]?.label ?? null;
				focusedItemId.value = null;
			}
			break;
		case "Escape":
			e.preventDefault();
			e.stopImmediatePropagation();
			if (activeMenu.value) {
				activeMenu.value = null;
				focusedItemId.value = null;
			} else {
				closeAll();
			}
			break;
		case "Tab":
			closeAll();
			break;
	}
}

function handleDocumentClick(e: MouseEvent) {
	if (menuBarRef.value && !menuBarRef.value.contains(e.target as Node)) {
		closeAll();
	}
}

function focusMenuBar() {
	if (activeMenu.value || isMenuBarFocused.value) {
		closeAll();
	} else {
		isMenuBarFocused.value = true;
		focusedMenuIndex.value = 0;
	}
}

// The sync badge asks for the pending/failed sales panel (the Navbar has it on the web).
const showOfflinePanel = ref(false);
const showManagerCount = ref(false);
const showDriverSettle = ref(false);
// Staff meals: who clocked in and has a meal waiting at the till (checked every minute).
const showStaffMeals = ref(false);
const staffMeals = ref<StaffMeal[]>([]);
let mealsTimer: ReturnType<typeof setInterval> | undefined;
let mealsLoaded = false;
const isOwner = ref(false);
onMounted(async () => {
	// Signed in as admin/owner on this computer counts too: when the computer's key stops working
	// the server can't be asked, and linking the computer again is exactly what fixes that.
	if (getCurrentRole() === "Administrator") isOwner.value = true;
	try {
		isOwner.value = Boolean(await call<boolean>("xpos.api.auth.is_system_manager")) || isOwner.value;
	} catch {
		/* keep what this computer knows */
	}
});
async function loadStaffMeals() {
	if (!posStore.isShiftOpen || !posStore.profileName) return;
	try {
		const before = new Set(staffMeals.value.map((m) => m.name));
		// Offline: the last list read, with what was sent / taken off on this computer.
		const { loadMeals, mealsNow } = await import("@/services/staffMealOrders");
		staffMeals.value = mealsNow(await loadMeals(posStore.profileName)).waiting as StaffMeal[];
		const fresh = staffMeals.value.filter((m) => !before.has(m.name));
		setTimeout(() => (mealsLoaded = true));
		if (mealsLoaded && fresh.length) showSuccess(__("{0} clocked in: {1}", [fresh[0].employee_name, fresh[0].item_name]));
	} catch {
		/* HR not installed or offline: no chip */
	}
}
onMounted(() => {
	loadStaffMeals();
	mealsTimer = setInterval(loadStaffMeals, 60000);
});
onUnmounted(() => clearInterval(mealsTimer));
const showDriverReport = ref(false);
const offlineStore = useOfflineStore();
// Desktop: one dropdown instead of a menu bar; sync and errors only for managers.
const compact = isElectron();
const showDiagnostics = computed(() => hasPermission("view_expected_amount"));
const needsAttention = computed(
	() => showDiagnostics.value && (offlineStore.deadLetterCount > 0 || errorCount.value > 0 || !offlineStore.isOnline),
);
function visibleItems(menu: Menu) {
	return menu.items.filter((item) => !item.separator && !item.hidden?.());
}
function openErrors() {
	window.dispatchEvent(new CustomEvent("xpos:open-error-inspector"));
}
function openOfflinePanel() {
	showOfflinePanel.value = true;
}

onMounted(() => {
	window.addEventListener("xpos:open-offline-panel", openOfflinePanel);
	window.addEventListener("xpos:focus-menubar", focusMenuBar);
	window.addEventListener("keydown", handleKeyDown);
	document.addEventListener("click", handleDocumentClick);
});

onUnmounted(() => {
	window.removeEventListener("xpos:open-offline-panel", openOfflinePanel);
	window.removeEventListener("xpos:focus-menubar", focusMenuBar);
	window.removeEventListener("keydown", handleKeyDown);
	document.removeEventListener("click", handleDocumentClick);
});

async function toggleFullscreen() {
	if (!document.fullscreenElement) {
		await document.documentElement.requestFullscreen();
		isFullscreen.value = true;
	} else {
		await document.exitFullscreen();
		isFullscreen.value = false;
	}
}

const syncJob = ref({ active: false, done: 0, total: 0, label: "" });
let stopSyncListener: (() => void) | undefined;

async function triggerSync() {
	if (!isElectron() || !window.electronAPI?.triggerSync || syncJob.value.active) return;
	syncJob.value = { active: true, done: 0, total: 0, label: "Receipt Design" };
	try {
		// First what the cashier asked for: the receipt layout, then prices and items (main process).
		await posStore.refreshReceiptContext(posStore.profileName);
		// A cashier's "Sync now" also sends the sales set aside after errors (the owner / admin
		// retries those from Offline invoices).
		const started = await window.electronAPI.triggerSync(!isOwner.value);
		void offlineStore.loadPendingInvoices();
		if (!started) showSuccess(__("A sync is already running"));
		else showSuccess(__("Sync finished"));
	} finally {
		syncJob.value.active = false;
	}
}

onMounted(() => {
	stopSyncListener = (window.electronAPI as any)?.onSyncStatus?.(
		(st: { phase: string; table?: string; done?: number; total?: number }) => {
			if (st.phase === "job" && syncJob.value.active) {
				syncJob.value.done = st.done || 0;
				syncJob.value.total = st.total || 0;
				syncJob.value.label = st.table || "";
			}
		},
	);
});
onUnmounted(() => stopSyncListener?.());

// Ctrl+D: settle drivers (from anywhere on the till).
function onSettleShortcut(e: KeyboardEvent) {
	if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && (e.code === "KeyD" || e.key.toLowerCase() === "d") && posStore.isShiftOpen) {
		e.preventDefault();
		showDriverSettle.value = true;
	}
}
onMounted(() => window.addEventListener("keydown", onSettleShortcut, true));
onUnmounted(() => window.removeEventListener("keydown", onSettleShortcut, true));

interface MenuItem {
	id: string;
	label?: string;
	icon?: object;
	shortcut?: string;
	separator?: boolean;
	disabled?: () => boolean;
	hidden?: () => boolean;
	action?: () => void;
}

interface Menu {
	label: string;
	items: MenuItem[];
}

const allMenus = computed<Menu[]>(() => [
	{
		label: "File",
		items: [
			{
				id: "new-sale",
				label: "New Sale",
				icon: ShoppingCart,
				shortcut: "Ctrl+N",
				action: () => {
					window.dispatchEvent(new CustomEvent("xpos:clear-cart"));
					router.push("/pos");
				},
			},
			{
				id: "repeat-invoice",
				label: "Repeat Invoice",
				icon: Repeat,
				shortcut: "Ctrl+G",
				action: () => {
					window.dispatchEvent(new CustomEvent("xpos:show-repeat-dialog"));
				},
			},
			{
				id: "return-invoice",
				label: "Return Invoice",
				icon: RotateCcw,
				shortcut: "Ctrl+R",
				hidden: () => !hasPermission("sale_return"),
				disabled: () => !posStore.allowReturn,
				action: () => {
					window.dispatchEvent(new CustomEvent("xpos:show-return-dialog"));
				},
			},
			{ id: "sep-f0", separator: true },
			{
				id: "print-last",
				label: "Print Last Receipt",
				icon: Printer,
				shortcut: "Ctrl+P",
				hidden: () => !hasPermission("allow_reprint_invoice"),
				action: () => {
					void printLast();
				},
			},
			{ id: "sep-f1", separator: true },
			{
				id: "printers",
				label: "Printers",
				icon: Printer,
				action: () => router.push("/printers"),
			},
			{
				id: "staff",
				label: "Staff",
				icon: Users,
				hidden: () => !hasPermission("view_expected_amount"),
				action: () => router.push("/staff"),
			},
			{
				id: "delivery-zones",
				label: "Delivery zones",
				icon: MapPinned,
				hidden: () => !hasPermission("view_expected_amount"),
				action: () => router.push("/delivery-zones"),
			},
			{
				id: "server-key",
				label: "Link this computer",
				icon: KeyRound,
				// Only the owner (System Manager) can link a computer, so only they see it.
				hidden: () => !isElectron() || !isOwner.value,
				action: () => router.push("/server-key"),
			},
			{
				id: "receipt-design",
				label: "Receipt Design",
				icon: Receipt,
				hidden: () => !hasPermission("view_expected_amount"),
				action: () => router.push("/receipt-design"),
			},
			{
				id: "settings",
				label: "Settings",
				icon: Settings,
				shortcut: "Ctrl+,",
				action: () => router.push("/settings"),
			},
			{
				id: "role-permissions",
				label: "Role Permissions",
				icon: ShieldCheck,
				hidden: () => isElectron() || !authStore.canManagePermissions,
				action: () => router.push("/role-permissions"),
			},
			{ id: "sep-f2", separator: true },
			{
				id: "signout",
				label: "Sign Out",
				icon: LogOut,
				action: () => authStore.logout(),
			},
			...(isElectron()
				? [
						{ id: "sep-f3", separator: true },
						{
							id: "exit",
							label: "Exit",
							icon: Power,
							shortcut: "Alt+F4",
							action: () => window.close(),
						},
					]
				: []),
		],
	},
	{
		label: "Sales",
		items: [
			{
				id: "goto-pos",
				hidden: () => isElectron(),
				label: "Point of Sale",
				icon: LayoutGrid,
				shortcut: "Alt+1",
				action: () => router.push("/pos"),
			},
			{
				id: "staff-meals",
				label: "Staff meals",
				icon: UtensilsCrossed,
				disabled: () => !posStore.isShiftOpen,
				action: () => {
					loadStaffMeals();
					showStaffMeals.value = true;
				},
			},
			{
				id: "driver-settle",
				label: "Settle drivers",
				icon: Bike,
				shortcut: "Ctrl+D",
				disabled: () => !posStore.isShiftOpen,
				action: () => (showDriverSettle.value = true),
			},
			{
				id: "active-orders",
				label: "Active orders",
				icon: ListOrdered,
				shortcut: "Ctrl+O",
				disabled: () => !posStore.isShiftOpen,
				action: () => (cartStore.showActiveOrders = true),
			},
			{
				id: "goto-tables",
				label: "Tables",
				icon: LayoutGrid,
				hidden: () => {
					const v = (posStore.posProfile as Record<string, unknown> | null)?.xpos_enable_tables;
					return !(v === 1 || v === true);
				},
				action: () => router.push("/tables"),
			},
			{
				id: "goto-orders",
				label: "Orders",
				icon: FileText,
				shortcut: "Alt+2",
				action: () => router.push("/orders"),
			},
			{ id: "sep-sales1", separator: true },
			{
				id: "process-payment",
				hidden: () => isElectron(),
				label: "Process Payment",
				icon: CreditCard,
				shortcut: "F4",
				disabled: () => cartStore.items.length === 0 || !posStore.isShiftOpen,
				action: () => {
					if (cartStore.items.length > 0 && posStore.isShiftOpen) {
						cartStore.openPaymentDialog();
					}
				},
			},
			{
				id: "select-customer",
				hidden: () => isElectron(),
				label: "Select Customer",
				icon: Users,
				shortcut: "F6",
				action: () => {
					customerStore.showCustomerDialog = true;
				},
			},
			{
				id: "held-invoices",
				label: "Held Invoices",
				icon: Pause,
				shortcut: "F8",
				action: () => {
					cartStore.showDraftDialog = true;
				},
			},
		],
	},
	{
		label: "Reports",
		items: [
			{
				id: "driver-report",
				label: "Drivers report",
				icon: Bike,
				action: () => (showDriverReport.value = true),
			},
			{
				id: "goto-reports",
				label: "Report Catalog",
				icon: BarChart3,
				shortcut: "Alt+8",
				action: () => router.push("/reports"),
			},
		],
	},
	{
		label: "Purchasing",
		items: [
			{
				id: "goto-purchase-order",
				label: "Purchase Order",
				icon: ClipboardList,
				shortcut: "Alt+3",
				action: () => router.push("/purchase-order"),
			},
			{
				id: "goto-purchase-invoice",
				label: "Purchase Invoice",
				icon: Receipt,
				shortcut: "Alt+4",
				action: () => router.push("/purchase-invoices"),
			},
			{
				id: "goto-stock-receiving",
				label: "Stock Receiving",
				icon: PackageCheck,
				shortcut: "Alt+5",
				action: () => router.push("/stock-receiving"),
			},
		],
	},
	{
		label: "Finance",
		items: [
			{
				id: "goto-expenses",
				label: "Expenses",
				icon: Wallet,
				shortcut: "Alt+6",
				action: () => router.push("/expenses"),
			},
			{
				id: "goto-bank-drops",
				label: "Bank Drops",
				icon: Landmark,
				shortcut: "Alt+7",
				action: () => router.push("/bank-drops"),
			},
		],
	},
	{
		label: "View",
		items: [
			{
				id: "fullscreen",
				label: isFullscreen.value ? "Exit Full Screen" : "Toggle Full Screen",
				icon: isFullscreen.value ? Minimize2 : Maximize2,
				shortcut: "F11",
				action: toggleFullscreen,
			},
			{
				id: "theme",
				label:
					theme.value === "dark"
						? "Switch to Light"
						: theme.value === "light"
							? "Switch to System"
							: "Switch to Dark",
				icon: theme.value === "dark" ? Sun : theme.value === "light" ? Monitor : Moon,
				action: () => toggleDarkMode(),
			},
			{ id: "sep-v1", separator: true },
			{
				id: "goto-barcode-print",
				label: "Barcode Printer",
				icon: Barcode,
				shortcut: "Alt+8",
				action: () => router.push("/barcode-print"),
			},
		],
	},
	{
		label: "Shift",
		items: [
			{
				id: "drawer-count",
				label: "Count the Drawer",
				icon: Calculator,
				disabled: () => !posStore.isShiftOpen,
				action: () => {
					// A manager here gets the full screen; at a cashier's till the manager signs off in a dialog.
					if (hasPermission("view_expected_amount")) router.push("/drawer-count");
					else showManagerCount.value = true;
				},
			},
			{
				id: "close-shift",
				label: "Close Shift",
				icon: LogOut,
				shortcut: "Ctrl+Shift+O",
				hidden: () => !hasPermission("close_shift"),
				disabled: () => !posStore.isShiftOpen,
				action: () => {
					posStore.showClosingDialog = true;
					posStore.fetchClosingData();
				},
			},
			{ id: "sep-s1", separator: true },
			{
				id: "cash-deposit",
				label: "Cash Deposit",
				icon: ArrowUpCircle,
				shortcut: "Ctrl+Shift+D",
				disabled: () => !posStore.allowCashDeposit || !posStore.isShiftOpen,
				action: () => paymentStore.openCashMovement("deposit"),
			},
			{
				id: "expense",
				label: "Cash Expense",
				icon: ArrowDownCircle,
				shortcut: "Ctrl+E",
				disabled: () => !posStore.allowPosExpense || !posStore.isShiftOpen,
				action: () => paymentStore.openCashMovement("expense"),
			},
			{
				id: "staff-cash",
				label: "Advance / bonus for an employee",
				icon: ArrowDownCircle,
				disabled: () => !posStore.allowPosExpense || !posStore.isShiftOpen,
				action: () => void import("@/services/staffCash").then(({ openStaffCash }) => openStaffCash()),
			},
			...(isElectron()
				? [
						{ id: "sep-s2", separator: true },
						{
							id: "sync-now",
							label: "Sync Now",
							icon: RefreshCw,
							shortcut: "Ctrl+Shift+S",
							action: () => triggerSync(),
						},
					]
				: []),
		],
	},
	{
		label: "Help",
		items: [
			{
				id: "shortcuts",
				label: "Keyboard Shortcuts",
				icon: Keyboard,
				shortcut: "Ctrl+/",
				action: () => {
					showShortcutsDialog.value = true;
				},
			},
			{ id: "sep-h1", separator: true },
			{
				id: "about",
				label: "About X POS",
				icon: Info,
				action: () => {
					showAboutDialog.value = true;
				},
			},
		],
	},
]);

// The restaurant desktop app is a selling till: purchasing and back-office
// finance stay on the web desk.
const DESKTOP_HIDDEN_MENUS = new Set(["Purchasing", "Finance", "View", "Help"]);
const DESKTOP_HIDDEN_ITEMS = new Set(["Barcode Printer"]);

const menus = computed<Menu[]>(() =>
	isElectron()
		? allMenus.value
				.filter((m) => !DESKTOP_HIDDEN_MENUS.has(m.label))
				.filter((m) => m.label !== "Reports" || hasPermission("view_expected_amount"))
				.map((m) => ({ ...m, items: m.items.filter((i) => !DESKTOP_HIDDEN_ITEMS.has(i.label ?? "")) }))
		: allMenus.value,
);
</script>

<style scoped>
.menu-drop-enter-active,
.menu-drop-leave-active {
	transition:
		opacity 0.08s ease,
		transform 0.08s ease;
}

.menu-drop-enter-from,
.menu-drop-leave-to {
	opacity: 0;
	transform: translateY(-3px);
}
</style>
