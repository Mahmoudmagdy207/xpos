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
				<!-- The meal of each weekday and of special days (per branch). -->
				<div class="card space-y-3" data-testid="meal-plan">
					<div class="flex flex-wrap items-center gap-2">
						<b>📅 {{ __("Weekly meal plan") }}</b>
						<select v-if="plan.branches.length > 1" v-model="plan.branch" class="field w-auto" @change="loadPlan">
							<option v-for="b in plan.branches" :key="b" :value="b">🏪 {{ b }}</option>
						</select>
					</div>
					<p class="text-xs text-muted-foreground">{{ __("Everyone who clocks in gets the meal of the day; an employee marked 'Always this meal' gets their own. A day with no meal: each employee's own meal.") }}</p>
					<div class="grid gap-2 sm:grid-cols-2">
						<label v-for="d in WEEK" :key="d.n" class="row">
							<span>{{ __(d.label) }}</span>
							<select v-model="plan.week[d.n]" class="field w-56">
								<option :value="undefined">— {{ __("No meal planned") }} —</option>
								<option v-for="it in plan.items" :key="it.item" :value="it.item">{{ KIND_ICON[it.kind] }} {{ it.item_name }}</option>
							</select>
						</label>
					</div>
					<div class="space-y-2">
						<b class="text-sm">⭐ {{ __("A different meal on a certain day") }}</b>
						<div v-for="(d, i) in plan.days" :key="i" class="flex flex-wrap items-center gap-2">
							<input v-model="d.date" type="date" class="field w-40" />
							<select v-model="d.item" class="field w-56">
								<option v-for="it in plan.items" :key="it.item" :value="it.item">{{ KIND_ICON[it.kind] }} {{ it.item_name }}</option>
							</select>
							<button class="btn-ghost" @click="plan.days.splice(i, 1)">✕</button>
						</div>
						<button class="btn-ghost text-sm" @click="plan.days.push({ date: mealDate, item: plan.items[0]?.item })">+ {{ __("Add a day") }}</button>
					</div>
					<button class="btn-primary" :disabled="busy || !plan.branch" @click="savePlan">💾 {{ __("Save the plan") }}</button>
				</div>

				<!-- Staff-only meals: made here from a recipe, or bought from outside. -->
				<div class="card space-y-2" data-testid="meal-items">
					<div class="flex flex-wrap items-center gap-2">
						<b>🍲 {{ __("Staff meals (not sold)") }}</b>
						<button class="btn-ghost text-sm" @click="mealItem = { item: '', item_name: '', kind: 'Inside', recipe: [] }">+ {{ __("New meal") }}</button>
					</div>
					<p class="text-xs text-muted-foreground">{{ __("Made here: its materials leave stock when it is handed over. Bought from outside: buy it from Purchases (quantity and price); one leaves stock with each meal.") }}</p>
					<div class="flex flex-wrap gap-2">
						<button v-for="it in plan.items.filter((x) => x.kind !== 'Menu')" :key="it.item" class="chip" @click="openMealItem(it.item)">{{ KIND_ICON[it.kind] }} {{ it.item_name }}</button>
					</div>
					<div v-if="mealItem" class="space-y-2 rounded-lg border p-3">
						<label class="row">{{ __("Name") }}<input v-model="mealItem.item_name" class="field w-56" /></label>
						<label class="row">{{ __("Kind") }}
							<select v-model="mealItem.kind" class="field w-56" :disabled="!!mealItem.item">
								<option value="Inside">🍳 {{ __("Made here (recipe)") }}</option>
								<option value="Outside">🛍️ {{ __("Bought from outside") }}</option>
							</select>
						</label>
						<div v-if="mealItem.kind === 'Inside'" class="space-y-1">
							<b class="text-sm">{{ __("Recipe") }}</b>
							<div v-for="(r, i) in mealItem.recipe" :key="i" class="flex items-center gap-2">
								<select v-model="r.item" class="field flex-1">
									<option v-for="m in plan.materials" :key="m.item" :value="m.item">{{ m.item_name }} ({{ m.uom }})</option>
								</select>
								<input v-model.number="r.qty" type="number" min="0" step="0.001" class="field w-24" />
								<button class="btn-ghost" @click="mealItem.recipe.splice(i, 1)">✕</button>
							</div>
							<button class="btn-ghost text-sm" @click="mealItem.recipe.push({ item: plan.materials[0]?.item, qty: 1 })">+ {{ __("Add a material") }}</button>
						</div>
						<div class="flex gap-2">
							<button class="btn-primary" :disabled="busy || !mealItem.item_name" @click="saveMealItem">💾 {{ __("Save") }}</button>
							<button class="btn-ghost" @click="mealItem = null">{{ __("Cancel") }}</button>
						</div>
					</div>
				</div>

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
							<td>{{ m.qty }} × {{ m.item }} <span v-if="m.stock_missing" class="chip bad" :title="__('Handed over with nothing in stock: record its purchase.')">⚠ {{ __("Not in stock") }}</span></td>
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
					<label class="flex items-center gap-2 text-sm"><input v-model="rules.meal_on_manual_punch" type="checkbox" :true-value="1" :false-value="0" :disabled="!rules.can_edit" /> {{ __("A clock-in added by hand today gets the meal") }}</label>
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
const mealDate = ref(new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10));
const mealBranch = ref("");
// Python weekdays (0 = Monday), shown from Saturday.
const WEEK = [
	{ n: "5", label: "Saturday" },
	{ n: "6", label: "Sunday" },
	{ n: "0", label: "Monday" },
	{ n: "1", label: "Tuesday" },
	{ n: "2", label: "Wednesday" },
	{ n: "3", label: "Thursday" },
	{ n: "4", label: "Friday" },
];
const KIND_ICON: Record<string, string> = { Menu: "📋", Inside: "🍳", Outside: "🛍️" };
const plan = ref<{ branch: string; branches: string[]; week: Record<string, string | undefined>; days: { date: string; item: string }[]; items: Row[]; materials: Row[] }>({
	branch: "",
	branches: [],
	week: {},
	days: [],
	items: [],
	materials: [],
});
const mealItem = ref<{ item: string; item_name: string; kind: string; recipe: { item: string; qty: number }[] } | null>(null);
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
		if (tab.value === "meals") {
			meals.value = (await call<typeof meals.value>("xpos.api.staff_setup.get_meals", { date: mealDate.value, branch: mealBranch.value || null })) || meals.value;
			if (!plan.value.branches.length) await loadPlan();
		}
		if (tab.value === "rules") rules.value = (await call<Row>("xpos.api.staff_setup.get_staff_settings")) || rules.value;
	} catch (e) {
		fail(e);
	}
}

