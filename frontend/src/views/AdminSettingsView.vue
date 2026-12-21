<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">⚙️ {{ __("Settings") }}</div>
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

			<!-- Users -->
			<section v-if="tab === 'users'" class="mx-auto max-w-5xl space-y-3">
				<div class="flex items-center gap-2">
					<input v-model.trim="search" class="field w-56" :placeholder="__('Search')" />
					<button class="btn-primary ms-auto !py-1.5 text-sm" @click="newUser">＋ {{ __("New user") }}</button>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Name") }}</th><th>{{ __("Job") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Last active") }}</th><th></th></tr></thead>
					<tbody>
						<tr v-for="u in shownUsers" :key="u.user" :class="u.enabled ? '' : 'opacity-50'">
							<td><b>{{ u.full_name }}</b><div class="text-xs text-muted-foreground" dir="ltr">{{ u.user }}</div></td>
							<td><span class="chip">{{ KIND_ICON[u.kind] }} {{ u.kind === "job" ? u.job : __(KIND_LABEL[u.kind]) }}</span> <span v-if="u.pos_role && u.kind === 'cashier'" class="text-xs text-muted-foreground">{{ u.pos_role }}</span></td>
							<td class="text-xs">{{ u.branches.length ? u.branches.join("، ") : u.kind === "owner" ? __("Every branch") : u.kind === "manager" || u.kind === "job" ? __("Every branch") : "—" }}</td>
							<td dir="ltr" class="text-xs">{{ u.last_active || "—" }}</td>
							<td class="text-end">
								<span v-if="!u.enabled" class="chip bad">{{ __("Stopped") }}</span>
								<button class="btn-ghost !py-1 text-xs" @click="editUser(u)">✏️ {{ __("Edit") }}</button>
							</td>
						</tr>
					</tbody>
				</table>
			</section>

			<!-- Jobs the owner makes -->
			<section v-if="tab === 'jobs'" class="mx-auto max-w-4xl space-y-3">
				<p class="text-sm text-muted-foreground">{{ __("Make a job of your own (accountant, supervisor…): choose what it sees and changes. Then give it to a user from Users, with their branches.") }}</p>
				<div v-for="j in jobs.rows" :key="j.name" class="card flex flex-wrap items-center gap-2">
					<b>🧩 {{ j.name }}</b>
					<span class="text-xs text-muted-foreground">· {{ j.users }} {{ __("users") }}</span>
					<span class="w-full text-xs text-muted-foreground">
						<template v-for="a in jobs.areas" :key="a.key"><span v-if="j.areas[a.key] !== 'none'" class="me-2">{{ j.areas[a.key] === "edit" ? "✏️" : "👁" }} {{ __(a.label) }}</span></template>
					</span>
					<div class="ms-auto flex gap-1">
						<button class="btn-ghost !py-1 text-xs" @click="editJob(j)">✏️ {{ __("Edit") }}</button>
						<button v-if="!j.users" class="btn-ghost !py-1 text-xs text-red-600" @click="removeJob(j)">🗑</button>
					</div>
				</div>
				<button class="btn-primary !py-1.5 text-sm" @click="newJob">＋ {{ __("New job") }}</button>

				<div v-if="job" class="card space-y-3">
					<label class="col">{{ __("Job name") }}<input v-model.trim="job.name" class="field" :placeholder="__('e.g. Accountant, Hall supervisor')" /></label>
					<table class="tbl">
						<thead><tr><th>{{ __("Part") }}</th><th class="text-center">{{ __("No") }}</th><th class="text-center">👁 {{ __("View") }}</th><th class="text-center">✏️ {{ __("View and change") }}</th></tr></thead>
						<tbody>
							<tr v-for="a in jobs.areas" :key="a.key">
								<td>{{ __(a.label) }}</td>
								<td v-for="lv in ['none', 'view', 'edit']" :key="lv" class="text-center">
									<input v-if="a.levels.includes(lv)" v-model="job.areas[a.key]" type="radio" :name="`lv-${a.key}`" :value="lv" />
								</td>
							</tr>
						</tbody>
					</table>
					<label v-if="job.areas.pos === 'edit' && jobs.pos_roles.length" class="col">{{ __("Cashier permissions") }}
						<select v-model="job.pos_role" class="field"><option v-for="r in jobs.pos_roles" :key="r" :value="r">{{ r }}</option></select>
					</label>
					<div>
						<div class="mb-1 text-sm text-muted-foreground">{{ __("Extra powers (a branch manager doesn't have them)") }}</div>
						<label v-for="p in jobs.powers" :key="p.key" class="flex items-center gap-2 text-sm">
							<input v-model="job.powers" type="checkbox" :value="p.key" /> {{ __(p.label) }}
						</label>
					</div>
					<p class="text-xs text-muted-foreground">{{ __("Users, branches, devices and the other settings stay with the owner.") }}</p>
					<div class="flex gap-2">
						<button class="btn-primary" :disabled="busy || !job.name" @click="saveJob">{{ __("Save") }}</button>
						<button class="btn-ghost" @click="job = null">{{ __("Cancel") }}</button>
					</div>
				</div>
			</section>

			<!-- Cashier permissions -->
			<section v-if="tab === 'roles'" class="mx-auto max-w-5xl space-y-3">
				<p class="text-sm text-muted-foreground">{{ __("What each cashier profile may do. Changes apply to the cashiers within a minute.") }}</p>
				<div class="grid gap-3" style="grid-template-columns: repeat(auto-fill, minmax(300px, 1fr))">
					<div v-for="r in roles" :key="r.name" class="card space-y-1">
						<b>{{ r.name }}</b> <span class="text-xs text-muted-foreground">· {{ r.users }} {{ __("users") }}</span>
						<label v-for="p in r.permissions" :key="p.permission" class="flex cursor-pointer items-center gap-2 rounded-lg px-1 py-0.5 text-sm hover:bg-muted">
							<input type="checkbox" :checked="!!p.enabled" :disabled="busy" @change="togglePerm(r, p)" />
							{{ __(p.label) }}
						</label>
					</div>
				</div>
			</section>

			<!-- Other settings (set once) -->
			<section v-if="tab === 'more'" class="mx-auto grid max-w-4xl gap-3 sm:grid-cols-2">
				<a v-for="l in MORE" :key="l.url" :href="l.url" target="_top" class="card flex items-center gap-3 hover:bg-muted">
					<span class="text-2xl">{{ l.icon }}</span>
					<div><b>{{ __(l.label) }}</b><div class="text-xs text-muted-foreground">{{ __(l.help) }}</div></div>
				</a>
			</section>
		</main>

		<!-- One user -->
		<div v-if="form" class="fixed inset-0 z-20 flex items-center justify-center bg-black/40 p-4" @click.self="form = null">
			<div class="max-h-[90vh] w-full max-w-md space-y-2 overflow-y-auto rounded-2xl bg-card p-4">
				<div class="flex items-center"><b>{{ form.isNew ? __("New user") : form.full_name }}</b><button class="ms-auto" @click="form = null">✕</button></div>
				<label class="col">{{ __("Name") }}<input v-model.trim="form.full_name" class="field" /></label>
				<label class="col">{{ __("Email (the sign-in name)") }}<input v-model.trim="form.user" class="field" dir="ltr" :disabled="!form.isNew" /></label>
				<label class="col">{{ __("Phone") }}<input v-model.trim="form.phone" class="field" dir="ltr" /></label>
				<div class="col">{{ __("Job") }}
					<div class="grid grid-cols-2 gap-1">
						<button
							v-for="k in KINDS"
							:key="k"
							type="button"
							class="rounded-lg border px-2 py-2 text-sm"
							:class="form.kind === k ? 'border-primary bg-primary/10 font-bold text-primary' : 'border-border'"
							@click="form.kind = k"
						>
							{{ KIND_ICON[k] }} {{ __(KIND_LABEL[k]) }}
						</button>
					</div>
					<span class="text-[11px]">{{ __(KIND_HELP[form.kind]) }}</span>
				</div>
				<label v-if="form.kind === 'job'" class="col">{{ __("Which job") }}
					<select v-model="form.job" class="field">
						<option v-for="j in data.jobs" :key="j" :value="j">🧩 {{ j }}</option>
					</select>
					<span v-if="!data.jobs.length" class="text-[11px]">{{ __("Make a job first from the Jobs tab.") }}</span>
				</label>
				<div v-if="form.kind !== 'owner'" class="col">{{ form.kind === "manager" || form.kind === "job" ? __("Branches (none = every branch)") : __("Branch") }}
					<div class="flex flex-wrap gap-1">
						<label v-for="b in data.branches" :key="b" class="flex cursor-pointer items-center gap-1 rounded-full border px-3 py-1 text-sm" :class="form.branches.includes(b) ? 'border-primary bg-primary/10 text-primary' : 'border-border'">
							<input v-model="form.branches" type="checkbox" :value="b" class="hidden" />{{ form.branches.includes(b) ? "✓ " : "" }}{{ b }}
						</label>
					</div>
				</div>
				<label v-if="form.kind === 'cashier' && data.pos_roles.length" class="col">{{ __("Cashier permissions") }}
					<select v-model="form.pos_role" class="field">
						<option v-for="r in data.pos_roles" :key="r" :value="r">{{ r }}</option>
					</select>
				</label>
				<label class="col">{{ form.isNew ? __("Password") : __("New password (leave empty to keep it)") }}
					<input v-model="form.password" type="password" autocomplete="new-password" class="field" dir="ltr" />
				</label>
				<label v-if="!form.isNew" class="flex items-center gap-2 text-sm"><input v-model="form.enabled" type="checkbox" /> {{ __("Can sign in") }}</label>
				<button class="btn-primary w-full" :disabled="busy || !form.full_name || !form.user" @click="saveUser">{{ __("Save") }}</button>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
