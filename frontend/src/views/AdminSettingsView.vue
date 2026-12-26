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
				<div v-for="j in jobs.rows" :key="j.name" class="card space-y-1">
					<div class="flex flex-wrap items-center gap-2">
						<b>🧩 {{ j.name }}</b>
						<span class="text-xs text-muted-foreground">· {{ j.users }} {{ __("users") }}</span>
						<span v-if="(j.branches || []).length" class="chip">🏪 {{ j.branches.join("، ") }}</span>
						<span v-if="j.menu_scope === 'branch'" class="chip">🍔 {{ __("Menu: own branch") }}</span>
						<div class="ms-auto flex gap-1">
							<button class="btn-ghost !py-1 text-xs" @click="editJob(j)">✏️ {{ __("Edit") }}</button>
							<button class="btn-ghost !py-1 text-xs" @click="copyJob(j)">⧉ {{ __("Copy") }}</button>
							<button class="btn-ghost !py-1 text-xs" @click="openActivity(j)">📜 {{ __("Activity") }}</button>
							<button v-if="!j.users" class="btn-ghost !py-1 text-xs text-red-600" @click="removeJob(j)">🗑</button>
						</div>
					</div>
					<div class="text-xs text-muted-foreground">
						<template v-for="a in jobs.areas" :key="a.key"><span v-if="j.areas[a.key] !== 'none'" class="me-2 inline-block">{{ j.areas[a.key] === "edit" ? "✏️" : "👁" }} {{ __(a.label) }}</span></template>
					</div>
					<div v-if="j.areas.order_return === 'edit' && j.returns?.hours" class="text-xs text-amber-700">↩ {{ __("Returns up to {0} hours back", [String(j.returns.hours)]) }}</div>
					<div v-if="j.areas.order_free === 'edit'" class="rounded-lg bg-violet-50 p-2 text-xs dark:bg-violet-950/40">
						<div class="mb-1 font-bold text-violet-800 dark:text-violet-200">🎁 {{ j.returns?.free_mode === "open" ? __("Free orders: open") : j.returns?.free_mode === "amount" ? __("Free amount left for each person") : __("Free orders left for each person") }}</div>
						<template v-if="j.returns?.free_mode !== 'open'">
							<div v-for="p in j.people || []" :key="p.user" class="flex flex-wrap items-center gap-2 py-0.5">
								<span class="min-w-32">{{ p.full_name }}</span>
								<b>{{ p.free_left }}</b>
								<input v-model.number="p.give" type="number" min="1" class="field w-20 !py-0.5" :placeholder="__('Add')" />
								<button class="btn-ghost !py-0.5 text-xs" :disabled="!p.give" @click="giveFree(p, j)">＋ {{ __("Give") }}</button>
							</div>
							<p v-if="!(j.people || []).length" class="text-muted-foreground">{{ __("No one has this job yet.") }}</p>
						</template>
					</div>
					<div v-if="Object.values(j.limits || {}).some((v) => Number(v) > 0)" class="text-xs text-amber-700">
						💰 <template v-for="l in jobs.limits" :key="l.key"><span v-if="j.limits[l.key]" class="me-2">{{ __(l.label) }}: {{ j.limits[l.key] }}</span></template>
					</div>
				</div>
				<div class="flex flex-wrap items-center gap-2">
					<button class="btn-primary !py-1.5 text-sm" @click="newJob()">＋ {{ __("New job") }}</button>
					<span class="text-xs text-muted-foreground">{{ __("or start from") }}</span>
					<button v-for="t in jobs.templates" :key="t.key" class="btn-ghost !py-1 text-xs" @click="newJob(t)">📋 {{ t.name }}</button>
				</div>

				<div v-if="job" class="card space-y-3">
					<label class="col">{{ __("Job name") }}<input v-model.trim="job.name" class="field" :placeholder="__('e.g. Accountant, Hall supervisor')" /></label>
					<div class="flex flex-wrap gap-1 text-xs">
						<span class="text-muted-foreground">{{ __("Set everything to") }}:</span>
						<button class="chip" @click="setAll('none')">{{ __("No") }}</button>
						<button class="chip" @click="setAll('view')">👁 {{ __("View") }}</button>
						<button class="chip" @click="setAll('edit')">✏️ {{ __("View and change") }}</button>
					</div>
					<table class="tbl">
						<thead><tr><th>{{ __("Part") }}</th><th class="text-center">{{ __("No") }}</th><th class="text-center">👁 {{ __("View") }}</th><th class="text-center">✏️ {{ __("View and change") }}</th></tr></thead>
						<tbody>
							<template v-for="sec in sections" :key="sec">
								<tr class="sec"><td colspan="4"><b>{{ __(sec) }}</b>
									<span class="ms-2 text-xs font-normal">
										<button class="underline" @click="setSection(sec, 'none')">{{ __("No") }}</button> ·
										<button class="underline" @click="setSection(sec, 'view')">{{ __("View") }}</button> ·
										<button class="underline" @click="setSection(sec, 'edit')">{{ __("Change") }}</button>
									</span>
								</td></tr>
								<tr v-for="a in jobs.areas.filter((x) => x.section === sec)" :key="a.key">
									<td class="ps-4">{{ __(a.label) }}</td>
									<td v-for="lv in ['none', 'view', 'edit']" :key="lv" class="text-center">
										<input v-if="a.levels.includes(lv)" v-model="job.areas[a.key]" type="radio" :name="`lv-${a.key}`" :value="lv" />
									</td>
								</tr>
							</template>
						</tbody>
					</table>
					<label v-if="job.areas.pos === 'edit' && jobs.pos_roles.length" class="col">{{ __("Cashier permissions") }}
						<select v-model="job.pos_role" class="field"><option v-for="r in jobs.pos_roles" :key="r" :value="r">{{ r }}</option></select>
					</label>
					<div class="space-y-1">
						<div class="text-sm font-bold">🏪 {{ __("Branches of this job") }}</div>
						<p class="text-xs text-muted-foreground">{{ __("Choose branches to make a job for those branches only (everyone in it works there). None = you choose the branches per user.") }}</p>
						<div class="flex flex-wrap gap-1">
							<button v-for="b in jobs.branches" :key="b" type="button" class="chip !text-sm" :class="job.branches.includes(b) ? 'ok' : ''" @click="toggleJobBranch(b)">{{ job.branches.includes(b) ? "✓ " : "" }}{{ b }}</button>
						</div>
					</div>
					<div class="space-y-1">
						<div class="text-sm font-bold">🍔 {{ __("Menu changes") }}</div>
						<label class="flex items-center gap-2 text-sm"><input v-model="job.menu_scope" type="radio" value="all" /> {{ __("On the whole menu (every branch)") }}</label>
						<label class="flex items-center gap-2 text-sm"><input v-model="job.menu_scope" type="radio" value="branch" /> {{ __("In their branches only: a price becomes the branch's price, turning an item off stops it in the branch, a new item shows in the branch only") }}</label>
					</div>
					<div v-if="job.areas.order_return === 'edit' || job.areas.order_free === 'edit'" class="space-y-2 rounded-xl border border-amber-300 p-3">
						<div class="text-sm font-bold">↩ {{ __("Returns and free orders") }}</div>
						<label v-if="job.areas.order_return === 'edit'" class="row">
							{{ __("Can return orders up to") }}
							<span class="flex items-center gap-1">
								<input v-model.number="job.returnValue" type="number" min="0" class="field w-24" :placeholder="__('Any time')" />
								<select v-model="job.returnUnit" class="field w-auto"><option value="hours">{{ __("hours back") }}</option><option value="days">{{ __("days back") }}</option></select>
							</span>
						</label>
						<p v-if="job.areas.order_return === 'edit'" class="text-xs text-muted-foreground">{{ __("Empty = any order, however old. An older order: the button tells them they can't.") }}</p>
						<div v-if="job.areas.order_free === 'edit'" class="space-y-1">
							<div class="text-sm">{{ __("Free orders") }}</div>
							<label class="flex items-center gap-2 text-sm"><input v-model="job.returns.free_mode" type="radio" value="count" /> {{ __("A number of orders I give each person (when it runs out I give more)") }}</label>
							<label class="flex items-center gap-2 text-sm"><input v-model="job.returns.free_mode" type="radio" value="amount" /> {{ __("An amount I give each person (when it runs out I give more)") }}</label>
							<label class="flex items-center gap-2 text-sm"><input v-model="job.returns.free_mode" type="radio" value="open" /> {{ __("Open (no limit)") }}</label>
						</div>
					</div>
					<div class="space-y-1">
						<div class="text-sm font-bold">💰 {{ __("Money limits") }}</div>
						<p class="text-xs text-muted-foreground">{{ __("Above a limit it isn't refused: it waits for your approval (Approvals tab). Empty = no limit.") }}</p>
						<label v-for="l in jobs.limits" :key="l.key" class="row">{{ __(l.label) }}<input v-model.number="job.limits[l.key]" type="number" min="0" class="field w-32" :placeholder="__('No limit')" /></label>
					</div>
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

				<div v-if="activity" class="fixed inset-0 z-20 flex items-center justify-center bg-black/40 p-4" @click.self="activity = null">
					<div class="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-card p-4">
						<div class="mb-2 flex items-center gap-2">
							<b>📜 {{ activity.job }}</b>
							<select v-model.number="activity.days" class="field ms-auto w-auto" @change="loadActivity">
								<option :value="1">{{ __("Today") }}</option>
								<option :value="7">{{ __("7 days") }}</option>
								<option :value="30">{{ __("30 days") }}</option>
							</select>
							<button @click="activity = null">✕</button>
						</div>
						<table class="tbl">
							<thead><tr><th>{{ __("When") }}</th><th>{{ __("Who") }}</th><th>{{ __("What") }}</th><th>{{ __("Amount") }}</th></tr></thead>
							<tbody>
								<tr v-for="a in activity.rows" :key="a.doctype + a.name" :class="a.cancelled ? 'opacity-50 line-through' : ''">
									<td class="text-xs" dir="ltr">{{ a.when }}</td>
									<td>{{ a.who }}</td>
									<td>{{ a.what }} <a class="text-xs text-muted-foreground underline" :href="`/desk/${slug(a.doctype)}/${encodeURIComponent(a.name)}`" target="_top">{{ a.name }}</a></td>
									<td>{{ a.amount != null ? Math.round(a.amount).toLocaleString("en-US") : "" }}</td>
								</tr>
							</tbody>
						</table>
						<p v-if="!activity.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
					</div>
				</div>
			</section>

			<!-- Owner's approvals -->
			<section v-if="tab === 'approvals'" class="mx-auto max-w-3xl space-y-3">
				<div class="flex flex-wrap gap-1 rounded-xl bg-muted p-1 text-sm">
					<button v-for="st in ['Pending', 'Approved', 'Rejected', 'All']" :key="st" class="rounded-lg px-3 py-1" :class="apprStatus === st ? 'bg-card font-bold text-primary shadow' : 'text-muted-foreground'" @click="apprStatus = st; load()">
						{{ __(APPR_LABEL[st]) }}
					</button>
				</div>
				<div v-for="a in approvals" :key="a.name" class="card space-y-1">
					<div class="flex flex-wrap items-center gap-2">
						<b>{{ __(a.kind) }}</b>
						<span class="chip" :class="a.status === 'Approved' ? 'ok' : a.status === 'Rejected' ? 'bad' : 'warn'">{{ __(APPR_LABEL[a.status]) }}</span>
						<b class="ms-auto">{{ Math.round(a.amount).toLocaleString("en-US") }}</b>
					</div>
					<div class="text-sm">{{ a.details }}</div>
					<div class="text-xs text-muted-foreground">👤 {{ a.requested_by_name }} · 🏪 {{ a.branch || "—" }} · <span dir="ltr">{{ a.creation }}</span></div>
					<div v-if="a.result" class="text-xs text-green-700">✓ {{ a.result }}</div>
					<div v-if="a.reason" class="text-xs text-red-700">✕ {{ a.reason }}</div>
					<div v-if="a.status === 'Pending'" class="flex gap-2 pt-1">
						<button class="btn-primary !py-1.5 text-sm" :disabled="busy" @click="decide(a, 1)">✓ {{ __("Approve") }}</button>
						<button class="btn-ghost text-red-600" :disabled="busy" @click="decide(a, 0)">✕ {{ __("Refuse") }}</button>
					</div>
				</div>
				<p v-if="!approvals.length" class="text-sm text-muted-foreground">{{ __("Nothing to approve.") }}</p>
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
				<p v-if="form.kind === 'job' && (data.job_branches?.[form.job] || []).length" class="text-xs text-muted-foreground">
					🏪 {{ __("This job is for") }}: <b>{{ (data.job_branches?.[form.job] || []).join("، ") }}</b>
				</p>
				<div v-if="form.kind !== 'owner' && !(form.kind === 'job' && (data.job_branches?.[form.job] || []).length)" class="col">{{ form.kind === "manager" || form.kind === "job" ? __("Branches (none = every branch)") : __("Branch") }}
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
	{ id: "approvals", label: "Approvals", icon: "✅" },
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
const data = ref<{ users: Row[]; branches: string[]; pos_roles: string[]; jobs: string[]; job_branches?: Record<string, string[]> }>({
	users: [],
	branches: [],
	pos_roles: [],
	jobs: [],
});
const jobs = ref<{ rows: Row[]; areas: Row[]; powers: Row[]; limits: Row[]; templates: Row[]; pos_roles: string[]; branches: string[] }>({
	branches: [],
	rows: [],
	areas: [],
	powers: [],
	limits: [],
	templates: [],
	pos_roles: [],
});
const job = ref<Row | null>(null);
const sections = computed(() => [...new Set(jobs.value.areas.map((a) => a.section as string))]);
const activity = ref<{ job: string; days: number; rows: Row[] } | null>(null);
const approvals = ref<Row[]>([]);
const apprStatus = ref("Pending");
const APPR_LABEL: Record<string, string> = { Pending: "Waiting", Approved: "Approved", Rejected: "Refused", All: "All" };
const slug = (doctype: string) => doctype.toLowerCase().replace(/ /g, "-");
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
		if (tab.value === "approvals")
			approvals.value = ((await call<Row>("xpos.xpos_restaurant.approvals.get_approvals", { status: apprStatus.value })) || {}).rows || [];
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

