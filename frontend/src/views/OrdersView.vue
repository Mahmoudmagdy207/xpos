<template>
	<!-- The branch limits what this cashier sees: the last invoices only, no amounts. -->
	<div v-if="restrictedView || unlockedView" class="h-full min-h-0 flex flex-col" data-testid="orders-restricted">
		<div class="flex flex-wrap items-center gap-2 border-b border-border/60 px-4 py-3">
			<FileText class="h-5 w-5 text-primary" />
			<h1 class="text-base font-semibold">{{ unlockedView ? __("All the branch's invoices") : __("Recent invoices") }}</h1>
			<input v-if="unlockedView" v-model="allDay" type="date" class="rounded-lg border border-border bg-background px-2 py-1 text-sm" @change="loadAll" />
			<input v-if="unlockedView" v-model.trim="allSearch" class="rounded-lg border border-border bg-background px-2 py-1 text-sm" :placeholder="__('Search')" @keyup.enter="loadAll" />
			<span v-if="!unlockedView && cashierRules.last_n" class="text-xs text-muted-foreground">{{ __("Last {0}", [String(cashierRules.last_n)]) }}</span>
			<span v-if="cashierRules.hide_minutes" class="text-xs text-muted-foreground">· {{ __("{0} minutes", [String(cashierRules.hide_minutes)]) }}</span>
			<span v-if="unlockedView && allLocal" class="rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-800">📴 {{ __("No internet: this computer's invoices only") }}</span>
			<span v-if="copiesLeft() >= 0" class="rounded-full bg-muted px-2 py-0.5 text-xs">🧾 {{ __("Customer copies left: {0}", [String(copiesLeft())]) }}</span>
			<!-- The customer copy with the order's / items' notes (off: like the receipt). -->
			<label class="flex items-center gap-1.5 rounded-lg border border-border px-2 py-1 text-xs" data-testid="copy-with-notes">
				<input v-model="copyWithNotes" type="checkbox" /> 🖨 {{ __("Customer copy with the notes") }}
			</label>
			<button v-if="!unlockedView" class="ms-auto rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-muted" data-testid="orders-unlock" @click="openAllInvoices">🔓 {{ __("Show all invoices") }}</button>
		</div>
		<div class="min-h-0 flex-1 space-y-2 overflow-y-auto p-3 sm:p-4">
			<p v-if="!recentRows.length" class="py-10 text-center text-sm text-muted-foreground">{{ __("No orders found") }}</p>
			<Card v-for="r in recentRows" :key="r.key" class="p-3 sm:p-4">
				<div class="flex flex-wrap items-center gap-2">
					<div class="min-w-0 flex-1">
						<div class="flex items-center gap-2 text-sm font-semibold">
							<User class="h-3 w-3" /> {{ r.customer || __("Unknown Customer") }}
							<Badge v-if="r.type" variant="secondary" class="text-[10px]">{{ __(r.type) }}</Badge>
							<Badge v-if="r.waiting || (r.local && r.local.status !== 'synced')" variant="warning" class="text-[10px]">{{ __("Pending sync") }}</Badge>
							<Badge v-if="r.isReturn" variant="destructive" class="text-[10px]">↩ {{ __("Return") }}</Badge>
						</div>
						<div class="mt-0.5 flex flex-wrap gap-x-3 text-xs text-muted-foreground">
							<span dir="ltr">{{ r.label }}</span>
							<span class="flex items-center gap-1"><Clock class="h-3 w-3" /> {{ r.time }}</span>
							<span v-if="r.till && r.till !== posStore.profileName">🖥 {{ r.till }}</span>
							<span v-if="r.device || r.local" dir="ltr" data-testid="order-device">💻 {{ r.device || posStore.deviceCode }}</span>
						</div>
					</div>
					<b v-if="r.total !== undefined" class="text-sm" :class="r.isReturn ? 'text-red-600' : ''">{{ money(r.total) }}</b>
					<button v-if="unlockedView && !r.isReturn" class="rounded-lg border border-primary/40 px-3 py-1.5 text-sm text-primary hover:bg-primary/5" data-testid="order-details-btn" @click="openDetails(r)">📋 {{ __("Details") }}</button>
					<button v-if="!r.waiting" class="rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-muted" :disabled="busy === r.key" @click="reprintKitchenFor(r)">🍳 {{ __("Kitchen again") }}</button>
					<button v-if="!r.waiting" class="rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-muted" :disabled="busy === r.key" @click="printOrder(r)">🧾 {{ __("Print the order") }}</button>
					<button
						v-if="!r.waiting"
						class="rounded-lg border border-amber-300 px-3 py-1.5 text-sm text-amber-700 hover:bg-amber-50 disabled:opacity-40"
						:disabled="busy === r.key || (!unlockedView && copiesLeft() === 0)"
						@click="printCopy(r)"
					>
						📄 {{ __("Customer copy") }}
					</button>
				</div>
			</Card>
		</div>

		<OrderDetailsDialog
			:open="!!detailsRow"
			:invoice="detailsRow?.name || ''"
			:local-data="detailsRow?.local ? parseData(detailsRow.local.data) : null"
			:local-id="detailsRow?.localId"
			:acting-as="openedBy"
			@close="detailsRow = null"
			@done="loadAll"
		/>

		<div v-if="unlockOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" @click.self="unlockOpen = false">
			<form class="w-full max-w-sm space-y-3 rounded-2xl bg-card p-4" autocomplete="off" @submit.prevent="unlock">
				<b>🔓 {{ __("Show all invoices") }}</b>
				<p class="text-xs text-muted-foreground">{{ __("The branch manager (or the owner) types their user and password. The invoices stay shown until you leave this screen.") }}</p>
				<input v-model.trim="mgrUser" class="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" dir="ltr" :placeholder="__('Manager user')" autocomplete="off" />
				<input v-model="mgrPass" type="password" class="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" dir="ltr" :placeholder="__('Password')" autocomplete="new-password" />
				<p v-if="unlockError" class="text-sm text-red-600">{{ unlockError }}</p>
				<div class="flex gap-2">
					<button type="submit" class="rounded-lg bg-primary px-4 py-2 text-sm font-bold text-primary-foreground disabled:opacity-50" :disabled="!mgrUser || !mgrPass || busy === 'unlock'">{{ __("Open") }}</button>
					<button type="button" class="rounded-lg border border-border px-4 py-2 text-sm" @click="unlockOpen = false">{{ __("Cancel") }}</button>
				</div>
			</form>
		</div>
	</div>

	<div v-else class="h-full min-h-0 flex flex-col">
		<div v-if="localInvoices.length > 0" class="shrink-0 px-3 sm:px-4 pt-3 space-y-2">
			<div class="flex items-center gap-2">
				<CloudOff class="h-4 w-4 text-amber-500" />
				<h3 class="text-sm font-semibold text-foreground">
					{{ __("Unsynced (local)") }}
				</h3>
				<Badge variant="secondary" class="text-[10px]">{{ localInvoices.length }}</Badge>
			</div>
			<Card
				v-for="inv in localInvoices"
				:key="inv.id"
				class="p-3 sm:p-4 cursor-pointer transition-all duration-200 border-amber-300/60 dark:border-amber-800/60 hover:border-primary/40 hover:shadow-md"
				@click="viewLocalInvoice(inv)"
			>
				<div class="flex items-center gap-2 sm:gap-4">
					<div class="min-w-0 flex-1">
						<div class="flex items-center gap-2 mb-1 flex-wrap">
							<User class="h-3 w-3 shrink-0" />
							<span class="font-semibold text-foreground text-sm leading-tight">{{
								inv.customer_name || __("Unknown Customer")
							}}</span>
							<Badge :variant="localStatusVariant(inv.status)" class="text-[10px]">
								{{ localStatusLabel(inv.status) }}
							</Badge>
						</div>
						<div
							class="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground"
						>
							<span class="truncate max-w-35 sm:max-w-none">LOCAL-{{ inv.id }}</span>
							<span v-if="inv.created_at" class="flex items-center gap-1 whitespace-nowrap">
								<Clock class="h-3 w-3 shrink-0" />
								{{ formatDateTime(inv.created_at) }}
							</span>
						</div>
						<p v-if="inv.error" class="text-xs text-destructive mt-0.5 truncate">
							{{ inv.error }}
						</p>
					</div>
					<div class="text-end shrink-0">
						<div class="font-bold text-foreground text-base sm:text-lg leading-tight">
							{{ money(inv.grand_total || 0) }}
						</div>
					</div>
					<ChevronRight class="w-4 h-4 sm:w-5 sm:h-5 text-muted-foreground/40 shrink-0" />
				</div>
			</Card>
		</div>

		<div class="flex-1 min-h-0">
			<ListView
				:title="__('Order History')"
				:doctype="posStore.invoiceType"
				:fields="[
					'name',
					'customer',
					'customer_name',
					'posting_date',
					'posting_time',
					'grand_total',
					'net_total',
					'paid_amount',
					'change_amount',
					'outstanding_amount',
					'total_taxes_and_charges',
					'status',
					'is_return',
					'return_against',
					'pos_profile',
					'owner',
				]"
				:base-filters="{
					docstatus: 1,
					is_pos: 1,
					pos_profile: posStore.profileName,
				}"
				:default-page-size="20"
				:empty-title="__('No orders found')"
				:empty-description="__('Try adjusting your filters')"
				:empty-icon="FileText"
				item-key="name"
			>
				<template #item="{ item: order }">
					<Card
						class="p-3 sm:p-4 cursor-pointer transition-all duration-200 border-border/60 dark:border-transparent hover:border-primary/40 hover:shadow-md dark:hover:bg-accent/50 dark:hover:shadow-primary/5"
						@click="viewOrder(order)"
					>
						<div class="flex items-center gap-2 sm:gap-4">
							<div class="min-w-0 flex-1">
								<div class="flex items-center gap-2 mb-1 flex-wrap">
									<User class="h-3 w-3 shrink-0" />
									<span class="font-semibold text-foreground text-sm leading-tight">{{
										order.customer_name || order.customer
									}}</span>
									<Badge :variant="statusVariant(order.status)" class="text-[10px]">
										{{ __(order.status) }}
									</Badge>
								</div>
								<div
									class="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground"
								>
									<span
										class="flex items-center gap-1 min-w-0 truncate max-w-30 sm:max-w-none"
									>
										{{ order.name }}
									</span>
									<span class="flex items-center gap-1 whitespace-nowrap">
										<CalendarIcon class="h-3 w-3 shrink-0" />
										{{ formatDate(order.posting_date) }}
									</span>
									<span
										v-if="order.posting_time"
										class="flex items-center gap-1 whitespace-nowrap"
									>
										<Clock class="h-3 w-3 shrink-0" />
										{{ formatTime(String(order.posting_time)) }}
									</span>
								</div>
							</div>

							<div class="text-end shrink-0">
								<div class="font-bold text-foreground text-base sm:text-lg leading-tight">
									{{ money(order.grand_total) }}
								</div>
								<div class="flex flex-col items-end gap-0 text-xs">
									<span class="text-muted-foreground whitespace-nowrap">
										Paid:
										{{ money((order.paid_amount || 0) - (order.change_amount || 0)) }}
									</span>
									<span
										v-if="order.total_taxes_and_charges"
										class="text-muted-foreground hidden sm:inline whitespace-nowrap"
									>
										Tax: {{ money(Number(order.total_taxes_and_charges) || 0) }}
									</span>
								</div>
							</div>
							<button
								class="shrink-0 rounded-lg border border-border px-2 py-1 text-xs hover:bg-muted"
								:disabled="busy === order.name"
								@click.stop="reprintKitchenFor({ key: order.name, name: order.name, label: order.name, customer: order.customer_name || '', type: '', time: '', at: 0 })"
							>
								🍳 {{ __("Kitchen again") }}
							</button>
							<ChevronRight class="w-4 h-4 sm:w-5 sm:h-5 text-muted-foreground/40 shrink-0" />
						</div>
					</Card>
				</template>
			</ListView>
		</div>

		<ReceiptPreviewDialog
			v-model:open="showDetails"
			:invoice="selectedOrder"
			@close="showDetails = false"
			@order-return="openOrderReturn"
		/>
		<!-- The restaurant's return (also without internet, for a sale kept on this computer). -->
		<OrderDetailsDialog
			:open="!!detailsRow"
			:invoice="detailsRow?.name || ''"
			:local-data="detailsRow?.local ? parseData(detailsRow.local.data) : null"
			:local-id="detailsRow?.localId"
			@close="detailsRow = null"
			@done="afterOrderReturn"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount } from "vue";