// Settings: users (job and branch), cashier permissions, and links to the full forms for the rest.
import { computed, onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";

type Row = Record<string, any>;
const TABS = [
	{ id: "users", label: "Users", icon: "👥" },
	{ id: "jobs", label: "Jobs", icon: "🧩" },
	{ id: "roles", label: "Cashier permissions", icon: "🔐" },
	{ id: "more", label: "More settings", icon: "🧩" },
];
const KINDS = ["owner", "manager", "cashier", "kitchen", "job"];
const KIND_LABEL: Record<string, string> = { owner: "Owner", manager: "Branch manager", cashier: "Cashier", kitchen: "Kitchen", job: "A job I made" };
const KIND_ICON: Record<string, string> = { owner: "👑", manager: "🧑‍💼", cashier: "🧾", kitchen: "🍳", job: "🧩" };
const KIND_HELP: Record<string, string> = {
	owner: "Sees and changes everything in every branch.",
	manager: "Runs their branch: stock, staff, expenses, reports. Can't change the menu or users.",
	cashier: "Sells on the tills of their branch.",
	kitchen: "Sees the kitchen screen of their branch only.",
	job: "Sees and changes only what you chose for the job (Jobs tab).",
};
const MORE = [
	{ icon: "🧾", label: "Cashier settings", help: "Tills: payment methods, receipt, tables, order types", url: "/desk/xpos-screen/other-settings/tills" },
	{ icon: "🍳", label: "Kitchen Stations", help: "Grill, fryer, drinks...", url: "/desk/xpos-screen/other-settings/kitchen" },
	{ icon: "🪑", label: "Restaurant Tables", help: "Tables and floors of each branch", url: "/desk/xpos-screen/other-settings/tables" },
	{ icon: "💬", label: "WhatsApp Settings", help: "Online orders by WhatsApp", url: "/desk/xpos-screen/other-settings/whatsapp" },
];
const params = new URLSearchParams(location.search);
const tab = ref(TABS.some((t) => t.id === params.get("tab")) ? String(params.get("tab")) : "users");
const data = ref<{ users: Row[]; branches: string[]; pos_roles: string[]; jobs: string[] }>({ users: [], branches: [], pos_roles: [], jobs: [] });
const jobs = ref<{ rows: Row[]; areas: Row[]; powers: Row[]; pos_roles: string[] }>({ rows: [], areas: [], powers: [], pos_roles: [] });
const job = ref<Row | null>(null);
const roles = ref<Row[]>([]);
const search = ref("");
const form = ref<Row | null>(null);
const busy = ref(false);
const error = ref("");
const okMsg = ref("");

const shownUsers = computed(() => {
	const q = search.value.toLowerCase();
	return data.value.users.filter((u) => !q || String(u.full_name).toLowerCase().includes(q) || String(u.user).toLowerCase().includes(q));
});

function setTab(t: string) {
	tab.value = t;
	error.value = "";
	okMsg.value = "";
	void load();
}
function newUser() {
	form.value = { isNew: true, full_name: "", user: "", phone: "", kind: "cashier", job: data.value.jobs[0] || "", branches: [], pos_role: data.value.pos_roles.includes("Cashier") ? "Cashier" : data.value.pos_roles[0] || "", password: "", enabled: true };
}
function editUser(u: Row) {
	form.value = { isNew: false, ...u, job: u.job || data.value.jobs[0] || "", branches: [...u.branches], password: "", enabled: !!u.enabled };
}

async function load() {
	error.value = "";
	try {
		if (tab.value === "users") data.value = (await call<typeof data.value>("xpos.api.settings_simple.get_users")) || data.value;
		if (tab.value === "jobs") jobs.value = (await call<typeof jobs.value>("xpos.api.settings_simple.get_jobs")) || jobs.value;
		if (tab.value === "roles") roles.value = (await call<Row[]>("xpos.api.settings_simple.get_cashier_roles")) || [];
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

async function saveUser() {
	if (!form.value) return;
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		const f = form.value;
		await call("xpos.api.settings_simple.save_user", {
			data: JSON.stringify({
				user: f.isNew ? null : f.user,
				email: f.user,
				full_name: f.full_name,
				phone: f.phone,
				kind: f.kind,
				job: f.kind === "job" ? f.job : null,
				branches: f.kind === "owner" ? [] : f.branches,
				pos_role: f.pos_role,
				password: f.password || null,
				enabled: f.enabled ? 1 : 0,
			}),
		});
		okMsg.value = `✓ ${__("Saved")}: ${f.full_name}`;
		form.value = null;
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

function newJob() {
	const areas: Record<string, string> = {};
	for (const a of jobs.value.areas) areas[a.key] = "none";
	job.value = { old_name: "", name: "", areas, powers: [], pos_role: jobs.value.pos_roles.includes("Cashier") ? "Cashier" : jobs.value.pos_roles[0] || "" };
}
function editJob(j: Row) {
	job.value = { old_name: j.name, name: j.name, areas: { ...j.areas }, powers: [...j.powers], pos_role: j.pos_role || jobs.value.pos_roles[0] || "" };
}
async function saveJob() {
	if (!job.value) return;
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		await call("xpos.api.settings_simple.save_job", { data: JSON.stringify(job.value) });
		okMsg.value = `✓ ${__("Saved")}: ${job.value.name}`;
		job.value = null;
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}
async function removeJob(j: Row) {
	if (!confirm(__("Delete the job {0}?", [j.name]))) return;
	try {
		await call("xpos.api.settings_simple.delete_job", { name: j.name });
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

async function togglePerm(r: Row, p: Row) {
	busy.value = true;
	try {
		await call("xpos.api.settings_simple.set_cashier_permission", { role: r.name, permission: p.permission, enabled: p.enabled ? 0 : 1 });
		p.enabled = p.enabled ? 0 : 1;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}

onMounted(load);
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 10px; background: hsl(var(--background)); padding: 7px 10px; font-size: 14px; color: hsl(var(--foreground)); }
.col { display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: hsl(var(--muted-foreground)); }
.btn-primary { border-radius: 12px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 9px 18px; font-weight: 700; font-size: 15px; }
.btn-primary:disabled { opacity: 0.45; }
.btn-ghost { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; font-size: 13px; background: hsl(var(--card)); }
.card { border: 1px solid hsl(var(--border)); border-radius: 14px; background: hsl(var(--card)); padding: 12px 14px; }
.chip { border-radius: 999px; padding: 1px 8px; font-size: 12px; white-space: nowrap; background: hsl(var(--muted)); }
.chip.bad { background: rgb(254 226 226); color: rgb(153 27 27); }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; background: hsl(var(--card)); }
.tbl th { text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); padding: 8px; border-bottom: 1px solid hsl(var(--border)); }
.tbl td { padding: 6px 8px; border-bottom: 1px solid hsl(var(--border)); }
</style>
