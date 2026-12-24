<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<b class="text-lg">🏪 {{ __("Branches") }}</b>
			<div class="flex-1" />
			<button v-if="data.general" class="btn" @click="showNew = !showNew">+ {{ __("New branch") }}</button>
		</header>

		<main class="flex-1 space-y-4 overflow-y-auto p-4">
			<p v-if="error" class="rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</p>

			<!-- New branch: one step -->
			<section v-if="showNew" class="card space-y-3">
				<b>{{ __("New branch") }}</b>
				<p class="text-sm text-muted-foreground">
					{{ __("Creates the branch, its own warehouse, its own cost center (profit per branch) and a till copied from an existing one. Add its cashiers after.") }}
				</p>
				<div class="flex flex-wrap items-end gap-3">
					<label class="col">{{ __("Branch name") }}<input v-model.trim="form.branch" class="field" /></label>
					<label class="col">{{ __("Copy the till") }}
						<select v-model="form.copy_from" class="field">
							<option v-for="p in data.profiles" :key="p" :value="p">{{ p }}</option>
						</select>
					</label>
					<button class="btn" :disabled="busy || !form.branch || !form.copy_from" @click="create">{{ __("Create") }}</button>
				</div>
			</section>

			<div v-if="data.unassigned.length" class="space-y-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
				<div>{{ __("Tills without a branch:") }}</div>
				<div v-for="t in data.unassigned" :key="t" class="flex flex-wrap items-center gap-2">
					<b>💻 {{ t }}</b>
					<select v-if="data.general" class="field" @change="assign(t, ($event.target as HTMLSelectElement).value)">
						<option value="">{{ __("Choose the branch") }}</option>
						<option v-for="b in data.branches" :key="b.branch" :value="b.branch">{{ b.branch }}</option>
					</select>
				</div>
			</div>

			<!-- Every branch at a glance -->
			<div class="grid gap-3 md:grid-cols-2">
				<section v-for="b in data.branches" :key="b.branch" class="card space-y-2">
					<div class="flex items-center justify-between">
						<b class="text-base">{{ b.branch }}</b>
						<span class="text-sm">{{ __("Sales today") }}: <b>{{ money(b.sales_today) }}</b></span>
					</div>
					<div class="flex flex-wrap gap-2 text-xs">
						<span class="chip">👥 {{ b.staff }} {{ __("staff") }}</span>
						<span class="chip">🟢 {{ b.open_shifts }} {{ __("open shifts") }}</span>
						<span class="chip">🛵 {{ b.drivers }} {{ __("drivers") }}</span>
						<span class="chip">📍 {{ b.zones }} {{ __("zones") }}</span>
						<span class="chip" :class="b.has_place ? '' : 'bad'">{{ b.has_place ? "✓" : "✕" }} {{ __("Attendance place") }}</span>
					</div>
					<div class="flex flex-wrap items-end gap-2 text-sm">
						<label class="flex flex-col text-xs">🏷️ {{ __("Branch code") }}<input v-model.trim="b.code" dir="ltr" class="field w-20 uppercase" /></label>
						<label class="flex flex-col text-xs">📞 {{ __("Phone on the receipt") }}<input v-model.trim="b.phone" dir="ltr" class="field w-40" /></label>
						<label class="flex flex-1 flex-col text-xs">📍 {{ __("Address on the receipt") }}<input v-model.trim="b.address" class="field" /></label>
						<button class="btn-ghost text-xs" :disabled="busy" @click="saveContact(b)">{{ __("Save") }}</button>
					</div>
					<div v-for="t in b.tills" :key="t.name" class="rounded-lg border p-2 text-sm">
						<div class="flex items-center justify-between">
							<b>💻 {{ t.name }}</b>
							<a class="link" href="/desk/xpos-screen/other-settings/tills" target="_top">{{ __("Cashiers & settings") }} ({{ t.cashiers }})</a>
						</div>
						<div class="text-xs text-muted-foreground">
							{{ __("Warehouse") }}: {{ t.warehouse || "—" }} · {{ __("Cost center") }}: {{ t.cost_center || "—" }}
							<button v-if="data.general && !String(t.cost_center || '').startsWith(b.branch)" class="link" @click="split(t.name)">{{ __("Give it its own profit") }}</button>
						</div>
					</div>
					<p v-if="!b.tills.length" class="text-sm text-amber-700">{{ __("No till in this branch yet.") }}</p>
					<div class="flex gap-2">
						<button class="btn-ghost flex-1 text-sm" @click="openKitchen(b.branch)">🍳 {{ __("Kitchen Stations") }}</button>
						<button class="btn-ghost flex-1 text-sm" @click="openKitchen(b.branch, 'printers')">🖨 {{ __("Printers") }}</button>
					</div>
					<button class="btn-ghost w-full text-sm" data-testid="branch-cashier-invoices" @click="openInvRules(b.branch)">🧾 {{ __("Cashier invoices") }}</button>
				</section>
			</div>

			<!-- General manager tools -->
			<section v-if="data.general" class="card space-y-3">
				<b>{{ __("Between branches") }}</b>
				<div class="flex flex-wrap gap-2 text-sm">
					<a class="btn-ghost" href="/app/stock-entry/new?stock_entry_type=Material%20Transfer" target="_top">🔁 {{ __("Move stock to another branch") }}</a>
					<a class="btn-ghost" href="/desk/xpos-screen/offers" target="_top">🏷️ {{ __("Offer for one branch") }}</a>
					<a class="btn-ghost" href="/app/query-report/Profit%20and%20Loss%20Statement" target="_top">📈 {{ __("Profit per branch") }}</a>
				</div>
				<p class="text-xs text-muted-foreground">{{ __("Offer: in the pricing rule pick the branch's till under 'POS Profile'. Profit: filter the report by the branch's cost center.") }}</p>
			</section>

			<!-- Open shifts: see every open till shift, and close one left open from here -->
			<section class="card space-y-2" data-testid="open-shifts">
				<b>🕒 {{ __("Open shifts") }} ({{ openShifts.length }})</b>
				<p v-if="!openShifts.length" class="text-sm text-muted-foreground">{{ __("No open shifts.") }}</p>
				<div v-for="sh in openShifts" :key="sh.name" class="flex flex-wrap items-center gap-2 rounded-lg border border-border p-2 text-sm">
					<b class="flex-1">{{ sh.user_name }}</b>
					<span class="chip">🏪 {{ __("Branch") }}: {{ sh.branch || "—" }}</span>
					<span class="chip">🧾 {{ __("Till") }}: {{ sh.pos_profile }}</span>
					<span class="chip" dir="ltr">💻 {{ sh.device || __("Web / unknown") }}</span>
					<span class="text-muted-foreground">{{ __("Since") }} {{ String(sh.period_start_date).slice(0, 16) }}</span>
					<span class="text-muted-foreground">{{ sh.invoices }} {{ __("invoices") }} · {{ money(sh.total) }}</span>
					<button v-if="data.general" class="btn-danger" :disabled="busy" @click="forceClose(sh)">{{ __("Close shift") }}</button>
				</div>
				<p v-if="data.general && openShifts.length" class="text-xs text-muted-foreground">
					{{ __("Closing from here takes the drawer as what the sales say (no count). Use it for a shift left open on a computer that is off; the till notices it within minutes.") }}
				</p>
			</section>

			<!-- Devices and keys: stop a stolen phone or a laptop that left, at once -->
			<section v-if="data.general" class="card space-y-3">
				<b>🔐 {{ __("Devices and keys") }}</b>
				<p class="text-xs text-muted-foreground">{{ __("Every device that works with the system. Stop one and it can't do anything any more (a stolen phone, a laptop that left).") }}</p>
				<div v-for="grp in deviceGroups" :key="grp.key" class="space-y-1">
					<div class="text-sm font-semibold">{{ grp.icon }} {{ __(grp.label) }} ({{ devices[grp.key].length }})</div>
					<p v-if="!devices[grp.key].length" class="text-xs text-muted-foreground">—</p>
					<div v-for="d in devices[grp.key]" :key="d.name" class="flex flex-wrap items-center gap-2 rounded-lg border p-2 text-sm">
						<b v-if="d.code" class="chip" dir="ltr">{{ d.code }}</b><b class="min-w-40">{{ d.device_name }}</b>
						<select v-if="grp.key === 'desktop'" class="field" :value="d.branch || ''" :disabled="busy" @change="setDeviceBranch(d, ($event.target as HTMLSelectElement).value)">
							<option value="">{{ __("Every branch") }}</option>
							<option v-for="b in data.branches" :key="b.branch" :value="b.branch">🏪 {{ b.branch }}</option>
						</select>
						<select
							v-else-if="grp.key === 'attendance'"
							class="field"
							:value="d.branch || ''"
							:disabled="busy"
							:title="__('The phone clocks the staff of this branch')"
							@change="setAttendanceBranch(d, ($event.target as HTMLSelectElement).value)"
						>
							<option v-if="!data.branches.some((b) => b.branch === d.branch)" :value="d.branch || ''">⚠️ {{ d.branch || "—" }}</option>
							<option v-for="b in data.branches" :key="b.branch" :value="b.branch">🏪 {{ b.branch }}</option>
						</select>
						<span v-else-if="d.branch" class="chip">🏪 {{ d.branch }}</span>
						<span class="chip" :class="d.status === 'Blocked' || d.key === false ? 'bad' : d.status === 'Pending' ? 'wait' : ''">
							{{ d.status === "Blocked" || d.key === false ? __("Stopped") : d.status === "Pending" ? __("Waiting for approval") : __("Working") }}
						</span>
						<span class="text-xs text-muted-foreground">{{ __("Last used") }}: {{ d.last_seen ? d.last_seen.slice(0, 16) : "—" }}<template v-if="d.last_user"> · {{ d.last_user }}</template></span>
						<div class="flex-1" />
						<button v-if="d.status === 'Blocked' || d.key === false || d.status === 'Pending'" class="btn-ghost" :disabled="busy" @click="setDevice(d, 1)">{{ d.status === "Pending" ? __("Approve") : __("Allow again") }}</button>
						<button v-else class="btn-ghost danger" :disabled="busy" @click="setDevice(d, 0)">{{ __("Stop this device") }}</button>
						<button v-if="grp.key === 'desktop'" class="btn-ghost danger" :disabled="busy" @click="removeDevice(d)">🗑 {{ __("Remove") }}</button>
					</div>
				</div>
			</section>

			<!-- Which manager runs which branch -->
			<section v-if="data.general" class="card space-y-2">
				<b>{{ __("Managers") }}</b>
				<p class="text-xs text-muted-foreground">{{ __("No branch ticked = general manager (every branch).") }}</p>
				<div v-for="m in managers" :key="m.user" class="flex flex-wrap items-center gap-2 rounded-lg border p-2 text-sm">
					<b class="min-w-32">{{ m.full_name }}</b>
					<label v-for="b in data.branches" :key="b.branch" class="flex items-center gap-1 rounded-lg border px-2 py-1 text-xs">
						<input v-model="m.branches" type="checkbox" :value="b.branch" /> {{ b.branch }}
					</label>
					<button class="btn-ghost" :disabled="busy" @click="saveManager(m)">{{ __("Save") }}</button>
				</div>
			</section>
		</main>
		<!-- What the branch's cashiers see of the invoices -->
		<div v-if="invRules" class="fixed inset-0 z-20 flex items-center justify-center bg-black/40 p-4" @click.self="invRules = null">
			<div class="max-h-[92vh] w-full max-w-lg space-y-3 overflow-y-auto rounded-2xl bg-card p-4 text-sm">
				<div class="flex items-center"><b>🧾 {{ __("Cashier invoices") }} — {{ invRules.branch }}</b><button class="ms-auto" @click="invRules = null">✕</button></div>
				<p class="text-xs text-muted-foreground">{{ __("For every cashier on this branch's tills. The owner, managers and jobs with \"Sees all invoices on the cashier\" are not held to it.") }}</p>
				<fieldset :disabled="!invRules.can_edit" class="space-y-3">
					<label class="flex items-center gap-2"><input v-model="invRules.last_on" type="checkbox" :true-value="1" :false-value="0" /> {{ __("The cashier sees only the last invoices") }}</label>
					<label v-if="invRules.last_on" class="ms-6 flex items-center gap-2">{{ __("How many") }} <input v-model.number="invRules.last_n" type="number" min="1" class="field w-20" /></label>
					<label class="flex items-center gap-2"><input v-model="invRules.hide_on" type="checkbox" :true-value="1" :false-value="0" /> {{ __("Invoices disappear after a while") }}</label>
					<label v-if="invRules.hide_on" class="ms-6 flex items-center gap-2">{{ __("After (minutes)") }} <input v-model.number="invRules.hide_minutes" type="number" min="1" class="field w-20" /></label>
					<label class="flex items-center gap-2"><input v-model="invRules.copies_on" type="checkbox" :true-value="1" :false-value="0" /> {{ __("Limit customer copies (the full invoice again)") }}</label>
					<label v-if="invRules.copies_on" class="ms-6 flex items-center gap-2">{{ __("Customer copies per shift") }} <input v-model.number="invRules.copies" type="number" min="0" class="field w-20" /></label>
					<label class="flex items-center gap-2"><input v-model="invRules.no_reports" type="checkbox" :true-value="1" :false-value="0" /> {{ __("Close the reports and the expected amount before closing") }}</label>
					<label class="flex items-center gap-2"><input v-model="invRules.full_close" type="checkbox" :true-value="1" :false-value="0" /> {{ __("Print the full shift report at closing and drawer count") }}</label>
				</fieldset>
				<p class="text-xs text-muted-foreground">{{ __("\"Print the order\" (items without prices) is always open. A customer copy says \"Customer copy\" on the paper and is recorded. The branch manager can open all the invoices on the till with their user and password.") }}</p>
				<button v-if="invRules.can_edit" class="btn w-full" :disabled="busy" @click="saveInvRules">{{ __("Save") }}</button>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
