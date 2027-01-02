<template>
	<div class="space-y-3">
		<div class="flex flex-wrap items-center gap-2 rounded-xl border bg-card p-3 text-sm print:hidden">
			<input v-model="month" type="month" class="field w-auto" />
			<input v-model.trim="search" class="field w-48" :placeholder="__('Search by name')" />
			<label class="flex items-center gap-1"><input v-model="hideEmpty" type="checkbox" /> {{ __("Hide who has no punches") }}</label>
			<button class="btn-ghost" :disabled="busy" @click="load">🔄</button>
			<div class="flex-1" />
			<span class="text-xs text-muted-foreground">{{ __("Night shifts show on the day they started; (+1) = left the next day.") }}</span>
		</div>
		<p v-if="error" class="rounded bg-red-50 p-2 text-sm text-red-700">{{ error }}</p>
		<p v-if="busy && !data" class="text-sm text-muted-foreground">…</p>

		<div v-if="data" class="sheet space-y-4" style="min-width: 1150px">
			<h2 class="text-center text-lg font-extrabold">{{ __("Monthly attendance") }} · {{ monthLabel }}<span v-if="branch"> · {{ branch }}</span></h2>
			<p v-if="!shown.length" class="rounded-lg bg-muted p-3 text-sm">{{ __("Nobody to show.") }}</p>

			<div v-for="e in shown" :key="e.employee" data-pdf-block class="emp rounded-xl border bg-card p-2">
				<div class="mb-1 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
					<b class="text-base">{{ e.employee_name }}</b>
					<span v-if="e.code" class="text-muted-foreground">{{ __("Fingerprint ID") }}: <span dir="ltr">{{ e.code }}</span></span>
					<span v-if="e.branch" class="text-muted-foreground">{{ e.branch }}</span>
					<span v-if="e.shift_hours" class="text-muted-foreground">{{ __("Shift hours") }}: {{ e.shift_hours }}</span>
				</div>
				<table class="grid-tbl">
					<thead>
						<tr>
							<th class="lbl" />
							<th v-for="d in data.days" :key="d.date" :class="{ off: e.cells[d.date]?.state === 'O' }">
								<div>{{ Number(d.date.slice(8)) }}</div>
								<div class="wd">{{ shortDay(d.weekday) }}</div>
							</th>
						</tr>
					</thead>
					<tbody>
						<tr>
							<th class="lbl">{{ __("Arrived") }}</th>
							<td v-for="d in data.days" :key="d.date" :class="cellClass(e, d.date)">{{ e.cells[d.date]?.in || dash(e, d.date) }}</td>
						</tr>
						<tr>
							<th class="lbl">{{ __("Left at") }}</th>
							<td v-for="d in data.days" :key="d.date" :class="cellClass(e, d.date)">
								<template v-if="e.cells[d.date]?.out">{{ e.cells[d.date].out }}<div v-if="e.cells[d.date].next" class="nx" dir="ltr">+1</div></template>
								<template v-else>{{ dash(e, d.date) }}</template>
							</td>
						</tr>
						<tr>
							<th class="lbl">{{ __("Stayed") }}</th>
							<td v-for="d in data.days" :key="d.date" :class="cellClass(e, d.date)">{{ hm(e.cells[d.date]?.stayed) }}</td>
						</tr>
						<tr>
							<th class="lbl">{{ __("Late") }}</th>
							<td v-for="d in data.days" :key="d.date" :class="[cellClass(e, d.date), (e.cells[d.date]?.late || 0) > 0 ? 'late' : '']">{{ hm(e.cells[d.date]?.late) }}</td>
						</tr>
						<tr>
							<th class="lbl">{{ __("OT") }}</th>
							<td v-for="d in data.days" :key="d.date" :class="[cellClass(e, d.date), e.cells[d.date]?.ot ? (e.cells[d.date].ot_pending ? 'otw' : 'ot') : '']">{{ hm(e.cells[d.date]?.ot) }}</td>
						</tr>
						<tr>
							<th class="lbl">{{ __("State") }}</th>
							<td v-for="d in data.days" :key="d.date" :class="['st', 'st-' + (e.cells[d.date]?.state || '')]">{{ stateCode(e.cells[d.date]?.state) }}</td>
						</tr>
					</tbody>
				</table>
				<div class="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs">
					<span>{{ __("Days worked") }}: <b>{{ e.summary.days_worked }}</b></span>
					<span>{{ __("Hours stayed") }}: <b>{{ hm(e.summary.stayed) || "0:00" }}</b></span>
					<span>{{ __("Hours counted") }}: <b>{{ hm(e.summary.hours) || "0:00" }}</b></span>
					<span>{{ __("Late") }}: <b>{{ e.summary.late_times }}</b> × · <b>{{ hm(e.summary.late_minutes) || "0:00" }}</b></span>
					<span>{{ __("Absent") }}: <b>{{ e.summary.absent }}</b> / {{ e.summary.allowed_absence }}</span>
					<span>{{ __("Days off") }}: <b>{{ e.summary.days_off }}</b></span>
					<span v-if="e.summary.leave">{{ __("Leave") }}: <b>{{ e.summary.leave }}</b></span>
					<span :class="e.summary.missing ? 'text-red-700' : ''">{{ __("Missing punches") }}: <b>{{ e.summary.missing }}</b></span>
					<span>{{ __("Overtime approved") }}: <b>{{ hm(e.summary.ot_approved) || "0:00" }}</b></span>
					<span v-if="e.summary.ot_waiting" class="text-amber-700">{{ __("Overtime waiting") }}: <b>{{ hm(e.summary.ot_waiting) }}</b></span>
				</div>
			</div>

			<p class="text-xs text-muted-foreground">
				{{ __("W = worked · M = a punch is missing · A = absent · O = day off · L = leave · overtime in amber = waiting for approval") }}
			</p>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";

