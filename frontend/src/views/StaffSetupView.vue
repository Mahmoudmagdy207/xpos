<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">🕒 {{ __("Shifts & staff rules") }}</div>
			<nav class="ms-auto flex flex-wrap gap-1 rounded-xl bg-muted p-1 text-sm">
				<button
					v-for="t in TABS"
					:key="t.id"
					class="rounded-lg px-3 py-1.5 font-semibold"
					:class="tab === t.id ? 'bg-card text-primary shadow' : 'text-muted-foreground'"
					@click="setTab(t.id)"
				>
					{{ t.icon }} {{ __(t.label) }}
				</button>
			</nav>
		</header>

		<main class="flex-1 overflow-y-auto p-4 pb-24">
			<p v-if="error" class="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">{{ error }}</p>
			<p v-if="okMsg" class="mb-3 rounded-lg bg-green-50 p-3 text-sm text-green-800 dark:bg-green-950/40 dark:text-green-300">{{ okMsg }}</p>

			<!-- Shifts -->
			<section v-if="tab === 'shifts'" class="mx-auto max-w-4xl space-y-3">
				<p class="text-sm text-muted-foreground">{{ __("A branch with its own shifts uses them; the others use the shifts for every branch. Special days (Ramadan, a holiday) replace the normal shifts on those days.") }}</p>
				<table class="tbl">
					<thead><tr><th>{{ __("Shift") }}</th><th>{{ __("From") }}</th><th>{{ __("To") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Special days") }}</th><th></th></tr></thead>
					<tbody>
						<tr v-for="s in shifts.rows" :key="s.name">
							<td><b>{{ s.name }}</b></td>
							<td dir="ltr">{{ s.start }}</td>
							<td dir="ltr">{{ s.end }}</td>
							<td class="text-xs">{{ s.branch || __("Every branch") }}</td>
							<td class="text-xs" dir="ltr">{{ s.from_date ? `${s.from_date} → ${s.to_date || "…"}` : "" }}</td>
							<td class="whitespace-nowrap text-end">
								<button class="btn-ghost !py-1 text-xs" @click="editShift(s)">✏️ {{ __("Edit") }}</button>
								<button v-if="shifts.can_edit_all" class="btn-ghost !py-1 text-xs text-red-600" @click="removeShift(s)">🗑</button>
							</td>
						</tr>
					</tbody>
				</table>
				<button class="btn-primary !py-1.5 text-sm" @click="newShift">＋ {{ __("New shift") }}</button>

				<div v-if="shift" class="card grid gap-2 sm:grid-cols-2">
					<label class="col sm:col-span-2">{{ __("Shift name") }}<input v-model.trim="shift.name" class="field" /></label>
					<label class="col">{{ __("From") }}<input v-model="shift.start" type="time" class="field" dir="ltr" /></label>
					<label class="col">{{ __("To") }}<input v-model="shift.end" type="time" class="field" dir="ltr" /></label>
					<label class="col sm:col-span-2">{{ __("Branch") }}
						<select v-model="shift.branch" class="field">
							<option v-if="shifts.can_edit_all" value="">{{ __("Every branch") }}</option>
							<option v-for="b in shifts.branches" :key="b" :value="b">🏪 {{ b }}</option>
						</select>
					</label>
					<label class="flex items-center gap-2 text-sm sm:col-span-2"><input v-model="shift.special" type="checkbox" /> {{ __("Only on special days") }}</label>
					<template v-if="shift.special">
						<label class="col">{{ __("From day") }}<input v-model="shift.from_date" type="date" class="field" /></label>
						<label class="col">{{ __("To day") }}<input v-model="shift.to_date" type="date" class="field" /></label>
					</template>
					<div class="flex gap-2 sm:col-span-2">
						<button class="btn-primary" :disabled="busy || !shift.name || !shift.start || !shift.end" @click="saveShift">{{ __("Save") }}</button>
						<button class="btn-ghost" @click="shift = null">{{ __("Cancel") }}</button>
					</div>
				</div>
			</section>

			<!-- Staff meals -->
			<section v-if="tab === 'meals'" class="mx-auto max-w-4xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<input v-model="mealDate" type="date" class="field w-40" @change="load" />
					<select v-if="meals.branches.length > 1" v-model="mealBranch" class="field w-auto" @change="load">
						<option value="">🏢 {{ __("All branches") }}</option>
						<option v-for="b in meals.branches" :key="b" :value="b">🏪 {{ b }}</option>
					</select>
					<span v-for="(n, st) in meals.counts" :key="st" class="chip" :class="STATUS_CLASS[st]">{{ __(st) }}: {{ n }}</span>
				</div>
				<p class="text-xs text-muted-foreground">{{ __("Each employee's meal is set on their card in Staff. It waits for the cashier when they clock in.") }}</p>
				<table class="tbl">
					<thead><tr><th>{{ __("Employee") }}</th><th>{{ __("Meal") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Status") }}</th><th>{{ __("Handed over by") }}</th></tr></thead>
					<tbody>
						<tr v-for="m in meals.rows" :key="m.name">
							<td><b>{{ m.employee }}</b></td>
							<td>{{ m.qty }} × {{ m.item }}</td>
							<td class="text-xs">{{ m.branch }}</td>
							<td><span class="chip" :class="STATUS_CLASS[m.status]">{{ __(m.status) }}</span></td>
							<td class="text-xs">{{ m.given_by }} <span dir="ltr">{{ m.given_at }}</span></td>
						</tr>
					</tbody>
				</table>
				<p v-if="!meals.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Staff rules -->
			<section v-if="tab === 'rules'" class="mx-auto max-w-2xl space-y-3">
				<p v-if="!rules.can_edit" class="text-xs text-muted-foreground">👁 {{ __("Only the owner changes the staff rules.") }}</p>
				<div class="card space-y-3">
					<b>⏱ {{ __("Clocking and overtime") }}</b>
					<label class="row">{{ __("Overtime counts after (minutes)") }}<input v-model.number="rules.min_overtime_minutes" type="number" min="0" class="field w-28" :disabled="!rules.can_edit" /></label>
					<label class="row">{{ __("One overtime hour is paid as (hours)") }}<input v-model.number="rules.overtime_multiplier" type="number" min="1" step="0.25" class="field w-28" :disabled="!rules.can_edit" /></label>
					<label class="row">{{ __("Clock-in counts within (hours) of a shift start") }}<input v-model.number="rules.shift_window_hours" type="number" min="0" step="0.5" class="field w-28" :disabled="!rules.can_edit" /></label>
					<label class="flex items-center gap-2 text-sm"><input v-model="rules.skip_phone_location" type="checkbox" :true-value="1" :false-value="0" :disabled="!rules.can_edit" /> {{ __("Don't check the attendance phone's location (the phone stays in the branch)") }}</label>
				</div>
				<div class="card space-y-3">
					<b>🍽️ {{ __("Staff meals") }}</b>
					<label class="flex items-center gap-2 text-sm"><input v-model="rules.meal_expiry_enabled" type="checkbox" :true-value="1" :false-value="0" :disabled="!rules.can_edit" /> {{ __("Remove meals not handed over") }}</label>
					<label v-if="rules.meal_expiry_enabled" class="row">{{ __("Remove them at") }}<input v-model="rules.meal_expiry_time" type="time" class="field w-32" dir="ltr" :disabled="!rules.can_edit" /></label>
				</div>
				<div class="card space-y-3">
					<b>💵 {{ __("Salaries and leave") }}</b>
					<label class="row">{{ __("Salary of staff who work in more than one branch") }}
						<select v-model="rules.salary_cost_split" class="field w-auto" :disabled="!rules.can_edit">
							<option value="Home branch">{{ __("All on their own branch") }}</option>
							<option value="By hours">{{ __("Split on the branches by hours") }}</option>
						</select>
					</label>
					<label class="row">{{ __("Paid leave days a year") }}<input v-model.number="rules.leave_days_per_year" type="number" min="0" class="field w-28" :disabled="!rules.can_edit" /></label>
					<label class="row">{{ __("Hours paid for a leave day") }}<input v-model.number="rules.leave_day_hours" type="number" min="0" step="0.5" class="field w-28" :disabled="!rules.can_edit" /></label>
				</div>
				<button v-if="rules.can_edit" class="btn-primary" :disabled="busy" @click="saveRules">{{ __("Save") }}</button>
			</section>
		</main>
	</div>
</template>

<script setup lang="ts">
// Shifts (per branch, special days), the day's staff meals, and the staff rules.
import { onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";

type Row = Record<string, any>;
const TABS = [
	{ id: "shifts", label: "Shifts", icon: "🕒" },
	{ id: "meals", label: "Staff Meals", icon: "🍽️" },
	{ id: "rules", label: "Staff rules", icon: "📏" },
];
const STATUS_CLASS: Record<string, string> = { Given: "ok", Waiting: "warn", Skipped: "", Expired: "bad" };
const params = new URLSearchParams(location.search);
const tab = ref(TABS.some((t) => t.id === params.get("tab")) ? String(params.get("tab")) : "shifts");
const shifts = ref<{ rows: Row[]; branches: string[]; can_edit_all: boolean }>({ rows: [], branches: [], can_edit_all: false });
const shift = ref<Row | null>(null);
const meals = ref<{ rows: Row[]; counts: Record<string, number>; branches: string[] }>({ rows: [], counts: {}, branches: [] });
const mealDate = ref(new Date().toISOString().slice(0, 10));
const mealBranch = ref("");
const rules = ref<Row>({ can_edit: false });
const busy = ref(false);
const error = ref("");
const okMsg = ref("");

function fail(e: unknown) {
	error.value = e instanceof Error ? e.message : String(e);
}
function setTab(t: string) {
	tab.value = t;
	error.value = "";
	okMsg.value = "";
	void load();
}
function newShift() {
	shift.value = { old_name: "", name: "", start: "10:00", end: "18:00", branch: shifts.value.can_edit_all ? "" : shifts.value.branches[0] || "", special: false, from_date: "", to_date: "" };
}
function editShift(s: Row) {
	shift.value = { ...s, old_name: s.name, special: !!s.from_date };
}

async function load() {
	error.value = "";
	try {
		if (tab.value === "shifts") shifts.value = (await call<typeof shifts.value>("xpos.api.staff_setup.get_shifts")) || shifts.value;
		if (tab.value === "meals") meals.value = (await call<typeof meals.value>("xpos.api.staff_setup.get_meals", { date: mealDate.value, branch: mealBranch.value || null })) || meals.value;
		if (tab.value === "rules") rules.value = (await call<Row>("xpos.api.staff_setup.get_staff_settings")) || rules.value;
	} catch (e) {
		fail(e);
	}
}

async function saveShift() {
	if (!shift.value) return;
	busy.value = true;
	error.value = "";
	try {
		const s = shift.value;
		await call("xpos.api.staff_setup.save_shift", {
			data: JSON.stringify({ ...s, from_date: s.special ? s.from_date : null, to_date: s.special ? s.to_date : null }),
		});
		okMsg.value = `✓ ${__("Saved")}: ${s.name}`;
		shift.value = null;
		await load();
	} catch (e) {
		fail(e);
	} finally {
		busy.value = false;
	}
}
async function removeShift(s: Row) {
	const ask = s.used
		? __("Delete the shift {0}? Its {1} punches stay, and each day is counted on the shift nearest to its time. Months whose salaries are approved stay as approved.", [s.name, s.used])
		: __("Delete the shift {0}?", [s.name]);
	if (!confirm(ask)) return;
	try {
		await call("xpos.api.staff_setup.delete_shift", { name: s.name });
		await load();
	} catch (e) {
		fail(e);
	}
}
async function saveRules() {
	busy.value = true;
	error.value = "";
	try {
		rules.value = (await call<Row>("xpos.api.staff_setup.save_staff_settings", { data: JSON.stringify(rules.value) })) || rules.value;
		okMsg.value = `✓ ${__("Saved")}`;
	} catch (e) {
		fail(e);
	} finally {
		busy.value = false;
	}
}

onMounted(load);
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 10px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; color: hsl(var(--foreground)); }
.col { display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: hsl(var(--muted-foreground)); }
.row { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 14px; }
.btn-primary { border-radius: 12px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 9px 18px; font-weight: 700; font-size: 15px; }
.btn-primary:disabled { opacity: 0.45; }
.btn-ghost { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; font-size: 13px; background: hsl(var(--card)); }
.card { border: 1px solid hsl(var(--border)); border-radius: 14px; background: hsl(var(--card)); padding: 12px 14px; }
.chip { border-radius: 999px; padding: 1px 8px; font-size: 12px; white-space: nowrap; background: hsl(var(--muted)); }
.chip.bad { background: rgb(254 226 226); color: rgb(153 27 27); }
.chip.ok { background: rgb(220 252 231); color: rgb(22 101 52); }
.chip.warn { background: rgb(254 243 199); color: rgb(146 64 14); }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; background: hsl(var(--card)); }
.tbl th { text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); padding: 8px; border-bottom: 1px solid hsl(var(--border)); }
.tbl td { padding: 6px 8px; border-bottom: 1px solid hsl(var(--border)); }
</style>
