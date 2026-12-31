<template>
	<Dialog :open="open" @update:open="(val: boolean) => !val && emit('close')">
		<DialogScrollContent class="max-w-md p-0 gap-0 overflow-hidden" data-testid="manager-count-dialog">
			<DialogHeader class="px-5 pt-5 pb-3 border-b border-border">
				<DialogTitle class="flex items-center gap-2">
					<Calculator class="h-5 w-5 text-primary" />
					{{ __("Count the Drawer") }}
				</DialogTitle>
				<DialogDescription>
					{{
						__(
							"The manager signs in here to count. The cashier stays signed in and the shift stays open.",
						)
					}}
				</DialogDescription>
			</DialogHeader>

			<form v-if="!result" class="p-5 space-y-3" @submit.prevent="submit">
				<label class="block">
					<span class="mb-1 block text-sm font-medium">{{ __("Manager login") }}</span>
					<input
						v-model="manager"
						autocomplete="off"
						dir="ltr"
						class="w-full rounded-lg border border-border bg-background px-3 py-2.5"
						data-testid="manager-login"
					/>
				</label>
				<div class="flex gap-2 text-xs">
					<button type="button" class="rounded-full border px-3 py-1" :class="method === 'code' ? 'border-primary bg-primary/10 text-primary' : ''" data-testid="count-by-code" @click="method = 'code'">🔢 {{ __("Count code") }}</button>
					<button type="button" class="rounded-full border px-3 py-1" :class="method === 'password' ? 'border-primary bg-primary/10 text-primary' : ''" data-testid="count-by-password" @click="method = 'password'">🔑 {{ __("Password") }}</button>
				</div>
				<label v-if="method === 'code'" class="block">
					<span class="mb-1 block text-sm font-medium">{{ __("Manager's count code (6 digits)") }}</span>
					<input
						v-model="code"
						type="password"
						inputmode="numeric"
						maxlength="6"
						autocomplete="new-password"
						dir="ltr"
						class="w-full rounded-lg border border-border bg-background px-3 py-2.5 tracking-widest"
						data-testid="manager-code"
					/>
				</label>
				<label v-else class="block">
					<span class="mb-1 block text-sm font-medium">{{ __("Manager password") }}</span>
					<input
						v-model="password"
						type="password"
						autocomplete="new-password"
						dir="ltr"
						class="w-full rounded-lg border border-border bg-background px-3 py-2.5"
						data-testid="manager-password"
					/>
				</label>
				<label class="block">
					<span class="mb-1 block text-sm font-medium">{{ __("Cash counted in the drawer") }}</span>
					<input
						v-model.number="amount"
						type="number"
						inputmode="decimal"
						min="0"
						step="0.01"
						class="w-full rounded-lg border border-border bg-background px-3 py-2.5 text-lg font-bold"
						data-testid="manager-count-amount"
					/>
				</label>
				<p
					v-if="error"
					class="rounded-lg bg-red-500/10 px-3 py-2 text-sm text-red-700"
					data-testid="manager-count-error"
				>
					{{ error }}
				</p>
				<div class="flex justify-end gap-2 pt-2">
					<Button type="button" variant="outline" @click="emit('close')">{{ __("Cancel") }}</Button>
					<Button
						type="submit"
						:disabled="busy || !manager || !(method === 'code' ? code.length === 6 : password) || amount === null || amount === undefined"
					>
						<Loader2 v-if="busy" class="h-4 w-4 animate-spin" />
						<span v-else>{{ __("Check") }}</span>
					</Button>
				</div>
			</form>

			<div v-else class="p-5 space-y-3">
				<div
					class="rounded-xl border p-5 text-center"
					:class="resultClass"
					data-testid="manager-count-result"
					:data-result="result.result"
				>
					<p class="text-2xl font-extrabold">{{ resultLabel }}</p>
					<p v-if="result.result !== 'Balanced'" class="text-3xl font-black" dir="ltr">
						{{ money(Math.abs(result.difference)) }}
					</p>
					<p class="mt-1 text-sm opacity-80">
						{{ __("Counted") }}: {{ money(result.counted_amount) }}
					</p>
				</div>
				<p class="text-xs text-muted-foreground text-center">
					{{ __("Counted by") }} {{ result.counted_by_name }}
				</p>
				<div class="flex justify-end">
					<Button @click="emit('close')">{{ __("Done") }}</Button>
				</div>
			</div>
		</DialogScrollContent>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Calculator, Loader2 } from "lucide-vue-next";