async function loadPlan() {
	try {
		const p = await call<typeof plan.value>("xpos.api.meal_plan.get_plan", { branch: plan.value.branch || null });
		if (p) plan.value = { ...p, week: { ...(p.week || {}) } };
	} catch (e) {
		fail(e);
	}
}
async function savePlan() {
	busy.value = true;
	error.value = "";
	try {
		const week = Object.fromEntries(Object.entries(plan.value.week).filter(([, v]) => !!v));
		const p = await call<typeof plan.value>("xpos.api.meal_plan.save_plan", { branch: plan.value.branch, week: JSON.stringify(week), days: JSON.stringify(plan.value.days) });
		if (p) plan.value = { ...p, week: { ...(p.week || {}) } };
		okMsg.value = `✓ ${__("Saved")}`;
	} catch (e) {
		fail(e);
	} finally {
		busy.value = false;
	}
}
async function openMealItem(item: string) {
	try {
		const m = await call<{ item: string; item_name: string; kind: string; recipe: { item: string; qty: number }[] }>("xpos.api.meal_plan.get_meal_item", { item });
		if (m) mealItem.value = { ...m, recipe: m.recipe || [] };
	} catch (e) {
		fail(e);
	}
}
async function saveMealItem() {
	if (!mealItem.value) return;
	busy.value = true;
	error.value = "";
	try {
		const r = await call<{ item: string; items: Row[] }>("xpos.api.meal_plan.save_meal_item", { data: JSON.stringify(mealItem.value) });
		if (r?.items) plan.value.items = r.items;
		okMsg.value = `✓ ${__("Saved")}: ${mealItem.value.item_name}`;
		mealItem.value = null;
	} catch (e) {
		fail(e);
	} finally {
		busy.value = false;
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
.col { display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: hsl(var(--muted-foreground)); }
.row { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 14px; }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; background: hsl(var(--card)); }
</style>
