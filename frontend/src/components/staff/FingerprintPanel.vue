<template>
	<div class="space-y-4">
		<!-- Devices -->
		<div class="rounded-xl border bg-card p-3">
			<div class="mb-2 flex items-center justify-between">
				<h3 class="font-bold">{{ __("Fingerprint devices") }}</h3>
				<button v-if="data.can_edit" class="rounded-lg border px-3 py-1 text-sm font-semibold" @click="newDevice">+ {{ __("Add device") }}</button>
			</div>
			<table class="tbl w-full text-sm">
				<thead>
					<tr><th>{{ __("Name") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Brand") }}</th><th>IP</th><th>{{ __("People") }}</th><th>{{ __("Last pulled") }}</th><th></th></tr>
				</thead>
				<tbody>
					<tr v-for="d in data.devices" :key="d.name" :class="device === d.name ? 'bg-primary/5' : ''">
						<td class="font-semibold">
							<button class="underline" @click="pick(d.name)">{{ d.device_name }}</button>
							<div v-if="d.agent" class="text-xs text-muted-foreground">🖥 {{ __("Added on {0}", [d.agent_name || d.agent]) }}</div>
							<div v-if="!d.enabled" class="text-xs text-muted-foreground">⏸ {{ __("Stopped") }}</div>
							<div v-if="d.last_error" class="text-xs text-red-600">⚠ {{ d.last_error }}</div>
							<div v-if="Math.abs(d.clock_drift || 0) > 60" class="text-xs text-amber-700">⏰ {{ __("Device clock is off by {0} min", [Math.round((d.clock_drift || 0) / 60)]) }}</div>
						</td>
						<td>{{ d.branch }}</td>
						<td>{{ d.brand }}</td>
						<td dir="ltr" class="text-xs">{{ d.ip }}:{{ d.port }}</td>
						<td>
							{{ d.people }}
							<span v-if="d.unlinked" class="ms-1 rounded-full bg-amber-100 px-2 text-xs text-amber-800">{{ __("{0} not linked", [d.unlinked]) }}</span>
						</td>
						<td dir="ltr" class="text-xs">{{ String(d.last_sync || "—").slice(0, 16) }}</td>
						<td><button v-if="data.can_edit" class="text-xs underline" @click="editDevice(d)">{{ __("Edit") }}</button></td>
					</tr>
				</tbody>
			</table>
			<p v-if="!data.devices.length" class="text-sm text-muted-foreground">{{ __("No devices yet. Add the fingerprint device of each branch.") }}</p>

			<div v-if="form" class="mt-3 grid gap-2 rounded-lg border p-3 sm:grid-cols-3">
				<label class="text-xs">{{ __("Name") }}<input v-model="form.device_name" class="field" /></label>
				<label class="text-xs">{{ __("Branch") }}
					<select v-model="form.branch" class="field"><option v-for="b in branches" :key="b" :value="b">{{ b }}</option></select>
				</label>
				<label class="text-xs">{{ __("Brand") }}
					<select v-model="form.brand" class="field"><option>Hikvision</option><option>ZKTeco</option></select>
				</label>
				<template v-if="!form.agent">
					<label class="text-xs">IP<input v-model="form.ip" dir="ltr" class="field" placeholder="192.168.1.64" /></label>
					<label class="text-xs">{{ __("Port") }}<input v-model.number="form.port" dir="ltr" type="number" class="field" /></label>
					<label class="text-xs">{{ __("Device user") }}<input v-model="form.username" dir="ltr" class="field" /></label>
					<label class="text-xs">{{ __("Device password") }}<input v-model="form.password" dir="ltr" type="password" autocomplete="new-password" class="field" :placeholder="form.name ? __('(unchanged)') : ''" /></label>
				</template>
				<p v-else class="text-xs text-muted-foreground sm:col-span-3">{{ __("The IP and the password of this device are set in the attendance sync program on {0}.", [form.agent_name || form.agent]) }}</p>
				<label class="flex items-center gap-2 text-xs"><input v-model="form.enabled" type="checkbox" /> {{ __("Enabled") }}</label>
				<div class="flex gap-2 sm:col-span-3">
					<button class="rounded-lg bg-primary px-4 py-1.5 text-sm font-semibold text-primary-foreground" :disabled="busy" @click="saveDevice">{{ __("Save") }}</button>
					<button class="rounded-lg border px-4 py-1.5 text-sm" @click="form = null">{{ __("Cancel") }}</button>
				</div>
			</div>
		</div>

		<!-- The computers that pull -->
		<div class="rounded-xl border bg-card p-3 text-sm">
			<h3 class="mb-1 font-bold">{{ __("Attendance sync computers") }}</h3>
			<p class="mb-2 text-xs text-muted-foreground">{{ __("Install the attendance sync program on a computer in the branch (same network as the device) and sign in on it with your user.") }}
				<a class="underline" href="https://github.com/Mahmoudmagdy207/xpos/releases/download/attendance-latest/Attendance-Sync-Setup.exe">{{ __("Download") }}</a>
				· {{ __("Add the devices in the program itself (their password stays on that computer).") }}
			</p>
			<div v-for="a in data.agents" :key="a.name" class="flex items-center justify-between border-t py-1">
				<span>{{ a.agent_name }} <span class="text-xs text-muted-foreground" dir="ltr">· {{ String(a.last_seen || "").slice(0, 16) }} · v{{ a.version || "?" }}</span></span>
				<span v-if="data.can_edit" class="flex gap-3">
					<button class="text-xs underline" @click="toggleAgent(a)">{{ a.enabled ? __("Stop") : __("Allow") }}</button>
					<button class="text-xs text-red-600 underline" @click="removeAgent(a)">{{ __("Delete") }}</button>
				</span>
			</div>
			<p v-if="!data.agents.length" class="text-xs text-muted-foreground">{{ __("None yet.") }}</p>
		</div>

		<template v-if="device">
			<!-- People on the device → employees -->
			<div class="rounded-xl border bg-card p-3">
				<div class="mb-2 flex flex-wrap items-center justify-between gap-2">
					<h3 class="font-bold">{{ __("People on the device") }}</h3>
					<div v-if="data.can_edit" class="flex items-center gap-2 text-sm">
						<label class="cursor-pointer rounded-lg border px-3 py-1 font-semibold">
							⬆ {{ __("Upload a punches file (CSV)") }}
							<input type="file" accept=".csv,text/csv" class="hidden" @change="upload" />
						</label>
						<button class="rounded-lg border px-3 py-1" :disabled="busy" @click="retry">{{ __("Try again") }}</button>
					</div>
				</div>
				<table class="tbl w-full text-sm">
					<thead><tr><th>{{ __("Code") }}</th><th>{{ __("Name on the device") }}</th><th>{{ __("Punches") }}</th><th>{{ __("Last punch") }}</th><th>{{ __("Employee") }}</th></tr></thead>
					<tbody>
						<tr v-for="p in people" :key="p.name" :class="!p.employee ? 'bg-amber-50' : ''">
							<td dir="ltr" class="font-mono">{{ p.code }}</td>
							<td>{{ p.device_name }}</td>
							<td>
								{{ p.punches }}
								<button v-if="p.waiting" class="ms-1 rounded-full bg-amber-100 px-2 text-xs text-amber-800 underline" @click="showPunches(p.code)">{{ __("{0} waiting", [p.waiting]) }}</button>
							</td>
							<td dir="ltr" class="text-xs">{{ p.last }}</td>
							<td>
								<span v-if="!data.can_edit">{{ p.employee_name || "—" }}</span>
								<select v-else :value="p.employee || ''" class="field w-auto text-sm" @change="link(p, ($event.target as HTMLSelectElement).value)">
									<option value="">— {{ __("not linked") }} —</option>
									<option v-for="e in employees" :key="e.name" :value="e.name">{{ e.employee_name }}</option>
								</select>
							</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!people.length" class="text-sm text-muted-foreground">{{ __("Nobody yet: they show up after the first pull (or a file upload).") }}</p>
			</div>

			<!-- Punches -->
			<div class="rounded-xl border bg-card p-3">
				<div class="mb-2 flex flex-wrap items-center gap-2 text-sm">
					<h3 class="font-bold">{{ __("Punches") }}</h3>
					<select v-model="state" class="field w-auto text-sm" @change="loadPunches">
						<option value="">{{ __("All") }}</option>
						<option value="Waiting">{{ __("Waiting (code not linked)") }}</option>
						<option value="Problem">{{ __("Problem") }}</option>
						<option value="Recorded">{{ __("Recorded") }}</option>
						<option value="Repeated">{{ __("Repeated (not counted)") }}</option>
					</select>
					<span v-if="code" class="rounded-full bg-muted px-2 text-xs">{{ __("Code") }} {{ code }} <button @click="code = ''; loadPunches()">✕</button></span>
				</div>
				<table class="tbl w-full text-sm">
					<thead><tr><th>{{ __("Time") }}</th><th>{{ __("Code") }}</th><th>{{ __("Name on the device") }}</th><th>{{ __("State") }}</th><th>{{ __("Note") }}</th></tr></thead>
					<tbody>
						<tr v-for="(r, i) in punches" :key="i">
							<td dir="ltr" class="text-xs">{{ r.time }}</td>
							<td dir="ltr">{{ r.code }}</td>
							<td>{{ r.device_name }}</td>
							<td>{{ stateLabel(r.state) }}</td>
							<td class="text-xs text-red-700">{{ r.note }}</td>
						</tr>
					</tbody>
				</table>
			</div>
		</template>
		<p v-if="error" class="rounded bg-red-50 p-2 text-sm text-red-700">{{ error }}</p>
	</div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { call, showSuccess } from "@/services/api";
import { __ } from "@/lib/translate";

type Row = Record<string, any>;
const props = defineProps<{ branches: string[] }>();
const branches = ref<string[]>(props.branches);
const data = ref<{ devices: Row[]; agents: Row[]; can_edit?: boolean }>({ devices: [], agents: [] });
const device = ref("");
const people = ref<Row[]>([]);
const punches = ref<Row[]>([]);
const employees = ref<Row[]>([]);
const state = ref("");
const code = ref("");
const form = ref<Row | null>(null);
const busy = ref(false);
const error = ref("");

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
	await run(async () => {
		data.value = (await call("xpos.api.attendance_sync.overview")) || data.value;
		if (!branches.value.length) branches.value = [...new Set(data.value.devices.map((d) => d.branch))];
		if (!employees.value.length) employees.value = (await call<Row[]>("xpos.api.staff.get_employees", {})) || [];
		if (!device.value && data.value.devices.length) device.value = data.value.devices[0].name;
		if (device.value) await loadDevice();
	});
}

async function loadDevice() {
	people.value = (await call<Row[]>("xpos.api.attendance_sync.people", { device: device.value })) || [];
	await loadPunches();
}

async function loadPunches() {
	punches.value = (await call<Row[]>("xpos.api.attendance_sync.punches", { device: device.value, state: state.value || undefined, code: code.value || undefined })) || [];
}

function pick(name: string) {
	device.value = name;
	code.value = "";
	void run(loadDevice);
}

function newDevice() {
	form.value = { device_name: "", branch: branches.value[0] || "", brand: "Hikvision", ip: "", port: 80, username: "admin", password: "", enabled: true };
}

function editDevice(d: Row) {
	form.value = { ...d, password: "", enabled: !!d.enabled };
}

async function saveDevice() {
	if (!form.value) return;
	await run(async () => {
		const name = await call<string>("xpos.api.attendance_sync.save_device", { data: JSON.stringify({ ...form.value, enabled: form.value!.enabled ? 1 : 0 }) });
		form.value = null;
		device.value = name || device.value;
		showSuccess(__("Saved"));
		await load();
	});
}

async function toggleAgent(a: Row) {
	await run(async () => {
		await call("xpos.api.attendance_sync.set_agent", { agent: a.name, enabled: a.enabled ? 0 : 1 });
		await load();
	});
}

async function removeAgent(a: Row) {
	if (!confirm(__("Delete {0}? It stops pulling until it is paired again (the devices and punches stay).", [a.agent_name]))) return;
	await run(async () => {
		await call("xpos.api.attendance_sync.remove_agent", { agent: a.name });
		await load();
	});
}

async function link(p: Row, employee: string) {
	await run(async () => {
		const res = await call<{ recorded: number }>("xpos.api.attendance_sync.link", { person: p.name, employee: employee || "" });
		if (employee) showSuccess(__("Linked. {0} punches counted.", [res?.recorded || 0]));
		await loadDevice();
	});
}

function showPunches(c: string) {
	code.value = c;
	state.value = "";
	void run(loadPunches);
}

async function retry() {
	await run(async () => {
		const res = await call<{ recorded: number }>("xpos.api.attendance_sync.retry", { device: device.value });
		showSuccess(__("{0} punches counted.", [res?.recorded || 0]));
		await loadDevice();
	});
}

async function upload(ev: Event) {
	const input = ev.target as HTMLInputElement;
	const file = input.files?.[0];
	input.value = "";
	if (!file || !device.value) return;
	await run(async () => {
		const content = await file.text();
		const res = await call<{ rows: number; new: number; recorded: number }>("xpos.api.attendance_sync.upload_file", { device: device.value, content });
		showSuccess(__("{0} rows: {1} new, {2} counted.", [res?.rows || 0, res?.new || 0, res?.recorded || 0]));
		await load();
	});
}

const stateLabel = (s: string) =>
	({ Waiting: __("Waiting"), Recorded: __("Recorded"), Repeated: __("Repeated (not counted)"), Problem: __("Problem") })[s] || s;

onMounted(load);
</script>