import { cashierRules, copiesLeft, countOfflineCopy, loadCashierRules } from "@/services/cashierRules";
import { buildPackingSlipHtml, type PackingSlip } from "@/services/packing";
import { printReceiptHtml, usePrintInvoice } from "@/composables/usePrintInvoice";
import { buildReceiptHtml } from "@/services/receiptTemplate";
import { getCachedReceiptContext } from "@/services/dbBridge";
import { isNetworkError, showSuccess } from "@/services/api";
import { ref, onMounted } from "vue";
import { usePosStore } from "@/stores/posStore";
import { useMoney } from "@/composables/useMoney";
import type { Invoice } from "@/types/pos.types";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { FileText, ChevronRight, User, Calendar as CalendarIcon, Clock, CloudOff } from "lucide-vue-next";
import ListView from "@/components/core/ListView.vue";
import OrderDetailsDialog from "@/components/orders/OrderDetailsDialog.vue";
import __ from "@/lib/translate";
import ReceiptPreviewDialog from "@/components/dialogs/ReceiptPreviewDialog.vue";
import { call, showError } from "@/services/api";
import { useOfflineStore } from "@/stores/offlineStore";
import { isElectron } from "@/services/electronBridge";
import { getAllPendingInvoices } from "@/services/dbBridge";
import { queueAction, localNow } from "@/services/offlineActions";
import { dbDate } from "@/utils/dbTime";

