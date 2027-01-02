<template>
	<div class="staff-screen flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground">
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
			<nav class="order-last flex w-full gap-1 overflow-x-auto rounded-xl bg-muted p-1 text-sm lg:order-none lg:w-auto">
				<button v-for="t in shownTabs" :key="t.id" class="shrink-0 whitespace-nowrap rounded-lg px-3 py-1.5 font-semibold" :class="tab === t.id ? 'bg-card shadow text-primary' : 'text-muted-foreground'" @click="tab = t.id; load()">
					{{ __(t.label) }}<span v-if="t.id === 'overtime' && pendingCount" class="ms-1 rounded-full bg-destructive px-1.5 text-[11px] text-white">{{ pendingCount }}</span><span v-if="t.id === 'requests' && reqPending" class="ms-1 rounded-full bg-destructive px-1.5 text-[11px] text-white">{{ reqPending }}</span>
				</button>
			</nav>
			<button v-if="tab !== 'employee_month'" class="rounded-lg border px-3 py-1.5 text-sm font-semibold" :disabled="pdfBusy" :title="__('Save this page as a PDF file')" @click="savePdf">
				{{ pdfBusy ? "…" : "⬇ PDF" }}
			</button>
		</header>

		<main ref="mainEl" class="flex-1 overflow-auto p-2 sm:p-4">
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
				<div v-if="mealSettings.is_owner" class="flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3 text-sm">
					<b>⏰ {{ __("Late and absence") }}</b>
					<label class="flex items-center gap-1"><input v-model="mealSettings.late_deduct" type="checkbox" :true-value="1" :false-value="0" @change="saveRules" /> {{ __("Take late minutes off the salary") }}</label>
					<label v-if="mealSettings.late_deduct" class="flex items-center gap-1">{{ __("Grace (minutes)") }}<input v-model.number="mealSettings.late_grace_minutes" type="number" min="0" class="field w-20" @change="saveRules" /></label>
					<label v-if="mealSettings.late_deduct" class="flex items-center gap-1">{{ __("A late minute costs (minutes of pay)") }}<input v-model.number="mealSettings.late_factor" type="number" min="0" step="0.5" class="field w-20" @change="saveRules" /></label>
					<span class="w-full" />
					<label class="flex items-center gap-1"><input v-model="mealSettings.absence_pay_allowed" type="checkbox" :true-value="1" :false-value="0" @change="saveRules" /> {{ __("Pay the allowed days off") }}</label>
					<label class="flex items-center gap-1"><input v-model="mealSettings.absence_deduct_over" type="checkbox" :true-value="1" :false-value="0" @change="saveRules" /> {{ __("Deduct days off above the allowed") }}</label>
					<template v-if="mealSettings.absence_deduct_over">
						<select v-model="mealSettings.absence_deduct_kind" class="field w-auto" @change="saveRules">
							<option value="Day wage">{{ __("A day's wage") }}</option>
							<option value="Fixed amount">{{ __("A fixed amount") }}</option>
						</select>
						<input v-if="mealSettings.absence_deduct_kind === 'Fixed amount'" v-model.number="mealSettings.absence_amount" type="number" min="0" class="field w-24" @change="saveRules" />
					</template>
					<span class="w-full text-xs text-muted-foreground">{{ __("Absences always show in the employee's month; these choose what they do to the salary.") }}</span>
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
					<label v-if="canPay" class="col">{{ __("Hourly rate") }}<input v-model.number="edit.xpos_hourly_rate" type="number" min="0" class="field" /></label>
					<label class="col">{{ __("Attendance PIN") }}<input v-model.trim="edit.pin" inputmode="numeric" dir="ltr" :placeholder="edit.name ? __('Leave empty to keep') : ''" class="field" /></label>
					<label class="col">{{ __("Fingerprint ID") }}<input v-model.trim="edit.attendance_device_id" dir="ltr" class="field" /></label>
					<label class="col">{{ __("Daily meal") }}
						<select v-model="edit.xpos_meal_item" class="field">
							<option :value="null">{{ __("No meal") }}</option>
							<option v-for="it in mealItems" :key="it.name" :value="it.name">{{ it.item_name }}</option>
						</select>
					</label>
					<label v-if="edit.xpos_meal_item" class="col">{{ __("Meal qty") }}<input v-model.number="edit.xpos_meal_qty" type="number" min="1" class="field" /></label>
					<!-- Always this meal (e.g. does not eat chicken), not the branch's meal of the day. -->
					<label v-if="edit.xpos_meal_item" class="flex items-center gap-2 text-sm"><input v-model="edit.xpos_meal_fixed" type="checkbox" :true-value="1" :false-value="0" /> {{ __("Always this meal") }}</label>
					<label class="col">{{ __("Day length (hours)") }}<input v-model.number="edit.xpos_shift_hours" type="number" min="0" step="0.5" class="field" :placeholder="__('The shift\'s length')" /></label>
					<label class="col">{{ __("Days off allowed a month") }}<input v-model.number="edit.xpos_allowed_absence" type="number" min="0" class="field" /></label>
					<label class="col flex-row items-center gap-2"><input v-model="edit.xpos_count_early" type="checkbox" :true-value="1" :false-value="0" /> {{ __("Count arriving early") }}</label>
					<label class="col flex-row items-center gap-2 sm:col-span-2" :title="__('Wrong or repeated punches in between don\'t matter; two shifts the same day count as one.')"><input v-model="edit.xpos_first_last" type="checkbox" :true-value="1" :false-value="0" /> {{ __("Count from the first punch to the last") }}</label>
					<div class="col sm:col-span-3">
						{{ __("Weekly days off") }}
						<div class="flex flex-wrap gap-2 pt-1">
							<label v-for="w in WEEKDAYS" :key="w" class="flex items-center gap-1 rounded-lg border px-2 py-1 text-xs">
								<input type="checkbox" :checked="String(edit.xpos_weekly_off || '').split(',').includes(w)" @change="toggleOff(w)" /> {{ __(w) }}
							</label>
						</div>
					</div>
					<div class="flex gap-2 sm:col-span-3">
						<button class="btn-primary" :disabled="busy" @click="saveEmployee">{{ __("Save") }}</button>
						<button class="btn-ghost" @click="edit = null">{{ __("Cancel") }}</button>
					</div>
					<!-- The employee's own user: login code, password / 4-digit PIN, job (permissions). -->
					<div v-if="edit.name" class="col space-y-2 rounded-xl border border-dashed p-3 sm:col-span-3" data-testid="employee-login">
						<div class="flex items-center gap-2">
							<b>🔐 {{ __("Sign-in to the system") }}</b>
							<button v-if="!login" class="btn-ghost text-xs" @click="loadLogin(edit.name)">{{ __("Show") }}</button>
							<span v-if="login?.user" class="chip" :class="login.enabled ? 'ok' : 'bad'">{{ login.enabled ? __("Active") : __("Closed") }} · {{ login.user }}</span>
						</div>
						<template v-if="login">
							<p class="text-xs text-muted-foreground">{{ __("Suspending the employee closes this user everywhere (a cashier with an open shift finishes it first).") }}</p>
							<label v-if="!login.user" class="row">{{ __("Link an existing user") }}
								<select v-model="loginForm.user" class="field w-56">
									<option value="">— {{ __("Make a new user") }} —</option>
									<option v-for="u in login.free_users" :key="u.user" :value="u.user">{{ u.full_name }} ({{ u.user }})</option>
								</select>
							</label>
							<label class="row">{{ __("Login code") }}<input v-model.trim="loginForm.code" dir="ltr" class="field w-40" placeholder="1023" /></label>
							<label class="row">{{ __("Password") }}<input v-model="loginForm.password" type="password" autocomplete="new-password" dir="ltr" class="field w-40" :placeholder="login.user || loginForm.user ? __('Leave empty to keep it') : ''" /></label>
							<label class="row">{{ __("Cashier PIN (4 digits, optional)") }}<input v-model="loginForm.pin" type="password" inputmode="numeric" maxlength="4" autocomplete="new-password" dir="ltr" class="field w-28" :placeholder="login.has_pin ? '••••' : ''" /></label>
							<label class="row">{{ __("Job (what they may do)") }}
								<select v-model="loginForm.job" class="field w-56">
									<option value="">—</option>
									<option v-for="j in login.jobs" :key="j" :value="j">{{ j }}</option>
								</select>
							</label>
							<label class="flex items-center gap-2 text-sm"><input v-model="loginForm.cashier" type="checkbox" :true-value="1" :false-value="0" /> {{ __("Works on the branch's cashier computers") }}</label>
							<div class="flex gap-2">
								<button class="btn-primary" :disabled="busy || !loginForm.code" @click="saveLogin(edit.name)">💾 {{ __("Save the sign-in") }}</button>
								<button v-if="login.user" class="btn-ghost text-xs" :disabled="busy" @click="unlinkLogin(edit.name)">{{ __("Unlink the user") }}</button>
							</div>
						</template>
					</div>
				</div>
				<datalist id="branches"><option v-for="b in branches" :key="b" :value="b" /></datalist>
				<table class="tbl">
					<thead><tr><th>{{ __("Name") }}</th><th>{{ __("Branch") }}</th><th v-if="canPay">{{ __("Hourly rate") }}</th><th>{{ __("PIN") }}</th><th>{{ __("Daily meal") }}</th><th>{{ __("Status") }}</th><th /></tr></thead>
					<tbody>
						<tr v-for="e in employees" :key="e.name">
							<td><b>{{ e.employee_name }}</b><div class="text-xs text-muted-foreground" dir="ltr">{{ e.cell_number }}</div></td>
							<td>{{ e.branch || "—" }}</td>
							<td v-if="canPay">{{ money(e.xpos_hourly_rate) }}</td>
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
				<div v-if="missing.length" class="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm">
					<b>⚠ {{ __("{0} shifts of the last days have no clock-out (or in): complete them", [missing.length]) }}</b>
					<div class="mt-1 flex flex-wrap gap-2">
						<button v-for="(m, i) in missing" :key="i" class="rounded-lg border border-amber-300 bg-white px-2 py-0.5 text-xs" @click="openEmployee(m.employee)">
							{{ m.employee_name }} · {{ m.day.slice(5) }}
						</button>
					</div>
				</div>
				<div v-if="newCodes" class="rounded-xl border border-sky-300 bg-sky-50 p-3 text-sm">
					🖐 {{ __("{0} new codes on the fingerprint devices are not linked to an employee", [newCodes]) }}
					<button class="ms-2 underline" @click="tab = 'fingerprint'">{{ __("Link them") }}</button>
				</div>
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
				<div class="flex flex-wrap items-center gap-2 text-sm print:hidden">
					<button class="rounded-lg border px-3 py-1 font-semibold" :class="otView === 'Pending' ? 'bg-primary text-primary-foreground' : ''" @click="otView = 'Pending'; load()">{{ __("Waiting") }}</button>
					<button class="rounded-lg border px-3 py-1 font-semibold" :class="otView === 'Decided' ? 'bg-primary text-primary-foreground' : ''" @click="otView = 'Decided'; load()">{{ __("Decided") }}</button>
					<div class="flex-1" />
					<template v-if="otView === 'Decided'">
						<input v-model="otMonth" type="month" class="field w-auto" />
						<button v-if="isOwnerUser" class="rounded-lg border px-3 py-1" :disabled="busy" :title="__('Counts the month\'s overtime again from the punches: the time stayed beyond the shift\'s hours (coming late takes from it). Changed ones wait for approval again.')" @click="recountOt">🔄 {{ __("Count the month again") }}</button>
					</template>
				</div>
				<div v-if="otView === 'Decided'" class="space-y-2">
					<p v-if="!decidedOt.length" class="rounded-lg bg-muted p-3 text-sm">{{ __("Nothing decided in this month.") }}</p>
					<div v-for="o in decidedOt" :key="o.name" class="card flex flex-wrap items-center gap-3">
						<div class="min-w-[180px] flex-1">
							<b>{{ o.employee_name }}</b>
							<div class="text-sm text-muted-foreground">{{ o.attendance_date }} · {{ o.shift_type }}</div>
							<div class="text-sm">{{ __("Stayed extra") }}: <b>{{ fmtMinutes(o.minutes) }}</b> · {{ __("Counted") }}: <b>{{ fmtMinutes(o.approved_minutes) }}</b> × {{ o.multiplier }}</div>
						</div>
						<span class="rounded-full px-2 py-0.5 text-xs font-semibold" :class="o.status === 'Approved' ? 'bg-emerald-100 text-emerald-800' : 'bg-red-100 text-red-700'">{{ o.status === "Approved" ? __("Approved") : __("Rejected") }}</span>
						<button v-if="canDo('overtime_approve', true)" class="btn-ghost print:hidden" :disabled="busy" @click="decide(o, 'Pending')">↩ {{ __("Send back to waiting") }}</button>
					</div>
				</div>
				<template v-else>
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
					<template v-if="canDo('overtime_approve', true)">
						<button class="btn-primary" :disabled="busy" @click="decide(o, 'Approved')">✓ {{ __("Approve") }}</button>
						<button class="btn-danger" :disabled="busy" @click="decide(o, 'Rejected')">✕ {{ __("Reject") }}</button>
					</template>
				</div>
				</template>
			</section>

			<!-- Advances, deductions, bonuses and leave -->
			<section v-if="tab === 'requests'" class="mx-auto max-w-5xl space-y-3">
				<div class="card grid gap-2 sm:grid-cols-6">
					<label class="col sm:col-span-2">{{ __("Employee") }}
						<select v-model="newReq.employee" class="field">
							<option value="">—</option>
							<option v-for="e in balances" :key="e.name" :value="e.name">{{ e.employee_name }}</option>
						</select>
					</label>
					<label class="col">{{ __("Kind") }}
						<select v-model="newReq.kind" class="field">
							<option v-for="k in KINDS" :key="k.id" :value="k.id">{{ k.icon }} {{ __(k.label) }}</option>
						</select>
					</label>
					<label v-if="newReq.kind === 'Paid leave'" class="col">{{ __("Days") }}<input v-model.number="newReq.days" type="number" min="0.5" step="0.5" class="field" /></label>
					<label v-else class="col">{{ __("Amount") }}<input v-model.number="newReq.amount" type="number" min="0" class="field" /></label>
					<label class="col">{{ __("Date") }}<input v-model="newReq.date" type="date" class="field" /></label>
					<label class="col">{{ __("Reason") }}<input v-model.trim="newReq.reason" class="field" /></label>
					<div class="flex items-center gap-2 sm:col-span-6">
						<button class="btn-primary" :disabled="busy || !newReq.employee" @click="addRequest">{{ __("Save") }}</button>
						<span class="text-xs text-muted-foreground">{{ isOwner ? __("You are the owner: it is approved straight away.") : __("Advances, deductions and bonuses wait for the owner's approval. Leave is recorded straight away.") }}</span>
					</div>
				</div>

				<table class="tbl">
					<thead><tr><th>{{ __("Employee") }}</th><th>{{ __("Kind") }}</th><th>{{ __("Amount") }}</th><th>{{ __("Date") }}</th><th>{{ __("Reason") }}</th><th>{{ __("Status") }}</th><th></th></tr></thead>
					<tbody>
						<tr v-for="r in requests" :key="r.name">
							<td><b>{{ r.employee_name }}</b> <span class="text-xs text-muted-foreground">{{ r.branch }}</span></td>
							<td>{{ kindOf(r.kind).icon }} {{ __(kindOf(r.kind).label) }}</td>
							<td>{{ r.kind === "Paid leave" ? `${r.days} ${__("days")}` : money(r.amount) }}</td>
							<td>{{ r.date }}</td>
							<td class="text-xs">
								{{ r.reason }}
								<div v-if="r.xpos_paid_cash" class="mt-0.5 text-[11px] text-muted-foreground">
									💵 {{ __("Paid from the drawer") }} ({{ r.xpos_pos_profile }}) · {{ __("by") }} {{ r.requested_by_name }} · {{ __("approved by") }} {{ r.decided_by_name }}<span v-if="r.xpos_offline"> · 📴 {{ __("Without internet") }}</span>
								</div>
							</td>
							<td>
								<span class="rounded-full px-2 py-0.5 text-xs font-semibold" :class="r.status === 'Approved' ? 'bg-green-100 text-green-800' : r.status === 'Rejected' ? 'bg-red-100 text-red-800' : 'bg-amber-100 text-amber-800'">{{ __(r.status) }}</span>
							</td>
							<td class="whitespace-nowrap">
								<template v-if="isOwner && r.status === 'Pending'">
									<button class="btn-primary !px-2 !py-1 text-xs" :disabled="busy" @click="decideRequest(r, 'Approved')">✓ {{ __("Approve") }}</button>
									<button class="btn-ghost !px-2 !py-1 text-xs" :disabled="busy" @click="decideRequest(r, 'Rejected')">✕ {{ __("Reject") }}</button>
								</template>
								<button v-else-if="isOwner && r.kind === 'Paid leave' && r.status === 'Approved'" class="btn-ghost !px-2 !py-1 text-xs" :disabled="busy" @click="decideRequest(r, 'Rejected')">✕ {{ __("Cancel") }}</button>
							</td>
						</tr>
					</tbody>
				</table>

				<div class="card">
					<b class="text-sm">🌴 {{ __("Leave balance this year") }}</b>
					<table class="tbl mt-2">
						<thead><tr><th>{{ __("Employee") }}</th><th>{{ __("Allowed") }}</th><th>{{ __("Taken") }}</th><th>{{ __("Left") }}</th></tr></thead>
						<tbody>
							<tr v-for="b in balances" :key="b.name"><td>{{ b.employee_name }}</td><td>{{ b.allowed }}</td><td>{{ b.used }}</td><td class="font-bold" :class="b.left <= 0 ? 'text-red-600' : 'text-green-700'">{{ b.left }}</td></tr>
						</tbody>
					</table>
				</div>
			</section>

			<!-- Every punch of the day with the phone's photo -->
			<section v-if="tab === 'punches'" class="mx-auto max-w-6xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<input v-model="day" type="date" class="field w-44" @change="load" />
					<span class="text-sm text-muted-foreground">{{ shownPunches.length }} {{ __("punches") }}</span>
					<label class="flex items-center gap-1 text-sm"><input v-model="allPunches" type="checkbox" /> {{ __("Show the punches without a photo too") }}</label>
				</div>
				<div class="grid gap-3" style="grid-template-columns: repeat(auto-fill, minmax(170px, 1fr))">
					<div v-for="p in shownPunches" :key="p.name" class="overflow-hidden rounded-xl border bg-card">
						<a v-if="p.photo" :href="mediaUrl(p.photo)" target="_blank">
							<img :src="mediaUrl(p.photo)" class="aspect-square w-full object-cover" loading="lazy" alt="" />
						</a>
						<div v-else class="flex aspect-square w-full items-center justify-center bg-muted text-3xl">👤</div>
						<div class="space-y-0.5 p-2 text-sm">
							<b class="block truncate">{{ p.employee_name }}</b>
							<div class="flex items-center justify-between gap-1">
								<span class="rounded-full px-2 py-0.5 text-xs font-semibold" :class="punchClass(p)">{{ punchLabel(p) }}</span>
								<span dir="ltr" class="text-xs font-bold">{{ String(p.time).slice(11, 16) }}</span>
							</div>
							<div class="truncate text-[11px] text-muted-foreground">
								<span v-if="p.branch">🏪 {{ p.branch }}</span>
								<span> · {{ sourceLabel(p.source) }}</span>
								<span v-if="String(p.source).includes('offline')"> · 📴 {{ __("offline") }}</span>
							</div>
						</div>
					</div>
				</div>
				<p v-if="!shownPunches.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Reports -->
			<section v-if="tab === 'reports'" class="mx-auto max-w-5xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<select v-model="report" class="field w-auto" @change="loadReport">
						<option value="attendance">{{ __("Attendance and lateness") }}</option>
						<option value="cost">{{ __("Salaries against sales") }}</option>
						<option value="statement">{{ __("Employee statement") }}</option>
						<option value="meals">{{ __("Staff meals by branch") }}</option>
						<option value="meal_grid">{{ __("Staff meals: each employee by day") }}</option>
					</select>
					<template v-if="report === 'meal_grid'">
						<input v-model="gridStart" type="date" class="field w-40" @change="loadReport" />
						<select v-model.number="gridDays" class="field w-auto" @change="loadReport">
							<option :value="7">{{ __("A week") }}</option>
							<option :value="31">{{ __("A month") }}</option>
						</select>
					</template>
					<input v-else-if="report !== 'statement'" v-model="month" type="month" class="field w-44" @change="loadReport" />
					<template v-else>
						<select v-model="stEmployee" class="field w-auto" @change="loadReport">
							<option value="">— {{ __("Employee") }} —</option>
							<option v-for="e in balances" :key="e.name" :value="e.name">{{ e.employee_name }}</option>
						</select>
						<input v-model.number="stYear" type="number" class="field w-24" @change="loadReport" />
					</template>
				</div>

				<table v-if="report === 'attendance'" class="tbl">
					<thead><tr><th>{{ __("Name") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Days") }}</th><th>{{ __("Hours") }}</th><th>{{ __("Times late") }}</th><th>{{ __("Minutes late") }}</th><th>{{ __("Paid leave") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in repRows" :key="r.name"><td><b>{{ r.employee_name }}</b></td><td>{{ r.branch }}</td><td>{{ r.days }}</td><td>{{ r.hours }}</td><td :class="r.late_times ? 'font-bold text-red-600' : ''">{{ r.late_times }}</td><td>{{ r.late_minutes }}</td><td>{{ r.leave_days || "" }}</td></tr>
					</tbody>
				</table>

				<table v-if="report === 'cost'" class="tbl">
					<thead><tr><th>{{ __("Branch") }}</th><th>{{ __("Salaries") }}</th><th>{{ __("Sales") }}</th><th>{{ __("Salaries % of sales") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in repRows" :key="r.branch"><td><b>{{ r.branch }}</b></td><td>{{ money(r.salaries) }}</td><td>{{ money(r.sales) }}</td><td class="font-bold">{{ r.percent == null ? "—" : `${r.percent}%` }}</td></tr>
					</tbody>
				</table>

				<template v-if="report === 'statement' && statement">
					<div class="card text-sm">
						<b>{{ statement.employee.employee_name }}</b> · {{ statement.employee.branch }} ·
						🌴 {{ __("Leave left") }}: <b>{{ statement.leave.left }}</b> / {{ statement.leave.allowed }}
					</div>
					<table class="tbl">
						<thead><tr><th>{{ __("Date") }}</th><th>{{ __("Kind") }}</th><th>{{ __("Amount") }}</th><th>{{ __("Details") }}</th><th>{{ __("Status") }}</th></tr></thead>
						<tbody>
							<tr v-for="(l, i) in statement.lines" :key="i">
								<td>{{ l.date }}</td>
								<td>{{ l.kind === "Salary" ? "💰 " + __("Salary") : l.kind === "Meal" ? "🍽️ " + __("Meal") : `${kindOf(l.kind).icon} ${__(kindOf(l.kind).label)}` }}</td>
								<td>{{ l.kind === "Paid leave" ? `${l.days} ${__("days")}` : l.amount ? money(l.amount) : "" }}</td>
								<td class="text-xs">{{ l.detail }}</td>
								<td class="text-xs">{{ l.status ? __(l.status) : "" }}</td>
							</tr>
						</tbody>
					</table>
				</template>

				<table v-if="report === 'meals'" class="tbl">
					<thead><tr><th>{{ __("Branch") }}</th><th>{{ __("Given") }}</th><th>{{ __("Skipped") }}</th><th>{{ __("Expired") }}</th><th>{{ __("Waiting") }}</th><th>{{ __("Cost") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in repRows" :key="r.branch"><td><b>{{ r.branch || "—" }}</b></td><td>{{ r.Given }}</td><td>{{ r.Skipped }}</td><td>{{ r.Expired }}</td><td>{{ r.Waiting }}</td><td>{{ money(r.cost) }}</td></tr>
					</tbody>
				</table>
				<div v-if="report === 'meal_grid' && grid" class="overflow-x-auto">
					<table class="tbl text-xs">
						<thead>
							<tr>
								<th>{{ __("Employee") }}</th>
								<th v-for="d in grid.dates" :key="d" dir="ltr">{{ d.slice(5) }}</th>
								<th>{{ __("Total") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="r in grid.rows" :key="r.employee">
								<td><b>{{ r.employee_name }}</b></td>
								<td v-for="d in grid.dates" :key="d">
									<template v-if="r.days[d]">
										<div>{{ ({ Menu: "📋", Inside: "🍳", Outside: "🛍️" } as Record<string, string>)[r.days[d].source] || "" }} {{ r.days[d].item }}</div>
										<div class="text-muted-foreground">{{ money(r.days[d].cost) }} <span v-if="r.days[d].missing" class="text-red-600" :title="__('Handed over with nothing in stock: record its purchase.')">⚠</span></div>
									</template>
								</td>
								<td><b>{{ money(r.total) }}</b></td>
							</tr>
							<tr>
								<td><b>{{ __("Total") }}</b></td>
								<td v-for="d in grid.dates" :key="d"><b>{{ money(grid.per_day[d] || 0) }}</b></td>
								<td><b>{{ money(grid.total) }}</b></td>
							</tr>
						</tbody>
					</table>
				</div>
				<p v-if="report !== 'statement' && report !== 'meal_grid' && !repRows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
				<p v-if="report === 'meal_grid' && grid && !grid.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Month & payroll -->
			<section v-if="tab === 'month_sheet'" class="mx-auto overflow-x-auto">
				<MonthSheet :branch="branch" />
			</section>

			<section v-if="tab === 'employee_month'" class="mx-auto max-w-6xl">
				<EmployeeMonth :branch="branch" />
			</section>

			<section v-if="tab === 'fingerprint'" class="mx-auto max-w-6xl">
				<FingerprintPanel :branches="branchList" />
			</section>

			<section v-if="tab === 'month'" class="mx-auto max-w-5xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<input v-model="month" type="month" class="field w-44" @change="load" />
					<span v-if="payroll?.status === 'Approved'" class="rounded-full bg-green-100 px-3 py-1 text-sm font-semibold text-green-800">{{ __("Approved") }}</span>
					<span v-else-if="payroll?.status === 'Prepared'" class="rounded-full bg-amber-100 px-3 py-1 text-sm font-semibold text-amber-800">
						{{ isOwner ? __("Prepared by the manager — waiting for your approval") : __("Sent to the owner for approval") }}
					</span>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Name") }}</th><th>{{ __("Hours") }}</th><th>{{ __("Staff overtime") }}</th><th>{{ __("Hourly rate") }}</th><th>{{ __("Paid leave") }}</th><th>{{ __("Bonus") }}</th><th>{{ __("Gross") }}</th><th>{{ __("Deductions") }}</th><th>{{ __("Advances") }}</th><th>{{ __("Net") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in monthRows" :key="r.employee">
							<td><b>{{ r.employee_name }}</b></td>
							<td>{{ r.hours }}</td>
							<td>{{ r.overtime_hours }}</td>
							<td>{{ money(r.rate) }}</td>
							<td>{{ r.leave_days || "" }}</td>
							<td>{{ r.bonus ? money(r.bonus) : "" }}</td>
							<td>{{ money(r.gross) }}</td>
							<td>{{ r.deductions ? money(r.deductions) : "" }}</td>
							<td><input v-model.number="advances[r.employee]" type="number" min="0" class="field w-24" :disabled="payroll?.status === 'Approved'" /></td>
							<td class="font-bold">{{ money(r.gross - (r.deductions || 0) - (advances[r.employee] || 0)) }}</td>
						</tr>
					</tbody>
					<tfoot v-if="monthRows.length">
						<tr class="font-bold"><td colspan="6">{{ __("Staff total") }}</td><td>{{ money(sum('gross')) }}</td><td>{{ money(sum('deductions')) }}</td><td>{{ money(totalAdvances) }}</td><td>{{ money(sum('gross') - sum('deductions') - totalAdvances) }}</td></tr>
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
import { computed, onMounted, reactive, ref, watch } from "vue";
import { ArrowLeft, Users } from "lucide-vue-next";
import { call, showSuccess } from "@/services/api";
import { formatWithGivenSymbol } from "@/composables/useCurrency";
import { mediaUrl, type PunchStatus } from "@/services/electronBridge";
import { usePosStore } from "@/stores/posStore";
import { __ } from "@/lib/translate";
import { canDo, loadJobAccess } from "@/composables/useJobAccess";
import FingerprintPanel from "@/components/staff/FingerprintPanel.vue";
import MonthSheet from "@/components/staff/MonthSheet.vue";
import { downloadPdf } from "@/services/pdfExport";
import EmployeeMonth from "@/components/staff/EmployeeMonth.vue";

type Row = Record<string, any>;
const posStore = usePosStore();
const tabs = [
	{ id: "today", label: "Today" },
	{ id: "punches", label: "Punches with photos" },
	{ id: "overtime", label: "Staff overtime" },
	{ id: "requests", label: "Advances & leave" },
	{ id: "month", label: "Month & salaries" },
	{ id: "people", label: "Employees" },
	{ id: "reports", label: "Reports" },
	{ id: "employee_month", label: "Employee month" },
	{ id: "month_sheet", label: "Monthly sheet" },
	{ id: "fingerprint", label: "Fingerprint" },
];
// Tabs a job (made by the owner) doesn't include are hidden; the server checks again.
const TAB_PART: Record<string, string | string[]> = { today: "attendance", punches: "attendance", overtime: "attendance", requests: ["requests", "requests_approve"], month: "payroll", people: "staff_info", reports: "staff_reports", fingerprint: "fingerprint", employee_month: "attendance", month_sheet: "attendance" };
const shownTabs = computed(() => tabs.filter((t) => canDo(TAB_PART[t.id]) && (t.id !== "month" || canDo("salaries"))));
// Salaries and hourly rates only for who may see them (Jobs: "See salaries").
const canPay = computed(() => canDo("salaries"));
const allPunches = ref(false);
const shownPunches = computed(() => (allPunches.value ? punches.value : punches.value.filter((p) => p.photo)));
const sourceLabel = (src: string) => {
	const s = String(src || "");
	if (s.startsWith("Fingerprint")) return "🖐 " + __("Fingerprint device");
	if (s === "Manual") return "✍ " + __("By hand");
	if (/cashier|till|pos/i.test(s)) return "🧾 " + __("Cashier");
	return "📱 " + __("Phone");
};
const missing = ref<Row[]>([]);
const newCodes = ref(0);
function openEmployee(emp: string) {
	sessionStorage.setItem("xpos_open_employee", emp);
	tab.value = "employee_month";
}

const tab = ref("today");
const mainEl = ref<HTMLElement | null>(null);
const pdfBusy = ref(false);
async function savePdf() {
	const part = mainEl.value?.querySelector<HTMLElement>(":scope > section");
	if (!part) return;
	pdfBusy.value = true;
	try {
		const label = __(tabs.find((t) => t.id === tab.value)?.label || "Staff");
		const stamp = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
		await downloadPdf(part, [label, branch.value, stamp].filter(Boolean).join(" - "));
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		pdfBusy.value = false;
	}
}
const error = ref("");
const busy = ref(false);
const employees = ref<Row[]>([]);
const edit = ref<Row | null>(null);
// The employee's sign-in (their own user).
const login = ref<Row | null>(null);
const loginForm = ref<{ user: string; code: string; password: string; pin: string; job: string; cashier: number }>({ user: "", code: "", password: "", pin: "", job: "", cashier: 1 });
watch(
	() => edit.value?.name,
	() => {
		login.value = null;
	},
);
async function loadLogin(employee: string) {
	try {
		const r = await call<Row>("xpos.xpos_restaurant.staff_login.get_login", { employee });
		login.value = r || null;
		loginForm.value = { user: "", code: String(r?.code || ""), password: "", pin: "", job: String(r?.job || ""), cashier: r?.user ? (r.cashier ? 1 : 0) : 1 };
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}
async function saveLogin(employee: string) {
	busy.value = true;
	error.value = "";
	try {
		const r = await call<Row>("xpos.xpos_restaurant.staff_login.save_login", { employee, ...loginForm.value });
		login.value = r || null;
		loginForm.value.password = "";
		loginForm.value.pin = "";
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}
async function unlinkLogin(employee: string) {
	busy.value = true;
	try {
		login.value = (await call<Row>("xpos.xpos_restaurant.staff_login.unlink_login", { employee })) || null;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}
const day = ref(new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10));
const dayRows = ref<Row[]>([]);
const overtime = ref<Row[]>([]);
const pendingCount = ref(0);
const otView = ref<"Pending" | "Decided">("Pending");
const otMonth = ref(new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 7));
const decidedAll = ref<Row[]>([]);
const decidedOt = computed(() => decidedAll.value.filter((o) => String(o.attendance_date || "").startsWith(otMonth.value)));
const isOwnerUser = ref(false);
async function recountOt() {
	if (!confirm(__("Count the overtime of {0} again from the punches?", [otMonth.value]))) return;
	busy.value = true;
	await run(async () => {
		const r = await call<{ changed: Row[] }>("xpos.api.staff_attendance.recount_overtime", { month: otMonth.value });
		const n = r?.changed?.length || 0;
		showSuccess(n ? __("{0} overtime changed: they wait for approval.", [n]) : __("Counted again: nothing changed."));
		await load();
	});
	busy.value = false;
}
const month = ref(new Date().toISOString().slice(0, 7));
const monthRows = ref<Row[]>([]);
const payroll = ref<Row | null>(null);
const isOwner = ref(false);
const requests = ref<Row[]>([]);
const balances = ref<Row[]>([]);
const reqPending = computed(() => requests.value.filter((r) => r.status === "Pending").length);
const KINDS = [
	{ id: "Advance", label: "Advance", icon: "💵" },
	{ id: "Deduction", label: "Deduction", icon: "➖" },
	{ id: "Bonus", label: "Bonus", icon: "🎁" },
	{ id: "Paid leave", label: "Paid leave", icon: "🌴" },
];
const punches = ref<Row[]>([]);
function punchLabel(p: Row) {
	if (p.kind === "leave") return __("Stepped out");
	if (p.kind === "back") return __("Back from permission");
	return p.log_type === "IN" ? __("In") : __("Out");
}
function punchClass(p: Row) {
	if (p.kind === "leave" || p.kind === "back") return "bg-amber-100 text-amber-800";
	return p.log_type === "IN" ? "bg-green-100 text-green-800" : "bg-blue-100 text-blue-800";
}
const report = ref("attendance");
const repRows = ref<Row[]>([]);
const statement = ref<Row | null>(null);
const stEmployee = ref("");
const stYear = ref(new Date().getFullYear());

// Staff meals, each employee by day (a week or a month from a date).
const gridStart = ref((() => {
	const d = new Date();
	d.setDate(d.getDate() - ((d.getDay() + 1) % 7)); // from Saturday
	return d.toISOString().slice(0, 10);
})());
const gridDays = ref(7);
const grid = ref<{ dates: string[]; rows: { employee: string; employee_name: string; days: Record<string, { item: string; source: string; status: string; cost: number; missing: number }>; total: number }[]; per_day: Record<string, number>; total: number } | null>(null);

async function loadReport() {
	await run(async () => {
		if (!balances.value.length) balances.value = (await call<Row[]>("xpos.api.staff.get_leave_balances", { branch: branch.value })) || [];
		if (report.value === "statement") {
			statement.value = stEmployee.value ? await call<Row>("xpos.api.staff.report_statement", { employee: stEmployee.value, year: stYear.value }) : null;
			return;
		}
		if (report.value === "meal_grid") {
			grid.value = (await call<typeof grid.value>("xpos.api.meal_plan.report_grid", { start: gridStart.value, days: gridDays.value, branch: branch.value })) || null;
			return;
		}
		const method = { attendance: "report_attendance", cost: "report_cost", meals: "report_meals" }[report.value] as string;
		repRows.value = (await call<Row[]>(`xpos.api.staff.${method}`, { month: month.value, branch: branch.value })) || [];
	});
}
const kindOf = (k: string) => KINDS.find((x) => x.id === k) || { icon: "", label: k };
const newReq = reactive({ employee: "", kind: "Advance", amount: 0, days: 1, date: new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10), reason: "" });

async function addRequest() {
	busy.value = true;
	await run(async () => {
		const r = await call<{ status: string }>("xpos.api.staff.add_request", { ...newReq });
		showSuccess(r.status === "Pending" ? __("Sent to the owner for approval") : __("Saved"));
		newReq.amount = 0;
		newReq.reason = "";
		await load();
	});
	busy.value = false;
}

async function decideRequest(r: Row, status: string) {
	busy.value = true;
	await run(async () => {
		await call("xpos.api.staff.decide_request", { name: r.name, status });
		await load();
	});
	busy.value = false;
}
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
const mealSettings = ref<{ meal_expiry_enabled: number; meal_expiry_time: string; salary_cost_split?: string; is_owner?: boolean; [k: string]: any }>({
	meal_expiry_enabled: 0,
	meal_expiry_time: "07:00",
	salary_cost_split: "Home branch",
	is_owner: false,
});
const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const WEEKDAYS = ["Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];
function toggleOff(w: string) {
	if (!edit.value) return;
	const set = new Set(String(edit.value.xpos_weekly_off || "").split(",").filter(Boolean));
	if (set.has(w)) set.delete(w);
	else set.add(w);
	edit.value.xpos_weekly_off = [...set].join(",");
}
async function saveRules() {
	const m = mealSettings.value as Record<string, any>;
	await run(async () => {
		const rules = {
			late_deduct: m.late_deduct,
			late_grace_minutes: m.late_grace_minutes,
			late_factor: m.late_factor,
			absence_pay_allowed: m.absence_pay_allowed,
			absence_deduct_over: m.absence_deduct_over,
			absence_deduct_kind: m.absence_deduct_kind,
			absence_amount: m.absence_amount,
		};
		mealSettings.value = (await call("xpos.api.staff.save_settings", { meal_expiry_enabled: m.meal_expiry_enabled, meal_expiry_time: m.meal_expiry_time, rules: JSON.stringify(rules) })) || mealSettings.value;
		showSuccess(__("Saved"));
	});
}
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
		if (tab.value === "today") {
			missing.value = (await call<Row[]>("xpos.api.staff_attendance.missing_recent", { branch: branch.value }).catch(() => [])) || [];
			newCodes.value = canDo("fingerprint") ? Number((await call<number>("xpos.api.attendance_sync.new_codes").catch(() => 0)) || 0) : 0;
		}
		const ot = await call<Row[]>("xpos.api.staff.get_overtime", { status: "Pending", branch: branch.value });
		overtime.value = ot || [];
		pendingCount.value = overtime.value.length;
		if (tab.value === "overtime" && otView.value === "Decided") {
			decidedAll.value = (await call<Row[]>("xpos.api.staff.get_overtime", { status: "Decided", branch: branch.value })) || [];
			isOwnerUser.value = !!(await call<{ ok: boolean }>("xpos.api.test_mode.may_start").catch(() => null))?.ok;
		}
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
			for (const k of Object.keys(advances)) delete advances[k];
			for (const r of monthRows.value) advances[r.employee] = Number(r.advances) || 0;
		}
		const rq = await call<{ rows: Row[]; is_owner: boolean }>("xpos.api.staff.get_requests", { branch: branch.value });
		requests.value = rq?.rows || [];
		isOwner.value = !!rq?.is_owner;
		if (tab.value === "reports") await loadReport();
		if (tab.value === "punches") {
			punches.value = (await call<Row[]>("xpos.api.staff.get_punches", { date: day.value, branch: branch.value })) || [];
		}
		if (tab.value === "requests") {
			balances.value = (await call<Row[]>("xpos.api.staff.get_leave_balances", { branch: branch.value })) || [];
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
	await loadJobAccess();
	if (!shownTabs.value.some((t) => t.id === tab.value) && shownTabs.value[0]) tab.value = shownTabs.value[0].id;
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
.col { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.tbl { width: 100%; border-collapse: collapse; background: hsl(var(--card)); border-radius: 12px; overflow: hidden; font-size: 14px; }
button:disabled { opacity: .5; }
</style>

<style>
/* Phones: wide tables scroll sideways inside their box, and small buttons are easy to press. */
@media (max-width: 767px) {
	.staff-screen table:not(.grid-tbl) {
		display: block;
		max-width: 100%;
		overflow-x: auto;
		white-space: nowrap;
		-webkit-overflow-scrolling: touch;
	}
	.staff-screen main button,
	.staff-screen main select,
	.staff-screen main input:not([type="checkbox"]):not([type="radio"]) {
		min-height: 38px;
	}
	.staff-screen main table button {
		min-height: 34px;
		padding-inline: 6px;
	}
	.staff-screen header {
		padding: 6px 8px;
	}
}
</style>