// Branches (desk screen): every branch at a glance, a new branch in one step, managers per branch.
import { onMounted, reactive, ref } from "vue";
import { call, showSuccess } from "@/services/api";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { __ } from "@/lib/translate";

interface Till { name: string; warehouse: string; cost_center: string; cashiers: number }
interface Branch { branch: string; tills: Till[]; sales_today: number; open_shifts: number; staff: number; zones: number; drivers: number; has_place: boolean; phone?: string; address?: string; code?: string }
interface Overview { branches: Branch[]; general: boolean; profiles: string[]; unassigned: string[]; currency: string }
interface Manager { user: string; full_name: string; branches: string[] }

const data = ref<Overview>({ branches: [], general: false, profiles: [], unassigned: [], currency: "" });
const managers = ref<Manager[]>([]);
interface Device { name: string; code?: string; device_name: string; status: string; branch?: string; last_seen: string; last_user?: string; key?: boolean | null }
const devices = ref<Record<"desktop" | "attendance" | "cashier", Device[]>>({ desktop: [], attendance: [], cashier: [] });
const deviceGroups = [
	{ key: "desktop" as const, icon: "💻", label: "Cashier computers" },
	{ key: "attendance" as const, icon: "📸", label: "Attendance phones" },
	{ key: "cashier" as const, icon: "📱", label: "Cashier phones and browsers" },
];
const setDevice = (d: Device, allow: number) => {
	if (!allow && !confirm(__("Stop {0}? It won't work until you allow it again.", [d.device_name]))) return;
	return run(async () => {
		await call("xpos.api.devices_admin.set_device", { name: d.name, allow });
		showSuccess(__("Saved"));
		devices.value = (await call("xpos.api.devices_admin.get_devices")) || devices.value;
	});
};
const removeDevice = (d: Device) => {
	if (!confirm(__("Delete {0} ({1})? Its key stops now. When a computer is set up again you can pick {1} to bring back its code, branch and receipt numbers.", [d.device_name, d.code || d.name]))) return;
	return run(async () => {
		await call("xpos.api.devices_admin.remove_device", { name: d.name });
		showSuccess(__("Removed"));
		devices.value = (await call("xpos.api.devices_admin.get_devices")) || devices.value;
	});
};
const setDeviceBranch = (d: Device, branch: string) =>
	run(async () => {
		await call("xpos.api.devices_admin.set_device_branch", { name: d.name, branch });
		showSuccess(__("Saved"));
		devices.value = (await call("xpos.api.devices_admin.get_devices")) || devices.value;
	});