/** A local time from the database: a Date or "YYYY-MM-DD hh:mm:ss" text. */
function asDate(raw: unknown): Date {
	return dbDate(raw);
}

interface LocalInvoice {
	id: number;
	customer_name?: string;
	grand_total?: number;
	status: string;
	created_at?: string;
	error?: string;
	data: unknown;
}

const posStore = usePosStore();
const { money } = useMoney();
const selectedOrder = ref<Invoice | null>(null);
const showDetails = ref(false);
const localInvoices = ref<LocalInvoice[]>([]);

async function loadLocalInvoices() {
	if (!isElectron()) return;
	try {
		const rows = (await getAllPendingInvoices()) as unknown as (LocalInvoice & {
			data: unknown;
		})[];
		// Only unsynced real invoices (skip held drafts and already-synced ones,
		// which show up in the server-backed list below), newest first.
		localInvoices.value = rows
			.filter((r) => {
				if (r.status === "synced") return false;
				const d = parseData(r.data);
				return !d?.is_draft;
			})
			.sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")));
	} catch (error) {
		console.error("Error loading local invoices:", error);
		localInvoices.value = [];
	}
}

function parseData(data: unknown): Record<string, unknown> | null {
	if (!data) return null;
	if (typeof data === "string") {
		try {
			return JSON.parse(data);
		} catch {
			return null;
		}
	}
	return data as Record<string, unknown>;
}

