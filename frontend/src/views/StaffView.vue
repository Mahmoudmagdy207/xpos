<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-2">
			<router-link v-if="!isEmbedded()" :to="backTo" class="flex items-center gap-2 rounded-lg px-2 py-1 text-sm text-muted-foreground no-underline hover:bg-muted">
				<ArrowLeft class="h-4 w-4 rtl:rotate-180" /> {{ backTo === "/admin" ? __("Control panel") : __("POS") }}
			</router-link>
			<div class="flex items-center gap-2 text-lg font-extrabold"><Users class="h-6 w-6 text-primary" /> {{ __("Staff") }}</div>
			<select v-if="branchList.length > 1" v-model="branch" class="field w-auto text-sm" @change="onBranch">
				<option value="">{{ __("All branches") }}</option>
				<option v-for="b in branchList" :key="b" :value="b">{{ b }}</option>
			</select>
			<div class="flex-1" />
			<nav class="flex gap-1 rounded-xl bg-muted p-1 text-sm">
				<button v-for="t in tabs" :key="t.id" class="rounded-lg px-3 py-1.5 font-semibold" :class="tab === t.id ? 'bg-card shadow text-primary' : 'text-muted-foreground'" @click="tab = t.id; load()">
					{{ __(t.label) }}<span v-if="t.id === 'overtime' && pendingCount" class="ms-1 rounded-full bg-destructive px-1.5 text-[11px] text-white">{{ pendingCount }}</span>
				</button>
			</nav>
		</header>

		<main class="flex-1 overflow-y-auto p-4">
			<p v-if="error" class="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</p>

			<!-- Employees -->
			<section v-if="tab === 'people'" class="mx-auto max-w-4xl space-y-3">
				<div class="flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3 text-sm">
					<b>🍽️ {{ __("Staff meals") }}</b>
					<label class="flex items-center gap-2">
						<input v-model="mealSettings.meal_expiry_enabled" type="checkbox" :true-value="1" :false-value="0" @change="saveMealSettings" />
						{{ __("Remove meals not handed over at") }}
					</label>
					<input v-model="mealSettings.meal_expiry_time" type="time" dir="ltr" class="field w-32" :disabled="!mealSettings.meal_expiry_enabled" @change="saveMealSettings" />
				</div>
				<div v-if="branchList.length > 1" class="flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3 text-sm">
					<b>💰 {{ __("Salary of staff who work in more than one branch") }}</b>
					<select v-model="mealSettings.salary_cost_split" class="field w-auto" :disabled="!mealSettings.is_owner" @change="saveMealSettings">
						<option value="Home branch">{{ __("All on their own branch") }}</option>
						<option value="By hours">{{ __("Split on the branches by hours") }}</option>
					</select>
					<span v-if="!mealSettings.is_owner" class="text-xs text-muted-foreground">{{ __("The owner chooses this.") }}</span>
				</div>
				<div v-if="punchApi" class="flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3 text-sm">
					<b>🖐️ {{ __("Fingerprints (iVMS)") }}</b>
					<span class="text-muted-foreground" dir="ltr">{{ punch.folder || __("No folder chosen") }}</span>
					<button class="btn-ghost" @click="choosePunchFolder">{{ __("Choose the export folder") }}</button>
					<button v-if="punch.folder" class="btn-ghost" :disabled="busy" @click="uploadPunches">{{ __("Upload now") }}</button>
					<span v-if="punch.last" class="w-full text-xs" :class="punch.last.error ? 'text-destructive' : 'text-muted-foreground'">
						{{ punch.last.error || __("Last upload: {0} new, {1} already there, {2} without a fingerprint ID", [punch.last.added, punch.last.skipped, punch.last.unknown]) }}
					</span>
				</div>
				<button class="btn-primary" @click="edit = { first_name: '', branch: branch || '', other_branches: [], xpos_hourly_rate: 0, cell_number: '', pin: '', attendance_device_id: '', xpos_meal_item: null, xpos_meal_qty: 1 }">+ {{ __("New employee") }}</button>
				<div v-if="edit" class="card grid gap-2 sm:grid-cols-3">
					<label class="col">{{ __("Name") }}<input v-model.trim="edit.first_name" class="field" /></label>
					<label class="col">{{ __("Phone") }}<input v-model.trim="edit.cell_number" dir="ltr" class="field" /></label>
					<label class="col">{{ __("Branch") }}<input v-model.trim="edit.branch" list="branches" class="field" /></label>
					<label v-if="edit.name && edit.from_branch && edit.branch !== edit.from_branch" class="col">
						{{ __("Moved from {0} on", [edit.from_branch]) }}
						<input v-model="edit.transfer_date" type="date" class="field" />
						<span class="text-xs text-muted-foreground">{{ __("Moving to another branch needs the owner.") }}</span>
					</label>
					<div v-if="branchList.length > 1" class="col">
						{{ __("Also works at") }}
						<div class="flex flex-wrap gap-2 pt-1">
							<label v-for="b in branchList.filter((x) => x !== edit!.branch)" :key="b" class="flex items-center gap-1 rounded-lg border px-2 py-1 text-xs">
								<input v-model="edit.other_branches" type="checkbox" :value="b" /> {{ b }}
							</label>
						</div>
					</div>
					<label class="col">{{ __("Hourly rate") }}<input v-model.number="edit.xpos_hourly_rate" type="number" min="0" class="field" /></label>
					<label class="col">{{ __("Attendance PIN") }}<input v-model.trim="edit.pin" inputmode="numeric" dir="ltr" :placeholder="edit.name ? __('Leave empty to keep') : ''" class="field" /></label>
					<label class="col">{{ __("Fingerprint ID") }}<input v-model.trim="edit.attendance_device_id" dir="ltr" class="field" /></label>
					<label class="col">{{ __("Daily meal") }}
						<select v-model="edit.xpos_meal_item" class="field">
							<option :value="null">{{ __("No meal") }}</option>
							<option v-for="it in mealItems" :key="it.name" :value="it.name">{{ it.item_name }}</option>
						</select>
					</label>
					<label v-if="edit.xpos_meal_item" class="col">{{ __("Meal qty") }}<input v-model.number="edit.xpos_meal_qty" type="number" min="1" class="field" /></label>
					<div class="flex gap-2 sm:col-span-3">
						<button class="btn-primary" :disabled="busy" @click="saveEmployee">{{ __("Save") }}</button>
						<button class="btn-ghost" @click="edit = null">{{ __("Cancel") }}</button>
					</div>
				</div>
				<datalist id="branches"><option v-for="b in branches" :key="b" :value="b" /></datalist>
				<table class="tbl">
					<thead><tr><th>{{ __("Name") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Hourly rate") }}</th><th>{{ __("PIN") }}</th><th>{{ __("Daily meal") }}</th><th>{{ __("Status") }}</th><th /></tr></thead>
					<tbody>
						<tr v-for="e in employees" :key="e.name">
							<td><b>{{ e.employee_name }}</b><div class="text-xs text-muted-foreground" dir="ltr">{{ e.cell_number }}</div></td>
							<td>{{ e.branch || "—" }}</td>
							<td>{{ money(e.xpos_hourly_rate) }}</td>
							<td>{{ e.has_pin ? "✓" : "—" }}</td>
							<td>{{ mealItems.find((i) => i.name === e.xpos_meal_item)?.item_name || e.xpos_meal_item || "—" }}</td>
							<td>{{ __(e.status) }}</td>
							<td><button class="btn-ghost" @click="edit = { ...e, pin: '', other_branches: [...(e.other_branches || [])], from_branch: e.branch, transfer_date: today }">{{ __("Edit") }}</button></td>
						</tr>
					</tbody>
				</table>
			</section>

			<!-- Today -->
			<section v-if="tab === 'today'" class="mx-auto max-w-4xl space-y-3">
				<input v-model="day" type="date" class="field w-44" @change="load" />
				<table class="tbl">
					<thead><tr><th>{{ __("Name") }}</th><th>{{ __("Status") }}</th><th>{{ __("Shift") }}</th><th>{{ __("In") }}</th><th>{{ __("Out") }}</th><th>{{ __("Late") }}</th><th>{{ __("Hours") }}</th></tr></thead>
					<tbody>
						<tr v-for="(r, i) in dayRows" :key="i" :class="r.state === 'absent' ? 'text-muted-foreground' : ''">
							<td>
								<span class="me-1 inline-block h-2 w-2 rounded-full" :class="r.state === 'in' ? 'bg-green-500' : r.state === 'out' ? 'bg-gray-400' : 'bg-red-400'" />
								<b>{{ r.employee_name }}</b>
								<a v-if="r.photo" :href="mediaUrl(r.photo)" target="_blank" class="ms-1 text-xs text-primary">📷</a>
							</td>
							<td>
								<span class="rounded-full px-2 py-0.5 text-xs font-semibold" :class="r.state === 'in' ? 'bg-green-100 text-green-700' : r.state === 'leave' ? 'bg-amber-100 text-amber-700' : r.state === 'out' ? 'bg-gray-100 text-gray-600' : 'bg-red-100 text-red-600'">
									{{ r.state === "in" ? __("Present") : r.state === "leave" ? __("On permission") : r.state === "out" ? __("Gone home") : __("Absent") }}
								</span>
							</td>
							<td>{{ r.shift || "—" }}</td>
							<td dir="ltr">{{ hhmm(r.time_in) }}</td>
							<td dir="ltr">{{ hhmm(r.time_out) }}</td>
							<td :class="r.late_minutes ? 'text-destructive font-semibold' : ''">{{ r.late_minutes ? `${r.late_minutes} ${__("min")}` : "—" }}</td>
							<td>
								{{ r.minutes ? (r.minutes / 60).toFixed(1) : "—" }}
								<div v-if="r.leave_minutes" class="text-xs text-amber-700">{{ __("Permission time") }} {{ fmtMinutes(r.leave_minutes) }}</div>
							</td>
						</tr>
					</tbody>
				</table>
			</section>

			<!-- Overtime -->
			<section v-if="tab === 'overtime'" class="mx-auto max-w-4xl space-y-3">
				<p v-if="!overtime.length" class="rounded-lg bg-green-50 p-3 text-sm text-green-800">{{ __("No overtime waiting for approval.") }}</p>
				<div v-for="o in overtime" :key="o.name" class="card flex flex-wrap items-center gap-3">
					<div class="min-w-[180px] flex-1">
						<b>{{ o.employee_name }}</b>
						<div class="text-sm text-muted-foreground">{{ o.attendance_date }} · {{ o.shift_type }} · {{ __(o.kind) }}</div>
						<div class="text-sm">{{ __("Stayed extra") }}: <b>{{ fmtMinutes(o.minutes) }}</b></div>
					</div>
					<label class="col text-xs">{{ __("Minutes to count") }}<input v-model.number="o.approved_minutes" type="number" min="0" class="field w-24" /></label>
					<label class="col text-xs">{{ __("Counts as") }}
						<select v-model.number="o.multiplier" class="field w-28">
							<option :value="1">{{ __("1 hour") }}</option>
							<option :value="1.5">{{ __("1.5 hours") }}</option>
							<option :value="2">{{ __("2 hours") }}</option>
						</select>
					</label>
					<button class="btn-primary" :disabled="busy" @click="decide(o, 'Approved')">✓ {{ __("Approve") }}</button>
					<button class="btn-danger" :disabled="busy" @click="decide(o, 'Rejected')">✕ {{ __("Reject") }}</button>
				</div>
			</section>

			<!-- Month & payroll -->
			<section v-if="tab === 'month'" class="mx-auto max-w-5xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<input v-model="month" type="month" class="field w-44" @change="load" />
					<span v-if="payroll?.status === 'Approved'" class="rounded-full bg-green-100 px-3 py-1 text-sm font-semibold text-green-800">{{ __("Approved") }}</span>
					<span v-else-if="payroll?.status === 'Prepared'" class="rounded-full bg-amber-100 px-3 py-1 text-sm font-semibold text-amber-800">
						{{ isOwner ? __("Prepared by the manager — waiting for your approval") : __("Sent to the owner for approval") }}
					</span>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Name") }}</th><th>{{ __("Hours") }}</th><th>{{ __("Staff overtime") }}</th><th>{{ __("Hourly rate") }}</th><th>{{ __("Gross") }}</th><th>{{ __("Advances") }}</th><th>{{ __("Net") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in monthRows" :key="r.employee">
							<td><b>{{ r.employee_name }}</b></td>
							<td>{{ r.hours }}</td>
							<td>{{ r.overtime_hours }}</td>
							<td>{{ money(r.rate) }}</td>
							<td>{{ money(r.gross) }}</td>
							<td><input v-model.number="advances[r.employee]" type="number" min="0" class="field w-24" :disabled="payroll?.status === 'Approved'" /></td>
							<td class="font-bold">{{ money(r.gross - (advances[r.employee] || 0)) }}</td>
						</tr>
					</tbody>
					<tfoot v-if="monthRows.length">
						<tr class="font-bold"><td colspan="4">{{ __("Staff total") }}</td><td>{{ money(sum('gross')) }}</td><td>{{ money(totalAdvances) }}</td><td>{{ money(sum('gross') - totalAdvances) }}</td></tr>
					</tfoot>
				</table>
				<button v-if="monthRows.length && payroll?.status !== 'Approved'" class="btn-primary" :disabled="busy" @click="approveMonth">
					{{ isOwner ? __("Approve the month's salaries") : payroll?.status === "Prepared" ? __("Update and send again") : __("Send the month to the owner") }}
				</button>
			</section>
		</main>
	</div>
</template>

<script setup lang="ts">
import { isEmbedded } from "@/services/embed";
import { computed, onMounted, reactive, ref } from "vue";
import { ArrowLeft, Users } from "lucide-vue-next";
import { call, showSuccess } from "@/services/api";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { mediaUrl, type PunchStatus } from "@/services/electronBridge";
import { usePosStore } from "@/stores/posStore";
import { __ } from "@/lib/translate";

type Row = Record<string, any>;
const posStore = usePosStore();
const tabs = [
	{ id: "today", label: "Today" },
	{ id: "overtime", label: "Staff overtime" },
	{ id: "month", label: "Month & salaries" },
	{ id: "people", label: "Employees" },
];
const tab = ref("today");
const error = ref("");
const busy = ref(false);
const employees = ref<Row[]>([]);
const edit = ref<Row | null>(null);
const day = ref(new Date().toISOString().slice(0, 10));
const dayRows = ref<Row[]>([]);
const overtime = ref<Row[]>([]);
const pendingCount = ref(0);
const month = ref(new Date().toISOString().slice(0, 7));
const monthRows = ref<Row[]>([]);
const payroll = ref<Row | null>(null);
const isOwner = ref(false);
const advances = reactive<Record<string, number>>({});
const mealItems = ref<Row[]>([]);
// Several branches: the admin picks one (or all); remembered with the control panel.
const BRANCH_KEY = "xpos_admin_branch";
const branch = ref(localStorage.getItem(BRANCH_KEY) || "");
const branchList = ref<string[]>([]);
const backTo = history.state?.back === "/admin" ? "/admin" : "/pos";
function onBranch() {
	localStorage.setItem(BRANCH_KEY, branch.value);
	load();
}
const punchApi = window.electronAPI?.punches;
const mealSettings = ref<{ meal_expiry_enabled: number; meal_expiry_time: string; salary_cost_split?: string; is_owner?: boolean }>({
	meal_expiry_enabled: 0,
	meal_expiry_time: "07:00",
	salary_cost_split: "Home branch",
	is_owner: false,
});
const today = new Date().toISOString().slice(0, 10);
async function saveMealSettings() {
	await run(async () => {
		mealSettings.value = (await call("xpos.api.staff.save_settings", { ...mealSettings.value })) || mealSettings.value;
		showSuccess(__("Saved"));
	});
}
const punch = ref<PunchStatus>({ folder: null });
async function choosePunchFolder() {
	if (!punchApi) return;
	punch.value.folder = await punchApi.chooseFolder();
	await uploadPunches();
}
async function uploadPunches() {
	if (!punchApi) return;
	busy.value = true;
	punch.value.last = await punchApi.uploadNow();
	busy.value = false;
}

const money = (v: number) => formatWithGivenSymbol(posStore.invoiceCurrency, Number(v || 0));
const hhmm = (t?: string) => (t ? String(t).slice(11, 16) : "—");
const fmtMinutes = (m: number) => `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`;
const branches = computed(() => [...new Set(employees.value.map((e) => e.branch).filter(Boolean))]);
const totalAdvances = computed(() => monthRows.value.reduce((s, r) => s + (advances[r.employee] || 0), 0));
const sum = (k: string) => monthRows.value.reduce((s, r) => s + Number(r[k] || 0), 0);

async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
	error.value = "";
	try {
		return await fn();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

async function load() {
	await run(async () => {
		const ot = await call<Row[]>("xpos.api.staff.get_overtime", { status: "Pending", branch: branch.value });
		overtime.value = ot || [];
		pendingCount.value = overtime.value.length;
		if (tab.value === "people") {
			employees.value = (await call<Row[]>("xpos.api.staff.get_employees", { branch: branch.value })) || [];
			if (punchApi) punch.value = await punchApi.get();
			mealSettings.value = (await call("xpos.api.staff.get_settings")) || mealSettings.value;
			if (!mealItems.value.length) mealItems.value = (await call<Row[]>("xpos.api.staff.get_meal_items")) || [];
		}
		if (tab.value === "today") dayRows.value = (await call<Row[]>("xpos.api.staff.get_day", { day: day.value, branch: branch.value })) || [];
		if (tab.value === "month") {
			const m = await call<{ rows: Row[]; payroll: Row | null; is_owner?: boolean }>("xpos.api.staff.get_month", { month: month.value, branch: branch.value });
			monthRows.value = m?.rows || [];
			payroll.value = m?.payroll || null;
			isOwner.value = !!m?.is_owner;
			if (payroll.value) for (const r of monthRows.value) advances[r.employee] = Number(r.advances) || 0;
		}
	});
}

async function saveEmployee() {
	if (!edit.value) return;
	busy.value = true;
	await run(async () => {
		await call("xpos.api.staff.save_employee", { data: JSON.stringify(edit.value) });
		showSuccess(__("Saved"));
		edit.value = null;
		employees.value = (await call<Row[]>("xpos.api.staff.get_employees", { branch: branch.value })) || [];
	});
	busy.value = false;
}

async function decide(o: Row, status: string) {
	busy.value = true;
	await run(async () => {
		await call("xpos.api.staff.decide_overtime", { name: o.name, status, approved_minutes: o.approved_minutes, multiplier: o.multiplier });
		await load();
	});
	busy.value = false;
}

async function approveMonth() {
	busy.value = true;
	await run(async () => {
		const r = await call<{ total_net: number; status: string }>("xpos.api.staff.approve_payroll", { month: month.value, branch: branch.value, advances: JSON.stringify(advances) });
		showSuccess(r.status === "Prepared" ? __("Sent to the owner: {0}", [money(r.total_net)]) : __("Salaries approved: {0}", [money(r.total_net)]));
		await load();
	});
	busy.value = false;
}

onMounted(async () => {
	try {
		branchList.value = (await call<string[]>("xpos.api.staff.get_branches")) || [];
	} catch {
		branchList.value = [];
	}
	if (branch.value && !branchList.value.includes(branch.value)) branch.value = "";
	load();
});
</script>

<style scoped>
.card { border: 1px solid hsl(var(--border)); border-radius: 12px; background: hsl(var(--card)); padding: 12px; }
.col { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.field { border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; }
.tbl { width: 100%; border-collapse: collapse; background: hsl(var(--card)); border-radius: 12px; overflow: hidden; font-size: 14px; }
.tbl th { background: hsl(var(--muted)); padding: 8px; text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); }
.tbl td { border-top: 1px solid hsl(var(--border)); padding: 8px; }
.btn-primary { border-radius: 8px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 7px 14px; font-size: 14px; font-weight: 700; }
.btn-ghost { border-radius: 8px; border: 1px solid hsl(var(--border)); padding: 6px 12px; font-size: 13px; }
.btn-danger { border-radius: 8px; background: hsl(var(--destructive)); color: hsl(var(--destructive-foreground)); padding: 7px 12px; font-size: 14px; }
button:disabled { opacity: .5; }
</style>