import {
	Dialog,
	DialogDescription,
	DialogHeader,
	DialogScrollContent,
	DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { call } from "@/services/api";
import { isNetworkError } from "@/utils";
import { isElectron } from "@/services/electronBridge";
import { queueAction, localNow } from "@/services/offlineActions";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { usePosStore } from "@/stores/posStore";
import __ from "@/lib/translate";

defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: [] }>();

interface ManagerCountResult {
	result: "Balanced" | "Short" | "Over";
	difference: number;
	counted_amount: number;
	counted_by_name?: string;
	expected_amount?: number;
	currency?: string;
	symbol?: string;
	symbol_on_right?: number;
}

const posStore = usePosStore();
const manager = ref("");
const password = ref("");
const code = ref("");
const method = ref<"code" | "password">("code");
const amount = ref<number | null>(null);
const busy = ref(false);
const error = ref("");
const result = ref<ManagerCountResult | null>(null);

const money = (value: number) =>
	formatWithGivenSymbol(
		result.value?.currency || posStore.invoiceCurrency,
		Number(value || 0),
		result.value?.symbol,
		result.value?.symbol_on_right,
	);

const resultLabel = computed(() =>
	result.value?.result === "Balanced"
		? __("Drawer is balanced")
		: result.value?.result === "Short"
			? __("Short")
			: __("Over"),
);
const resultClass = computed(() =>
	result.value?.result === "Balanced"
		? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
		: result.value?.result === "Short"
			? "bg-red-500/10 border-red-500/30 text-red-700 dark:text-red-300"
			: "bg-amber-500/10 border-amber-500/30 text-amber-700 dark:text-amber-300",
);

/** The branch asks for the full shift report at a drawer count: printed on this till. */
async function printCountReport(res: ManagerCountResult | null) {
	const profile = (posStore.posProfile || {}) as Record<string, any>;
	const shift = posStore.posOpeningShift as Record<string, any> | null;
	if (!res || !shift || !Number(profile.xpos_full_close_report)) return;
	try {
		const { fullShiftReport, serverShiftReport, printShiftReport } = await import("@/services/shiftReportPrint");
		const { cashierRules } = await import("@/services/cashierRules");
		const { useAuthStore } = await import("@/stores/authStore");
		const { isElectron } = await import("@/services/electronBridge");
		const { hasPermission } = await import("@/services/userRights");
		const cash = posStore.cashModeOfPayment;
		const blind =
			(!!Number(profile.hide_expected_amount) && !hasPermission("view_expected_amount")) ||
			!!(cashierRules.value.restricted && cashierRules.value.no_reports);
		// Desktop: from the sales on this computer.
		const report = isElectron()
			? await fullShiftReport(shift as never, [{ mode_of_payment: cash, closing_amount: res.counted_amount }], {
					cashier: useAuthStore().userFullName,
					branch: String(profile.xpos_branch || ""),
					cash,
					serverShift: (await posStore.knownServerShift().catch(() => "")) || undefined,
				})
			: await serverShiftReport(String(shift.name));
		const row = report.closing.find((c) => c.mode === cash);
		const fromServer = !isElectron();
		report.closing = [
			{
				mode: cash,
				opening: row?.opening || 0,
				expected: res.expected_amount ?? row?.expected ?? 0,
				counted: res.counted_amount,
				difference: fromServer ? res.difference : res.difference,
			},
		];
		report.closed = "";
		report.closed_by = res.counted_by_name || "";
		void blind; // always the whole report: the manager counts and takes the paper
		await printShiftReport(report, { title: __("Drawer count") });
	} catch (e) {
		console.error("Drawer count report failed", e);
	}
}

type Counter = { user: string; full_name: string; code?: string };
const CODES_KEY = "xpos_count_codes";

function savedCounters(): Counter[] {
	try {
		return JSON.parse(localStorage.getItem(CODES_KEY) || "[]") as Counter[];
	} catch {
		return [];
	}
}