function viewLocalInvoice(inv: LocalInvoice) {
	const d = parseData(inv.data);
	if (!d) {
		showError(__("Could not read this invoice's details"));
		return;
	}
	selectedOrder.value = {
		...(d as unknown as Invoice),
		name: `LOCAL-${inv.id}`,
		customer_name: inv.customer_name || (d.customer_name as string) || (d.customer as string),
		grand_total: inv.grand_total ?? (d.grand_total as number),
	};
	showDetails.value = true;
}

/** Return of a sale from its details: the restaurant's return dialog (works offline). */
function openOrderReturn(order: Invoice) {
	const name = String(order.name || "");
	const local = name.startsWith("LOCAL-") ? localInvoices.value.find((i) => `LOCAL-${i.id}` === name) : undefined;
	detailsRow.value = {
		key: name,
		name,
		label: name,
		customer: String(order.customer_name || ""),
		type: "",
		time: "",
		at: Date.now(),
		local,
		localId: local ? String((local as LocalInvoice & { local_id?: string }).local_id || "") || undefined : undefined,
	};
}

function afterOrderReturn() {
	detailsRow.value = null;
	void loadLocalInvoices();
}

function localStatusLabel(status: string): string {
	if (status === "dead_letter") return __("Needs attention");
	if (status === "pending") return __("Pending sync");
	if (status === "syncing") return __("Syncing");
	if (status === "failed") return __("Sync failed");
	if (status === "synced") return __("Synced");
	return status;
}

function localStatusVariant(
	status: string,
): "default" | "success" | "warning" | "destructive" | "secondary" | "outline" {
	if (status === "synced") return "success";
	if (status === "failed" || status === "dead_letter") return "destructive";
	if (status === "syncing") return "default";
	return "warning";
}

function formatDateTime(value: string): string {
	if (!value) return "";
	const d = dbDate(value);
	if (Number.isNaN(d.getTime())) return "";
	return d.toLocaleString(undefined, {
		month: "short",
		day: "numeric",
		hour: "2-digit",
		minute: "2-digit",
	});
}

onMounted(async () => {
	await loadLocalInvoices();
	await loadCashierRules(posStore.profileName);
	// Keep the managers who may open the invoices on this computer (for use without internet).
	if (isElectron()) void call("xpos.api.cashier_invoices.get_invoice_unlockers", { pos_profile: posStore.profileName }).catch(() => undefined);
	if (unlockedView.value) await loadAll();
	else if (restrictedView.value) await loadRecent();
	// A sale waiting to go up: the list is read again until it is on the server (no more "waiting").
	refreshTimer = setInterval(() => {
		if (busy.value || !recentRows.value.some((r) => r.local && !(r.local as { server_name?: string }).server_name)) return;
		void (async () => {
			await loadLocalInvoices();
			if (unlockedView.value) await loadAll();
			else if (restrictedView.value) await loadRecent();
		})();
	}, 15_000);
});
let refreshTimer: ReturnType<typeof setInterval> | null = null;
onBeforeUnmount(() => {
	if (refreshTimer) clearInterval(refreshTimer);
});

// ---------------------------------------------------------------- the branch's limits

interface RecentRow {
	key: string;
	name: string;
	label: string;
	customer: string;
	type: string;
	time: string;
	at: number;
	local?: LocalInvoice;
	till?: string;
	total?: number;
	isReturn?: boolean;
	/** The cashier computer's own id of the sale (to find it on the server later). */
	localId?: string;
	/** The cashier computer it came from (BR04-POS02). */
	device?: string;
	/** A return made here without internet, not on the server yet (nothing to print from it). */
	waiting?: boolean;
}

const detailsRow = ref<RecentRow | null>(null);
/** Who opened the invoices here (their powers and name are used for returns). */
const openedBy = ref<{ user: string; full_name: string } | null>(null);
function openDetails(r: RecentRow) {
	detailsRow.value = r;
}