const props = defineProps<{ branch?: string }>();

interface Cell {
	in?: string;
	out?: string;
	next?: boolean;
	stayed?: number;
	late?: number;
	ot?: number;
	ot_pending?: boolean;
	state?: string;
}
interface Emp {
	employee: string;
	employee_name: string;
	branch: string;
	code: string;
	shift_hours: number;
	cells: Record<string, Cell>;
	summary: Record<string, number>;
}
interface Sheet {
	month: string;
	days: { date: string; weekday: string }[];
	employees: Emp[];
}

const now = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4);
const month = ref(now.toISOString().slice(0, 7));
const data = ref<Sheet | null>(null);
const busy = ref(false);
const error = ref("");
const search = ref("");
const hideEmpty = ref(true);

const monthLabel = computed(() => {
	const [y, m] = month.value.split("-");
	return `${m}/${y}`;
});

const shown = computed(() =>
	(data.value?.employees || []).filter(
		(e) => (!hideEmpty.value || e.summary.days_worked > 0) && (!search.value || e.employee_name.includes(search.value)),
	),
);

async function load() {
	busy.value = true;
	error.value = "";
	try {
		data.value = (await call<Sheet>("xpos.api.staff_attendance.month_sheet", { month: month.value, branch: props.branch || undefined })) || null;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

const hm = (m?: number) => (m && m > 0 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}` : "");
const SHORT: Record<string, string> = { Saturday: "Sat", Sunday: "Sun", Monday: "Mon", Tuesday: "Tue", Wednesday: "Wed", Thursday: "Thu", Friday: "Fri" };
const shortDay = (w: string) => __(SHORT[w] || w);
const stateCode = (s?: string) => (s ? __({ W: "W", M: "M", A: "A", O: "O", L: "L" }[s] || s) : "");
const dash = (e: Emp, d: string) => (e.cells[d]?.state === "W" || e.cells[d]?.state === "M" ? "—" : "");
const cellClass = (e: Emp, d: string) => {
	const s = e.cells[d]?.state;
	return s === "M" ? "miss" : s === "A" ? "abs" : s === "O" ? "off" : s === "L" ? "lv" : "";
};

watch(() => props.branch, load);
let timer: ReturnType<typeof setTimeout> | undefined;
watch(month, (m) => {
	clearTimeout(timer);
	if (/^\d{4}-\d{2}$/.test(m)) timer = setTimeout(load, 400);
});
onMounted(load);
</script>

<style scoped>
.grid-tbl {
	width: 100%;
	border-collapse: collapse;
	table-layout: fixed;
	font-size: 10.5px;
	line-height: 1.15;
}
.grid-tbl th,
.grid-tbl td {
	border: 1px solid #d1d5db;
	padding: 2px 1px;
	text-align: center;
	white-space: nowrap;
	overflow: hidden;
}
.grid-tbl thead th {
	background: rgba(0, 0, 0, 0.04);
	font-weight: 700;
}
.grid-tbl .lbl {
	width: 64px;
	text-align: start;
	padding-inline: 4px;
	background: rgba(0, 0, 0, 0.04);
	font-weight: 700;
}
.wd {
	font-weight: 400;
	font-size: 9px;
	opacity: 0.7;
}
.nx {
	font-size: 8.5px;
	opacity: 0.7;
}
.miss {
	background: #fef2f2;
}
.abs {
	background: #f3f4f6;
}
.off {
	background: #eff6ff;
}
.lv {
	background: #f0fdf4;
}
.late {
	color: #b91c1c;
	font-weight: 600;
}
.ot {
	color: #047857;
	font-weight: 700;
}
.otw {
	color: #b45309;
	font-weight: 700;
}
.st {
	font-weight: 700;
}
.st-W {
	color: #047857;
}
.st-M {
	color: #b91c1c;
	background: #fef2f2;
}
.st-A {
	color: #6b7280;
	background: #f3f4f6;
}
.st-O {
	color: #1d4ed8;
	background: #eff6ff;
}
.st-L {
	color: #15803d;
	background: #f0fdf4;
}
.emp {
	break-inside: avoid;
}
@media print {
	@page {
		size: A4 landscape;
		margin: 8mm;
	}
}
</style>
