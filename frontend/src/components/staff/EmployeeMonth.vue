<template>
	<div ref="rootEl" class="space-y-3">
		<div class="flex flex-wrap items-center gap-2 rounded-xl border bg-card p-3 text-sm print:hidden">
			<select v-model="employee" class="field w-auto" @change="load">
				<option value="">— {{ __("All employees") }} —</option>
				<option v-for="e in employees" :key="e.name" :value="e.name">{{ e.employee_name }}</option>
			</select>
			<input v-model="month" type="month" class="field w-auto" @change="load" />
			<button class="btn-ghost" @click="print">🖨 {{ __("Print") }}</button>
			<button class="btn-ghost" :disabled="pdfBusy" @click="savePdf">⬇ {{ pdfBusy ? "…" : "PDF" }}</button>
			<button class="btn-ghost" @click="showLog = !showLog; showLog && loadLog()">✍ {{ __("Changes by hand") }}</button>
		</div>

		<!-- An approved month: shown as approved (later changes to shifts / rates don't touch it). -->
		<div v-if="data && data.frozen" class="rounded-xl border p-2 text-xs" :class="data.changed_after ? 'border-amber-300 bg-amber-50 text-amber-800' : 'border-emerald-300 bg-emerald-50 text-emerald-800'">
			🔒 {{ __("This month's salaries are approved: it shows as it was approved.") }}
			<b v-if="data.changed_after"> ⚠️ {{ __("The owner changed punches after the approval (the salary paid stays as it was).") }}</b>
		</div>

		<div v-if="showLog" class="rounded-xl border bg-card p-3 text-sm">
			<b>✍ {{ __("Changes by hand") }} · {{ month }}</b>
			<table class="tbl mt-2 w-full">
				<thead><tr><th>{{ __("Time") }}</th><th>{{ __("By") }}</th><th>{{ __("Employee") }}</th><th>{{ __("Details") }}</th></tr></thead>
				<tbody>
					<tr v-for="(r, i) in log" :key="i"><td dir="ltr" class="text-xs">{{ r.at }}</td><td>{{ r.user_name }}</td><td>{{ r.employee_name }}</td><td class="text-xs">{{ logLabel(r.details) }}</td></tr>
				</tbody>
			</table>
			<p v-if="!log.length" class="text-xs text-muted-foreground">{{ __("Nothing yet.") }}</p>
		</div>

		<!-- Everyone in one table -->
		<table v-if="!employee && all.length" class="tbl w-full text-sm">
			<thead>
				<tr><th>{{ __("Employee") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Days worked") }}</th><th>{{ __("Hours paid") }}</th><th>{{ __("Late") }}</th><th>{{ __("Absent") }}</th><th>{{ __("Days to complete") }}</th><th>{{ __("Overtime waiting") }}</th></tr>
			</thead>
			<tbody>
				<tr v-for="e in all" :key="e.name" class="cursor-pointer hover:bg-muted/40" @click="employee = e.name; load()">
					<td class="font-semibold underline">{{ e.employee_name }}</td>
					<td>{{ e.branch }}</td>
					<td>{{ e.days_worked }}</td>
					<td>{{ e.hours }}</td>
					<td>{{ e.late_times ? `${e.late_times} × · ${e.late_minutes} ${__("min")}` : "—" }}</td>
					<td :class="e.absent > e.allowed_absence ? 'font-bold text-red-700' : ''">{{ e.absent }} / {{ e.allowed_absence }}</td>
					<td :class="e.missing ? 'font-bold text-amber-700' : ''">{{ e.missing || "—" }}</td>
					<td>{{ e.overtime_waiting || "—" }}</td>
				</tr>
			</tbody>
		</table>

		<template v-if="data">
			<div class="rounded-xl border bg-card p-3">
				<h3 class="text-lg font-bold">{{ data.employee_name }} · {{ data.month }}</h3>
				<p v-if="data.locked" class="text-xs text-amber-700">🔒 {{ __("The salaries of this month are approved: only the owner changes its punches.") }}</p>
				<p class="text-xs text-muted-foreground">
					{{ __("Day length") }}: {{ data.rules.shift_hours ? data.rules.shift_hours + " " + __("hours") : __("the shift's length") }}
					· {{ __("Days off allowed a month") }}: {{ data.rules.allowed_absence }}
					<template v-if="data.rules.weekly_off.length"> · {{ __("Weekly days off") }}: {{ data.rules.weekly_off.map((w: string) => __(w)).join("، ") }}</template>
					<template v-if="data.rules.count_early"> · {{ __("Arriving early counts") }}</template>
				</p>
				<div class="mt-2 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
					<div class="stat"><span>{{ __("Days worked") }}</span><b>{{ t.days_worked }}</b></div>
					<div class="stat"><span>{{ __("Hours paid") }}</span><b>{{ t.hours }}</b></div>
					<div class="stat"><span>{{ __("Extra (overtime)") }}</span><b>{{ t.extra }}</b></div>
					<div class="stat"><span>{{ __("Late") }}</span><b>{{ t.late_times }} × · {{ t.late_minutes }} {{ __("min") }}</b><small v-if="data.can_see_pay && t.late_deduction">− {{ money(t.late_deduction) }}</small></div>
					<div class="stat" :class="t.over_absence ? 'text-red-700' : ''">
						<span>{{ __("Absent") }}</span><b>{{ t.absent }} / {{ t.allowed_absence }}</b>
						<small v-if="data.can_see_pay && t.absence_pay">+ {{ money(t.absence_pay) }}</small>
						<small v-if="data.can_see_pay && t.absence_deduction">− {{ money(t.absence_deduction) }}</small>
					</div>
					<div class="stat" :class="t.missing ? 'text-amber-700' : ''"><span>{{ __("Days to complete") }}</span><b>{{ t.missing }}</b></div>
				</div>
			</div>

			<table class="tbl w-full text-sm">
				<thead>
					<tr>
						<th>{{ __("Day") }}</th>
						<th>{{ __("Came at") }}</th>
						<th>{{ __("Left at") }}</th>
						<th>{{ __("Late") }}</th>
						<th>{{ __("Stayed") }}</th>
						<th>{{ __("Paid") }}</th>
						<th>{{ __("Overtime") }}</th>
						<th>{{ __("State") }}</th>
						<th class="print:hidden" />
					</tr>
				</thead>
				<tbody>
					<template v-for="d in data.days" :key="d.date">
						<tr v-if="!d.sessions.length" :class="d.absent ? 'bg-red-50' : d.day_off ? 'bg-muted/40' : ''">
							<td class="whitespace-nowrap">{{ dayLabel(d) }}</td>
							<td colspan="6" class="text-xs text-muted-foreground">{{ d.absent ? "❌ " + __("Absent") : d.day_off ? "🌴 " + __("Day off") : "" }}</td>
							<td />
							<td class="print:hidden"><button v-if="data.can_edit && !lockedForMe && !future(d.date)" class="text-xs underline" @click="openAdd(d.date, 'IN')">+ {{ __("Add") }}</button></td>
						</tr>
						<tr v-for="(s, i) in d.sessions" :key="d.date + i" :class="s.status !== 'Complete' ? 'bg-amber-50' : ''">
							<td class="whitespace-nowrap">{{ i === 0 ? dayLabel(d) : "" }}</td>
							<td dir="ltr">{{ s.in || "—" }}<span v-if="hasManual(s, 'IN')" :title="manualTitle(s, 'IN')"> ✍</span></td>
							<td dir="ltr">{{ s.out || "—" }}<span v-if="s.out && s.out_day !== d.date" class="text-xs"> (+1)</span><span v-if="hasManual(s, 'OUT')" :title="manualTitle(s, 'OUT')"> ✍</span></td>
							<td>
								<span v-if="s.late" class="text-red-700">{{ s.late }} {{ __("min") }}</span>
								<span v-else-if="s.early" class="text-emerald-700">{{ __("{0} min early", [s.early]) }}</span>
								<span v-else>—</span>
							</td>
							<td>{{ hm(s.stayed) }}</td>
							<td>{{ hm(s.minutes) }}</td>
							<td>
								<span v-if="s.overtime">{{ hm(s.overtime.minutes) }} · {{ __(s.overtime.status) }}</span>
								<span v-else-if="s.extra" class="text-xs text-muted-foreground">{{ hm(s.extra) }} ({{ __("below the minimum") }})</span>
								<span v-else>—</span>
							</td>
							<td>{{ stateLabel(s.status) }}</td>
							<td class="print:hidden whitespace-nowrap">
								<template v-if="data.can_edit && !lockedForMe">
									<button v-if="s.status === 'Missing out'" class="text-xs underline" @click="openAdd(d.date, 'OUT', s)">+ {{ __("Add the leaving time") }}</button>
									<button v-if="s.status === 'Missing in'" class="text-xs underline" @click="openAdd(d.date, 'IN', s)">+ {{ __("Add the arriving time") }}</button>
									<button v-if="data.can_approve && s.early && s.status === 'Complete'" class="ms-2 text-xs underline" @click="countEarly(s)">{{ s.count_early ? __("Don't count early") : __("Count early") }}</button>
									<button class="ms-2 text-xs underline" @click="openPunches = openPunches === d.date + i ? '' : d.date + i">{{ __("Punches") }}</button>
								</template>
							</td>
						</tr>
						<template v-for="(s, i) in d.sessions" :key="'p' + d.date + i">
							<tr v-if="openPunches === d.date + i" class="bg-muted/30 print:hidden">
								<td colspan="9">
									<div v-for="p in s.punches" :key="p.name" class="flex items-center justify-between py-0.5 text-xs">
										<span dir="ltr">{{ p.time }} · {{ p.log_type === "IN" ? __("In") : __("Out") }} · {{ p.source }}<template v-if="p.manual_by"> · ✍ {{ p.manual_by }}: {{ p.reason }}</template></span>
										<button class="text-red-600 underline" @click="removePunch(p)">{{ __("Delete") }}</button>
									</div>
									<button class="mt-1 text-xs underline" @click="openAdd(d.date, 'IN', s)">+ {{ __("Add a punch") }}</button>
								</td>
							</tr>
						</template>
					</template>
				</tbody>
			</table>

			<div v-if="add" class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 print:hidden" @click.self="add = null">
				<div class="w-80 space-y-2 rounded-xl bg-card p-4 text-sm">
					<b>{{ __("Add a punch by hand") }}</b>
					<div class="flex gap-2">
						<label class="flex items-center gap-1"><input v-model="add.log_type" type="radio" value="IN" /> {{ __("In") }}</label>
						<label class="flex items-center gap-1"><input v-model="add.log_type" type="radio" value="OUT" /> {{ __("Out") }}</label>
					</div>
					<input v-model="add.date" type="date" class="field" />
					<input v-model="add.time" type="time" class="field" />
					<input v-model.trim="add.reason" class="field" :placeholder="__('Why (e.g. forgot to punch)')" />
					<div class="flex gap-2">
						<button class="btn-primary" :disabled="busy || !add.time || !add.reason" @click="saveAdd">{{ __("Save") }}</button>
						<button class="btn-ghost" @click="add = null">{{ __("Cancel") }}</button>
					</div>
				</div>
			</div>
		</template>
		<p v-if="error" class="rounded bg-red-50 p-2 text-sm text-red-700">{{ error }}</p>
	</div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { call, showSuccess } from "@/services/api";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { __ } from "@/lib/translate";
import { usePosStore } from "@/stores/posStore";

type Row = Record<string, any>;
const props = defineProps<{ branch?: string }>();
const employees = ref<Row[]>([]);
const employee = ref("");
const month = ref(new Date().toISOString().slice(0, 7));
const data = ref<Row | null>(null);
const busy = ref(false);
const error = ref("");
const openPunches = ref("");
const add = ref<Row | null>(null);
const t = computed(() => data.value?.totals || {});
const all = ref<Row[]>([]);
const log = ref<Row[]>([]);
const showLog = ref(false);
// Approved month: the server lets only the owner change it (the buttons stay for them).
const lockedForMe = computed(() => !!data.value?.locked && !data.value?.is_owner);
const posStore = usePosStore();
const money = (v: number) => formatWithGivenSymbol(posStore.invoiceCurrency, Number(v || 0));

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

async function load() {
	if (!employee.value) {
		data.value = null;
		await run(async () => {
			all.value = (await call<Row[]>("xpos.api.staff_attendance.all_month", { month: month.value, branch: props.branch || undefined })) || [];
		});
		return;
	}
	await run(async () => {
		data.value = await call<Row>("xpos.api.staff_attendance.employee_month", { employee: employee.value, month: month.value });
	});
}

const hm = (m: number) => (m ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}` : "—");
const future = (d: string) => d > new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const dayLabel = (d: Row) => `${__(d.weekday)} ${d.date.slice(8)}/${d.date.slice(5, 7)}`;
const stateLabel = (s: string) =>
	({ Complete: "✅", "Missing out": "⚠ " + __("No leaving time"), "Missing in": "⚠ " + __("No arriving time"), "On leave": "🚶 " + __("Out with permission") })[s] || s;
const hasManual = (s: Row, type: string) => s.punches.some((p: Row) => p.log_type === type && p.manual_by);
const manualTitle = (s: Row, type: string) =>
	s.punches
		.filter((p: Row) => p.log_type === type && p.manual_by)
		.map((p: Row) => `${p.manual_by}: ${p.reason}`)
		.join("\n");

function openAdd(date: string, logType: string, s?: Row) {
	const base = s?.in && logType === "OUT" ? s.in : "";
	add.value = { date, time: base ? "" : "", log_type: logType, reason: "" };
}

async function saveAdd() {
	const a = add.value;
	if (!a) return;
	await run(async () => {
		await call("xpos.api.staff_attendance.add_punch", { employee: employee.value, time: `${a.date} ${a.time}:00`, log_type: a.log_type, reason: a.reason });
		add.value = null;
		showSuccess(__("Saved"));
		data.value = await call<Row>("xpos.api.staff_attendance.employee_month", { employee: employee.value, month: month.value });
	});
}

async function removePunch(p: Row) {
	const reason = prompt(__("Why delete this punch?"));
	if (!reason) return;
	await run(async () => {
		await call("xpos.api.staff_attendance.delete_punch", { name: p.name, reason });
		data.value = await call<Row>("xpos.api.staff_attendance.employee_month", { employee: employee.value, month: month.value });
	});
}

async function countEarly(s: Row) {
	const first = s.punches[0];
	await run(async () => {
		await call("xpos.api.staff_attendance.set_count_early", { name: first.name, value: s.count_early ? 0 : 1 });
		data.value = await call<Row>("xpos.api.staff_attendance.employee_month", { employee: employee.value, month: month.value });
	});
}

async function loadLog() {
	await run(async () => {
		log.value = (await call<Row[]>("xpos.api.staff_attendance.manual_log", { month: month.value })) || [];
	});
}

const logLabel = (d: string) => String(d || "").replace(/^Added/, __("Added")).replace(/^Deleted/, __("Deleted"));

function print() {
	window.print();
}

const rootEl = ref<HTMLElement | null>(null);
const pdfBusy = ref(false);
async function savePdf() {
	if (!rootEl.value) return;
	pdfBusy.value = true;
	try {
		const { downloadPdf } = await import("@/services/pdfExport");
		const who = data.value?.employee_name || __("All employees");
		await downloadPdf(rootEl.value, `${who} - ${month.value}`);
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		pdfBusy.value = false;
	}
}

onMounted(async () => {
	await run(async () => {
		employees.value = (await call<Row[]>("xpos.api.staff.get_employees", { branch: props.branch || undefined })) || [];
	});
	const pre = new URLSearchParams(location.search).get("employee") || sessionStorage.getItem("xpos_open_employee") || "";
	sessionStorage.removeItem("xpos_open_employee");
	if (pre) employee.value = pre;
	await load();
});
</script>

<style scoped>
.stat {
	display: flex;
	flex-direction: column;
	border-radius: 0.6rem;
	border: 1px solid hsl(var(--border));
	padding: 0.4rem 0.6rem;
}
.stat span {
	font-size: 0.75rem;
	color: hsl(var(--muted-foreground));
}
</style>