const { openInvoicePrintView } = usePrintInvoice();
const unlockedNow = ref(false);
const restrictedView = computed(() => !!cashierRules.value.restricted && !cashierRules.value.unlocked && !unlockedNow.value);
// Opened by the branch manager: every invoice of the branch (all tills), with amounts.
// The owner (no cashier limits) on the desktop: the branch's invoices straight away (the old
// order history list is empty on a till).
const unlockedView = computed(
	() => (!!cashierRules.value.restricted && (unlockedNow.value || !!cashierRules.value.unlocked)) || (isElectron() && !cashierRules.value.restricted),
);
// Today on this computer's clock (toISOString is UTC: before 2 am Cairo it gave yesterday).
const allDay = ref((() => {
	const d = new Date();
	const p = (n: number) => String(n).padStart(2, "0");
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
})());
const allSearch = ref("");
const recentRows = ref<RecentRow[]>([]);
const busy = ref("");
const unlockOpen = ref(false);
const mgrUser = ref("");
const mgrPass = ref("");
const unlockError = ref("");
/** Opened without internet: the list comes from the sales kept on this computer. */
const allLocal = ref(false);

function hm(d: Date): string {
	return Number.isNaN(d.getTime()) ? "" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}
/** The server's "19:51:14.2" shown like this computer's own times ("07:51 PM"). */
function hmText(t: unknown): string {
	const m = /^(\d{1,2}):(\d{2})/.exec(String(t || ""));
	return m ? hm(new Date(2000, 0, 1, Number(m[1]), Number(m[2]))) : "";
}

/** No internet: the sales of today already sent from this computer still show (from its own
 * copy), so a customer copy can be printed of them. */
async function addKeptSent(rows: RecentRow[]) {
	const seen = new Set(rows.map((r) => r.key));
	const kept = ((await getAllPendingInvoices().catch(() => [])) || []) as unknown as (LocalInvoice & { server_name?: string })[];
	const today = new Date().toDateString();
	for (const inv of kept) {
		if (!inv.server_name || ["deleted", "cancelled"].includes(String(inv.status))) continue;
		const d = parseData(inv.data) || {};
		if (d.is_draft) continue;
		const at = asDate(inv.created_at);
		if (at.toDateString() !== today || seen.has(`LOCAL-${inv.id}`)) continue;
		rows.push({
			key: `LOCAL-${inv.id}`,
			name: String(inv.server_name),
			label: String(inv.server_name),
			customer: inv.customer_name || String(d.customer_name || ""),
			type: String(d.xpos_order_type || ""),
			time: hm(at),
			at: at.getTime() || Date.now(),
			local: inv,
		});
	}
}

async function loadRecent() {
	const rows: RecentRow[] = [];
	// Sales still on this computer (not on the server yet).
	for (const inv of localInvoices.value) {
		const d = parseData(inv.data) || {};
		const at = asDate(inv.created_at);
		rows.push({
			key: `LOCAL-${inv.id}`,
			name: `LOCAL-${inv.id}`,
			label: `LOCAL-${inv.id}`,
			customer: inv.customer_name || String(d.customer_name || ""),
			type: String(d.xpos_order_type || ""),
			time: hm(at),
			at: at.getTime() || Date.now(),
			local: inv,
		});
	}
	let serverFailed = false;
	try {
		// The open shift only (its name on the server; not there yet: nothing of it on the server).
		const shift = await posStore.knownServerShift();
		const server = shift
			? (await call<Record<string, string>[]>("xpos.api.cashier_invoices.recent", { pos_profile: posStore.profileName, opening_shift: shift })) || []
			: [];
		for (const r of server) {
			const at = new Date(String(r.creation || "").replace(" ", "T"));
			rows.push({ key: r.name, name: r.name, label: r.name, customer: r.customer_name || "", type: r.xpos_order_type || "", time: hmText(r.posting_time) || hm(at), at: at.getTime() || 0, device: r.xpos_device || "" });
		}
	} catch (error) {
		if (!isNetworkError(error)) showError(error instanceof Error ? error.message : String(error));
		else serverFailed = true;
	}
	if (serverFailed || !useOfflineStore().isOnline) await addKeptSent(rows);
	// The same limits on what this computer holds.
	const minutes = cashierRules.value.hide_minutes || 0;
	let list = rows.sort((a, b) => b.at - a.at);
	if (minutes) list = list.filter((r) => Date.now() - r.at <= minutes * 60_000);
	if (cashierRules.value.last_n) list = list.slice(0, cashierRules.value.last_n);
	recentRows.value = list;
}