/** pbkdf2-sha256 check of a count code against the hash this computer keeps (works offline). */
async function codeMatches(stored: string, typed: string): Promise<boolean> {
	const [iters, salt, digest] = String(stored || "").split("$");
	if (!iters || !salt || !digest || !globalThis.crypto?.subtle) return false;
	const bytes = new Uint8Array((salt.match(/../g) || []).map((h) => parseInt(h, 16)));
	const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(typed), "PBKDF2", false, ["deriveBits"]);
	const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: bytes, iterations: Number(iters) }, key, 256);
	const hex = [...new Uint8Array(bits)].map((x) => x.toString(16).padStart(2, "0")).join("");
	return hex === digest;
}

/** Who counts: the code (checked here, online or not) or the password (online; offline only for
 * someone who signed in on this computer before). */
async function whoCounts(): Promise<{ user: string; full_name: string }> {
	const typed = manager.value.trim().toLowerCase();
	const list = savedCounters();
	const who = list.find((u) => u.user.toLowerCase() === typed || (u.full_name || "").toLowerCase() === typed);
	if (method.value === "code") {
		if (who?.code) {
			if (await codeMatches(who.code, code.value)) return who;
			throw new Error(__("Wrong code."));
		}
		if (navigator.onLine) {
			try {
				return await call("xpos.api.restaurant.verify_drawer_counter", { pos_profile: posStore.profileName, manager: manager.value, code: code.value });
			} catch (e) {
				if (!isNetworkError(e)) throw e;
			}
		}
		throw new Error(__("This manager has no count code on this computer yet."));
	}
	if (navigator.onLine) {
		try {
			return await call("xpos.api.restaurant.verify_drawer_counter", { pos_profile: posStore.profileName, manager: manager.value, password: password.value });
		} catch (e) {
			if (!isNetworkError(e)) throw e;
		}
	}
	if (!who) throw new Error(__("This user is not allowed to count the drawer (or was never seen on this computer)."));
	const desk = (window as unknown as { electronAPI?: { db?: { verifyPassword?: (u: string, p: string) => Promise<boolean> } } }).electronAPI;
	const ok = await desk?.db?.verifyPassword?.(who.user, password.value).catch(() => false);
	if (!ok) throw new Error(__("Wrong user or password (without internet only users who signed in on this computer can approve)."));
	return who;
}

/**
 * The count is worked out on this computer, the same way online and offline: the server's latest
 * figures of the shift (read again now when there is internet) plus what this computer did that
 * the server does not have yet. Shown at once; recorded on the server (now, or when it answers),
 * where the server notes its own figure too.
 */
async function submit() {
	const shift = posStore.posOpeningShift?.name;
	if (!shift || busy.value) return;
	busy.value = true;
	error.value = "";
	try {
		const who = await whoCounts();
		if (navigator.onLine) await posStore.snapShiftFromServer();
		const summary = await posStore.localShiftSummary();
		const cash = posStore.cashModeOfPayment;
		const expected = Math.round((Number(summary?.expected_amounts?.[cash]?.amount) || 0) * 100) / 100;
		const counted = Number(amount.value) || 0;
		const difference = Math.round((counted - expected) * 100) / 100;
		queueAction({
			kind: "drawer_count",
			method: "xpos.api.restaurant.record_offline_drawer_count",
			local_shift: String(shift),
			args: { pos_opening_shift: String(shift), manager: who.user, counted_amount: counted, expected_amount: expected, at: localNow(), client_id: crypto.randomUUID() },
			label: who.full_name,
		});
		const { flushOfflineActions } = await import("@/services/offlineActions");
		void flushOfflineActions().catch(() => undefined);
		result.value = {
			result: Math.abs(difference) < 0.01 ? "Balanced" : difference < 0 ? "Short" : "Over",
			difference,
			counted_amount: counted,
			counted_by_name: who.full_name,
			expected_amount: expected,
		};
		void printCountReport(result.value);
	} catch (e) {
		error.value = (e as Error)?.message || String(e);
	} finally {
		password.value = "";
		code.value = "";
		busy.value = false;
	}
}

onMounted(() => {
	// Who may count the drawer (and their code's hash) kept on this computer for use without internet.
	void call<Counter[]>("xpos.api.restaurant.get_drawer_counters", { pos_profile: posStore.profileName })
		.then((list) => {
			if (Array.isArray(list) && list.length) localStorage.setItem(CODES_KEY, JSON.stringify(list));
		})
		.catch(() => undefined);
});
</script>