function blankLevels(): Record<string, string> {
	const areas: Record<string, string> = {};
	for (const a of jobs.value.areas) areas[a.key] = "none";
	return areas;
}
function blankLimits(src?: Row): Record<string, number | null> {
	const out: Record<string, number | null> = {};
	for (const l of jobs.value.limits) out[l.key] = src && Number(src[l.key]) > 0 ? Number(src[l.key]) : null;
	return out;
}
function newJob(template?: Row) {
	const defaultRole = jobs.value.pos_roles.includes("Cashier") ? "Cashier" : jobs.value.pos_roles[0] || "";
	job.value = {
		old_name: "",
		name: template ? template.name : "",
		areas: { ...blankLevels(), ...(template?.areas || {}) },
		powers: [],
		limits: blankLimits(template?.limits),
		pos_role: defaultRole,
		branches: [],
		menu_scope: "all",
		returns: { hours: 0, free_mode: "count" },
		returnUnit: "hours",
		returnValue: null,
	};
}
function toggleJobBranch(b: string) {
	const l: string[] = job.value!.branches;
	job.value!.branches = l.includes(b) ? l.filter((x) => x !== b) : [...l, b];
}
function editJob(j: Row) {
	job.value = {
		old_name: j.name,
		name: j.name,
		areas: { ...blankLevels(), ...j.areas },
		powers: [...j.powers],
		limits: blankLimits(j.limits),
		pos_role: j.pos_role || jobs.value.pos_roles[0] || "",
		branches: [...(j.branches || [])],
		menu_scope: j.menu_scope || "all",
		returns: { hours: Number(j.returns?.hours) || 0, free_mode: j.returns?.free_mode || "count" },
		...returnPeriod(Number(j.returns?.hours) || 0),
	};
}
/** Hours shown as days when they make whole days. */
function returnPeriod(hours: number) {
	if (!hours) return { returnUnit: "hours", returnValue: null };
	return hours % 24 === 0 ? { returnUnit: "days", returnValue: hours / 24 } : { returnUnit: "hours", returnValue: hours };
}
async function giveFree(person: Row, j: Row) {
	const amount = Number(person.give) || 0;
	if (!amount) return;
	try {
		const res = await call<{ free_left: number }>("xpos.api.order_returns.give_free", { user: person.user, amount });
		person.free_left = res.free_left;
		person.give = null;
		okMsg.value = `✓ ${person.full_name}: ${j.returns?.free_mode === "amount" ? __("free amount left {0}", [String(res.free_left)]) : __("free orders left {0}", [String(res.free_left)])}`;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}
function copyJob(j: Row) {
	editJob(j);
	job.value!.old_name = "";
	job.value!.name = `${j.name} ${__("copy")}`;
}
function setAll(level: string) {
	for (const a of jobs.value.areas) job.value!.areas[a.key] = a.levels.includes(level) ? level : level === "edit" && a.levels.includes("view") ? "view" : "none";
}
function setSection(sec: string, level: string) {
	for (const a of jobs.value.areas.filter((x) => x.section === sec))
		job.value!.areas[a.key] = a.levels.includes(level) ? level : level === "edit" && a.levels.includes("view") ? "view" : "none";
}
async function openActivity(j: Row) {
	activity.value = { job: j.name, days: 7, rows: [] };
	await loadActivity();
}
async function loadActivity() {
	if (!activity.value) return;
	try {
		activity.value.rows = (await call<Row[]>("xpos.api.settings_simple.get_job_activity", { job: activity.value.job, days: activity.value.days })) || [];
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}
async function decide(a: Row, approve: number) {
	let reason = "";
	if (!approve) {
		reason = prompt(__("Why? (the person who asked will see it)")) || "";
	} else if (!confirm(__("Approve and save it now?"))) return;
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		const r = await call<Row>("xpos.xpos_restaurant.approvals.decide", { name: a.name, approve, reason });
		okMsg.value = approve ? `✓ ${__("Approved")} (${r?.result || ""})` : `✕ ${__("Refused")}`;
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}
async function saveJob() {
	if (!job.value) return;
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		const v = Number(job.value.returnValue) || 0;
		job.value.returns = { ...(job.value.returns || {}), hours: job.value.returnUnit === "days" ? v * 24 : v };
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
.chip.ok { background: rgb(220 252 231); color: rgb(22 101 52); }
.chip.warn { background: rgb(254 243 199); color: rgb(146 64 14); }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; background: hsl(var(--card)); }
.tbl th { text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); padding: 8px; border-bottom: 1px solid hsl(var(--border)); }
.tbl td { padding: 6px 8px; border-bottom: 1px solid hsl(var(--border)); }
.tbl tr.sec td { background: hsl(var(--muted)); }
.row { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 14px; }
</style>