/** Every sale kept on this computer (sent or not) for the chosen day, with amounts. */
async function loadAllLocal() {
	const rows = ((await getAllPendingInvoices().catch(() => [])) || []) as unknown as (LocalInvoice & { server_name?: string; local_id?: string })[];
	const q = allSearch.value.toLowerCase();
	const list: RecentRow[] = [];
	for (const inv of rows) {
		if (["deleted", "cancelled"].includes(String(inv.status))) continue;
		const d = parseData(inv.data) || {};
		if (d.is_draft) continue;
		// The database may hand the time over as a Date (not text): either way, this computer's day.
		const at = dbDate(inv.created_at);
		const p = (n: number) => String(n).padStart(2, "0");
		const day = Number.isNaN(at.getTime()) ? "" : `${at.getFullYear()}-${p(at.getMonth() + 1)}-${p(at.getDate())}`;
		if (allDay.value && day && day !== allDay.value) continue;
		const label = String(inv.server_name || `LOCAL-${inv.id}`);
		const customer = inv.customer_name || String(d.customer_name || "");
		if (q && !label.toLowerCase().includes(q) && !customer.toLowerCase().includes(q)) continue;
		list.push({
			key: `LOCAL-${inv.id}`,
			name: inv.server_name ? String(inv.server_name) : `LOCAL-${inv.id}`,
			label,
			customer,
			type: String(d.xpos_order_type || ""),
			time: hm(at),
			at: at.getTime() || 0,
			till: String(d.pos_profile || posStore.profileName),
			total: Number(d.grand_total ?? inv.grand_total) || 0,
			local: inv,
			isReturn: !!d.is_return,
			localId: inv.local_id ? String(inv.local_id) : undefined,
		});
	}
	// Returns made here without internet: shown at once, waiting for the server.
	const { pendingActions } = await import("@/services/offlineActions");
	for (const a of pendingActions("order_return")) {
		let data: Record<string, unknown> = {};
		try {
			data = JSON.parse(String((a.args as { data?: string }).data || "{}"));
		} catch {
			/* keep the amount only */
		}
		const at = new Date(String(data.at || "").replace(" ", "T"));
		const label = String(a.label || data.invoice || "");
		if (q && !label.toLowerCase().includes(q)) continue;
		list.push({
			key: `RET-${a.id}`,
			name: label,
			label,
			customer: "",
			type: "",
			time: hm(at),
			at: at.getTime() || Date.now(),
			total: -(Number(a.amount) || 0),
			isReturn: true,
			waiting: true,
		});
	}
	recentRows.value = list.sort((a, b) => b.at - a.at);
}

async function loadAll() {
	busy.value = "all";
	// No internet: this computer's own sales (not the last list read online).
	if (!navigator.onLine && isElectron()) allLocal.value = true;
	if (allLocal.value) {
		try {
			await loadAllLocal();
		} finally {
			busy.value = "";
		}
		return;
	}
	try {
		const rows = (await call<Record<string, any>[]>("xpos.api.cashier_invoices.all_invoices", { pos_profile: posStore.profileName, day: allDay.value, search: allSearch.value || undefined })) || [];
		recentRows.value = rows.map((r) => ({
			key: r.name,
			name: r.name,
			label: r.name,
			customer: r.customer_name || "",
			type: r.xpos_order_type || "",
			time: hmText(r.posting_time),
			at: new Date(String(r.creation || "").replace(" ", "T")).getTime() || 0,
			till: r.pos_profile,
			total: Number(r.grand_total) || 0,
			isReturn: !!r.is_return,
			device: r.xpos_device || "",
		}));
	} catch (error) {
		if (isNetworkError(error) && isElectron()) {
			allLocal.value = true;
			await loadAllLocal();
		} else showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = "";
	}
}