const setAttendanceBranch = (d: Device, branch: string) =>
	run(async () => {
		await call("xpos.api.devices_admin.set_attendance_branch", { name: d.name, branch });
		showSuccess(__("Saved"));
		devices.value = (await call("xpos.api.devices_admin.get_devices")) || devices.value;
	});
const showNew = ref(false);
const busy = ref(false);
const error = ref("");
const form = reactive({ branch: "", copy_from: "" });
const money = (v: number) => formatWithGivenSymbol(data.value.currency, v || 0);

// What the branch's cashiers see of the invoices.
const invRules = ref<Record<string, any> | null>(null);
async function openInvRules(branch: string) {
	error.value = "";
	try {
		invRules.value = await call<Record<string, any>>("xpos.api.cashier_invoices.get_branch_rules", { branch });
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}
async function saveInvRules() {
	if (!invRules.value) return;
	busy.value = true;
	try {
		invRules.value = await call<Record<string, any>>("xpos.api.cashier_invoices.save_branch_rules", { branch: invRules.value.branch, data: JSON.stringify(invRules.value) });
		showSuccess(__("Saved"));
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

// A branch's kitchen and printers live in Other settings (opened on this branch).
function openKitchen(branch: string, tab = "kitchen") {
	try {
		localStorage.setItem("xpos_settings_branch", branch);
	} catch {
		/* the screen then opens on the first branch */
	}
	(window.top || window).location.href = `/desk/xpos-screen/other-settings/${tab}`;
}

async function saveContact(b: Record<string, any>) {
	busy.value = true;
	try {
		await call("xpos.api.branches.set_branch_contact", { branch: b.branch, phone: b.phone, address: b.address, code: b.code });
		showSuccess(__("Saved"));
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

async function run(fn: () => Promise<void>) {
	busy.value = true;
	error.value = "";
	try {
		await fn();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

interface OpenShift {
	name: string;
	pos_profile: string;
	branch: string;
	user: string;
	user_name: string;
	period_start_date: string;
	invoices: number;
	total: number;
	device?: string;
}
const openShifts = ref<OpenShift[]>([]);
const forceClose = (sh: OpenShift) => {
	if (!window.confirm(__("Close {0}'s shift without a drawer count?", [sh.user_name]))) return;
	return run(async () => {
		await call("xpos.api.branches.force_close_shift", { name: sh.name });
		showSuccess(__("Shift closed"));
		openShifts.value = (await call<OpenShift[]>("xpos.api.branches.get_open_shifts")) || [];
	});
};

async function load() {
	await run(async () => {
		data.value = (await call<Overview>("xpos.api.branches.get_overview")) || data.value;
		openShifts.value = (await call<OpenShift[]>("xpos.api.branches.get_open_shifts")) || [];
		if (!form.copy_from) form.copy_from = data.value.profiles[0] || "";
		if (data.value.general) {
			managers.value = (await call<Manager[]>("xpos.api.branches.get_branch_managers")) || [];
			devices.value = (await call("xpos.api.devices_admin.get_devices")) || devices.value;
		}
	});
}

const create = () =>
	run(async () => {
		const r = await call<{ till: string }>("xpos.api.branches.create_branch", { branch: form.branch, copy_from: form.copy_from });
		showSuccess(__("Branch created. Till: {0}", [r.till]));
		form.branch = "";
		showNew.value = false;
		await load();
	});

const assign = (till: string, branch: string) =>
	branch &&
	run(async () => {
		await call("xpos.api.branches.set_till_branch", { pos_profile: till, branch });
		showSuccess(__("Saved"));
		await load();
	});

const split = (till: string) =>
	run(async () => {
		await call("xpos.api.branches.split_profit", { pos_profile: till });
		showSuccess(__("Saved"));
		await load();
	});

const saveManager = (m: Manager) =>
	run(async () => {
		await call("xpos.api.branches.set_manager_branches", { user: m.user, branches: JSON.stringify(m.branches) });
		showSuccess(__("Saved"));
	});

onMounted(load);
</script>

<style scoped>
.card { border: 1px solid hsl(var(--border)); border-radius: 14px; background: hsl(var(--card)); padding: 14px; }
.field { border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 6px 10px; }
.col { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.btn { border-radius: 10px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 7px 14px; font-weight: 600; }
.btn:disabled { opacity: .5; }
.btn-danger { border-radius: 10px; border: 1px solid #fca5a5; color: #b91c1c; padding: 5px 12px; font-weight: 600; }
.btn-danger:disabled { opacity: .5; }
.btn-ghost { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; text-decoration: none; color: inherit; }
.chip { border-radius: 999px; background: hsl(var(--muted)); padding: 2px 8px; }
.chip.bad { background: #fee2e2; color: #b91c1c; }
.chip.wait { background: #fef3c7; color: #92400e; }
.btn-ghost.danger { color: #b91c1c; border-color: #fecaca; }
.link { color: hsl(var(--primary)); text-decoration: none; margin-inline-start: 6px; }
</style>