async function reprintKitchenFor(r: RecentRow) {
	busy.value = r.key;
	try {
		const { reprintKitchen } = await import("@/services/kitchen");
		let order: Parameters<typeof reprintKitchen>[1];
		if (r.local) {
			const d = parseData(r.local.data) || {};
			order = {
				ref: r.label,
				orderNo: r.label,
				orderType: String(d.xpos_order_type || ""),
				table: String(d.xpos_table || ""),
				customer: r.customer,
				notes: String(d.pos_notes || ""),
				items: ((d.items as Record<string, unknown>[]) || []).map((i) => ({
					item_code: String(i.item_code || ""),
					item_name: String(i.item_name || i.item_code || ""),
					item_group: String(i.item_group || ""),
					qty: Number(i.qty) || 0,
					notes: String(i.pos_notes || ""),
				})),
			};
		} else {
			const o = await call<{ customer_name: string; order_type: string; table: string; notes: string; items: { item_code: string; item_name: string; item_group: string; qty: number; notes: string }[] }>(
				"xpos.api.cashier_invoices.order_items",
				{ pos_profile: posStore.profileName, invoice: r.name },
			);
			order = { ref: r.name, orderNo: await kitchenNo(r), orderType: o.order_type, table: o.table, customer: o.customer_name, notes: o.notes, items: o.items };
		}
		if (reprintKitchen(posStore.posProfile as never, order)) showSuccess(__("Sent to the kitchen printer again"));
		else showError(__("No kitchen printer for these items."));
	} catch (error) {
		showError(isNetworkError(error) ? __("This needs the internet.") : error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = "";
	}
}

/** The number the kitchen paper had: a sale made here keeps its number here ("LOCAL-184" → #184)
 * after it went up as ACC-SINV-2027-00002 (that would print #2). */
async function keptSale(r: RecentRow): Promise<{ no: string; at?: Date }> {
	const at = r.at ? new Date(r.at) : undefined;
	if (r.local) return { no: r.label, at };
	if (!isElectron()) return { no: r.name, at };
	const kept = ((await getAllPendingInvoices().catch(() => [])) || []) as unknown as { id: number; server_name?: string; created_at?: unknown }[];
	const row = kept.find((k) => k.server_name === r.name);
	// Made here: its own number and the time it was made (the server's is when it went up).
	return row ? { no: `LOCAL-${row.id}`, at: dbDate(row.created_at) } : { no: r.name, at };
}
async function kitchenNo(r: RecentRow): Promise<string> {
	return (await keptSale(r)).no;
}

async function printOrder(r: RecentRow) {
	busy.value = r.key;
	try {
		const { no, at } = await keptSale(r);
		let slip: PackingSlip;
		if (r.local) {
			const d = parseData(r.local.data) || {};
			slip = {
				title: __("Order"),
				invoice: no,
				at,
				orderType: String(d.xpos_order_type || ""),
				table: String(d.xpos_table || ""),
				customer: r.customer,
				items: ((d.items as Record<string, unknown>[]) || []).map((i) => ({ item_name: String(i.item_name || i.item_code || ""), qty: Number(i.qty) || 0, notes: String(i.pos_notes || "") })),
			};
		} else {
			const o = await call<{ customer_name: string; order_type: string; table: string; items: { item_name: string; qty: number; notes: string }[] }>(
				"xpos.api.cashier_invoices.order_items",
				{ pos_profile: posStore.profileName, invoice: r.name },
			);
			slip = { title: __("Order"), invoice: no, at, orderType: o.order_type, table: o.table, customer: o.customer_name, items: o.items };
		}
		await printReceiptHtml(buildPackingSlipHtml(slip));
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = "";
	}
}

/** The customer copy with the notes (the cashier ticks it when the customer wants them). */
const copyWithNotes = ref(false);

async function printCopy(r: RecentRow) {
	if (copiesLeft() === 0) return;
	busy.value = r.key;
	try {
		if (r.local) {
			// On this computer only: printed here, counted here, recorded on the server later.
			const d = parseData(r.local.data) || {};
			const snapshot = d.receipt as Record<string, unknown> | undefined;
			const context = await getCachedReceiptContext(posStore.profileName);
			if (!snapshot || !context) {
				showError(__("The receipt layout is not available offline. Reprint this sale from Order History once back online."));
				return;
			}
			countOfflineCopy(posStore.profileName, r.name);
			await printReceiptHtml(buildReceiptHtml({ ...(snapshot as object), name: r.name, xpos_copy: true, print_notes: copyWithNotes.value } as never, context));
		} else {
			const res = await call<{ left: number }>("xpos.api.cashier_invoices.customer_copy", { pos_profile: posStore.profileName, invoice: r.name });
			if (cashierRules.value.copies !== undefined && cashierRules.value.copies >= 0) cashierRules.value.copies_used = (cashierRules.value.copies_used || 0) + 1;
			// On the cashier's own receipt printer, with the receipt design (like after paying).
			const context = await getCachedReceiptContext(posStore.profileName);
			if (context) {
				const receipt = await call<Record<string, unknown>>("xpos.api.cashier_invoices.receipt_data", { pos_profile: posStore.profileName, invoice: r.name });
				await printReceiptHtml(buildReceiptHtml({ ...receipt, print_notes: copyWithNotes.value } as never, context));
			} else {
				await openInvoicePrintView(r.name, undefined, { notes: copyWithNotes.value });
			}
			if (res && res.left >= 0) showSuccess(__("Customer copies left: {0}", [String(res.left)]));
		}
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = "";
	}
}

/** The owner or this branch's manager signed in here: the invoices open without asking for a
 * password again (he is already signed in). Anyone else types a manager's user and password. */
async function openAllInvoices() {
	const { useAuthStore } = await import("@/stores/authStore");
	const { getActingUser } = await import("@/services/electronBridge");
	const auth = useAuthStore();
	// The signed-in user's account (the code or name typed at sign-in is not the account).
	const me = String(getActingUser() || auth.userEmail || auth.userName || "");
	const list = ((await call<{ user: string; full_name: string }[]>("xpos.api.cashier_invoices.get_invoice_unlockers", { pos_profile: posStore.profileName }).catch(() => [])) || []) as {
		user: string;
		full_name: string;
	}[];
	const mine = me ? list.find((u) => u.user.toLowerCase() === me.toLowerCase()) : undefined;
	if (!mine) {
		unlockOpen.value = true;
		return;
	}
	busy.value = "unlock";
	try {
		const res = await call<{ manager?: string; user?: string }>("xpos.api.cashier_invoices.unlock_self", { pos_profile: posStore.profileName });
		openedBy.value = { user: res?.user || mine.user, full_name: res?.manager || mine.full_name };
		unlockedNow.value = true;
		await loadAll();
	} catch (error) {
		if (isNetworkError(error) && isElectron()) {
			openedBy.value = { user: mine.user, full_name: mine.full_name };
			queueAction({ kind: "invoice_unlock", method: "xpos.api.cashier_invoices.log_offline_unlock", args: { pos_profile: posStore.profileName, manager: mine.user, at: localNow() }, label: mine.full_name });
			unlockedNow.value = true;
			allLocal.value = true;
			await loadAll();
		} else showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = "";
	}
}

async function unlock() {
	busy.value = "unlock";
	unlockError.value = "";
	try {
		const res = await call<{ manager?: string; user?: string }>("xpos.api.cashier_invoices.unlock", { pos_profile: posStore.profileName, usr: mgrUser.value, pwd: mgrPass.value });
		if (res?.user) openedBy.value = { user: res.user, full_name: res.manager || res.user };
		unlockedNow.value = true;
		unlockOpen.value = false;
		await loadAll();
	} catch (error) {
		if (isNetworkError(error) && isElectron()) {
			try {
				await unlockOffline();
			} catch (e) {
				unlockError.value = e instanceof Error ? e.message : String(e);
			}
		} else unlockError.value = error instanceof Error ? error.message : String(error);
	} finally {
		mgrPass.value = "";
		busy.value = "";
	}
}

/**
 * Without internet: the managers who may open the invoices are kept on this computer, and the
 * password is checked against the one this computer already knows for them (they signed in here
 * before). The opening is recorded on the server when the connection returns.
 */
async function unlockOffline() {
	const list = ((await call<{ user: string; full_name: string }[]>("xpos.api.cashier_invoices.get_invoice_unlockers", { pos_profile: posStore.profileName }).catch(() => [])) || []) as {
		user: string;
		full_name: string;
	}[];
	const typed = mgrUser.value.trim().toLowerCase();
	const who = list.find((u) => u.user.toLowerCase() === typed);
	if (!who) throw new Error(__("This user does not have the power to approve this (or was never seen on this computer)."));
	const desk = (window as unknown as { electronAPI?: { db?: { verifyPassword?: (u: string, p: string) => Promise<boolean> } } }).electronAPI;
	const ok = await desk?.db?.verifyPassword?.(who.user, mgrPass.value).catch(() => false);
	if (!ok) throw new Error(__("Wrong user or password (without internet only users who signed in on this computer can approve)."));
	openedBy.value = { user: who.user, full_name: who.full_name };
	queueAction({ kind: "invoice_unlock", method: "xpos.api.cashier_invoices.log_offline_unlock", args: { pos_profile: posStore.profileName, manager: who.user, at: localNow() }, label: who.full_name });
	unlockedNow.value = true;
	unlockOpen.value = false;
	allLocal.value = true;
	await loadAll();
}

onBeforeUnmount(() => {
	// Leaving the screen closes the invoices again.
	if (unlockedNow.value && !allLocal.value) void call("xpos.api.cashier_invoices.lock", { pos_profile: posStore.profileName }).catch(() => undefined);
});

async function viewOrder(order: Invoice) {
	try {
		const details = await call<Invoice>("xpos.api.invoices.get_invoice_details", {
			invoice_name: order.name,
		});
		selectedOrder.value = details;
		showDetails.value = true;
	} catch (error) {
		console.error("Error fetching order details:", error);
		showError(__("Failed to fetch order details"));
	}
}

function formatDate(date: string) {
	if (!date) return "";
	return new Date(date).toLocaleDateString(undefined, {
		year: "numeric",
		month: "short",
		day: "numeric",
	});
}

function formatTime(time: string) {
	if (!time) return "";
	const [hours, minutes] = time.split(":");
	const h = parseInt(hours);
	const ampm = h >= 12 ? "PM" : "AM";
	const hour12 = h % 12 || 12;
	return `${hour12}:${minutes} ${ampm}`;
}

function statusVariant(
	status: string,
): "default" | "success" | "warning" | "destructive" | "secondary" | "outline" {
	const map: Record<string, "success" | "warning" | "destructive" | "secondary" | "outline"> = {
		Paid: "success",
		Unpaid: "warning",
		Overdue: "destructive",
		"Credit Note Issued": "outline",
		Cancelled: "secondary",
		Return: "warning",
	};
	return map[status] || "secondary";
}
</script>
