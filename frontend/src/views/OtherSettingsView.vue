<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">⚙️ {{ __("Other settings") }}</div>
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

			<!-- Cashier settings -->
			<section v-if="tab === 'tills'" class="mx-auto max-w-2xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<select v-model="tillName" class="field w-auto" @change="loadTill">
						<option v-for="t in tills.rows" :key="t.name" :value="t.name">🧾 {{ t.name }}{{ t.branch ? ` — ${t.branch}` : "" }}</option>
					</select>
					<span v-if="!tills.can_edit" class="text-xs text-muted-foreground">👁 {{ __("Only the owner changes these settings.") }}</span>
				</div>
				<template v-if="till">
					<div class="card grid grid-cols-2 gap-1 text-sm text-muted-foreground">
						<div>🏪 {{ __("Branch") }}: <b class="text-foreground">{{ till.branch || "—" }}</b></div>
						<div>📦 {{ __("Store") }}: <b class="text-foreground">{{ till.warehouse }}</b></div>
						<div>🏷 {{ __("Price list") }}: <b class="text-foreground">{{ till.price_list }}</b></div>
						<div>👤 {{ __("Cashiers") }}: <b class="text-foreground">{{ till.users }}</b></div>
					</div>

					<fieldset :disabled="!till.can_edit" class="space-y-3">
						<div class="card space-y-2">
							<b>💳 {{ __("Ways to pay") }}</b>
							<label v-for="m in till.modes" :key="m" class="row">
								<span class="flex items-center gap-2"><input type="checkbox" :checked="hasMode(m)" @change="toggleMode(m)" /> {{ m }}</span>
								<label v-if="hasMode(m)" class="flex items-center gap-1 text-xs text-muted-foreground">
									<input type="radio" name="defmode" :checked="defaultMode === m" @change="setDefaultMode(m)" /> {{ __("Default") }}
								</label>
							</label>
							<div v-if="till.can_edit" class="flex flex-wrap gap-2 border-t border-border pt-2">
								<button type="button" class="btn-ghost !py-1 text-xs" @click="openPayments('add')">＋ {{ __("New payment method") }}</button>
								<button type="button" class="btn-ghost !py-1 text-xs" @click="openPayments('list')">🗂 {{ __("Remove a payment method") }}</button>
							</div>
							<div v-if="pm === 'add'" class="space-y-2 rounded-xl bg-muted p-2">
								<label class="col">{{ __("Name") }}<input v-model.trim="newMode.name" class="field" :placeholder="__('e.g. Orange Cash, Meeza card')" /></label>
								<div class="flex flex-wrap gap-3 text-sm">
									<label class="flex items-center gap-1"><input v-model="newMode.kind" type="radio" value="Bank" /> {{ __("Card / wallet / bank (not in the drawer)") }}</label>
									<label class="flex items-center gap-1"><input v-model="newMode.kind" type="radio" value="Cash" /> {{ __("Cash (goes in the drawer)") }}</label>
								</div>
								<div>
									<div class="mb-1 text-xs text-muted-foreground">{{ __("Add it to the tills") }}</div>
									<div class="flex flex-wrap gap-1">
										<button v-for="t in payList.tills" :key="t" type="button" class="chip !text-sm" :class="newMode.tills.includes(t) ? 'ok' : ''" @click="toggleNewTill(t)">{{ newMode.tills.includes(t) ? "✓ " : "" }}{{ t }}</button>
									</div>
								</div>
								<div class="flex gap-2">
									<button type="button" class="btn-primary !py-1.5 text-sm" :disabled="busy || !newMode.name" @click="addMode">{{ __("Add") }}</button>
									<button type="button" class="btn-ghost" @click="pm = ''">{{ __("Cancel") }}</button>
								</div>
							</div>
							<div v-if="pm === 'list'" class="space-y-1 rounded-xl bg-muted p-2">
								<p class="text-xs text-muted-foreground">{{ __("Removing takes it off every till; old invoices keep it.") }}</p>
								<div v-for="r in payList.rows.filter((x) => x.enabled)" :key="r.name" class="row">
									<span>{{ r.name }} <small class="text-muted-foreground">· {{ r.tills.length }} {{ __("tills") }}</small></span>
									<button v-if="r.name !== 'Cash'" type="button" class="btn-ghost !py-0.5 text-xs text-red-600" @click="removeMode(r.name)">🗑 {{ __("Remove") }}</button>
								</div>
								<button type="button" class="btn-ghost !py-1 text-xs" @click="pm = ''">{{ __("Close") }}</button>
							</div>
						</div>

						<div class="card space-y-2">
							<b>💱 {{ __("Currency") }}</b>
							<p class="text-xs text-muted-foreground">{{ __("The till sells in {0}. Choose how money is written on this till and its receipts.", [till.currency]) }}</p>
							<label class="row">{{ __("Currency symbol") }}<input v-model.trim="F.money.xpos_currency_symbol" class="field w-28" :placeholder="till.currency_symbol || till.currency" /></label>
							<div class="flex flex-wrap gap-1">
								<button v-for="sym in ['ج.م', 'جنيه', 'EGP', 'E£']" :key="sym" type="button" class="chip !text-sm" :class="F.money.xpos_currency_symbol === sym ? 'ok' : ''" @click="F.money.xpos_currency_symbol = sym">{{ sym }}</button>
							</div>
							<Toggle v-model="F.money.xpos_symbol_on_right" :label="__('Write it after the amount (150 ج.م)')" />
							<p class="text-xs text-muted-foreground">{{ __("Example") }}: <b dir="rtl">{{ example }}</b></p>
						</div>

						<div class="card space-y-2">
							<b>🍳 {{ __("Kitchen and orders") }}</b>
							<Toggle v-model="F.restaurant.xpos_enable_kitchen" :label="__('Send orders to the kitchen')" />
							<template v-if="F.restaurant.xpos_enable_kitchen">
								<Toggle v-model="F.restaurant.xpos_kot_on_payment" :label="__('Send to the kitchen when paid')" sub />
								<Toggle v-model="F.restaurant.xpos_kot_on_hold" :label="__('Send to the kitchen when saved as draft')" sub />
								<Toggle v-model="F.restaurant.xpos_kitchen_screen" :label="__('Kitchen screen')" sub />
							</template>
							<Toggle v-model="F.restaurant.xpos_enable_tables" :label="__('Tables (dine in)')" />
							<Toggle v-model="F.restaurant.xpos_show_order_type" :label="__('Ask for the order type')" />
							<label class="row">{{ __("Default order type") }}
								<select v-model="F.restaurant.xpos_default_order_type" class="field w-auto">
									<option value="Takeaway">{{ __("Takeaway") }}</option>
									<option value="Delivery">{{ __("Delivery") }}</option>
									<option value="Dine In">{{ __("Dine In") }}</option>
								</select>
							</label>
							<Toggle v-model="F.restaurant.use_delivery_charges" :label="__('Delivery charges')" />
							<Toggle v-if="F.restaurant.use_delivery_charges" v-model="F.restaurant.auto_set_delivery_charges" :label="__('Pick the delivery charge from the zone by itself')" sub />
						</div>

						<div class="card space-y-2">
							<b>🛒 {{ __("Selling") }}</b>
							<Toggle v-model="F.selling.allow_return" :label="__('Allow returns')" />
							<Toggle v-model="F.selling.allow_credit_sale" :label="__('Allow selling on credit')" />
							<Toggle v-model="F.selling.block_sale_beyond_available_qty" :label="__('Stop selling what is not in stock')" />
							<Toggle v-model="F.selling.use_offline_mode" :label="__('Keep selling without internet')" />
							<Toggle v-model="F.selling.display_additional_notes" :label="__('A box to write a note for the whole order')" />
							<label class="row">{{ __("Highest discount the cashier can give (%)") }}<input v-model.number="F.selling.max_discount_percentage_allowed" type="number" min="0" max="100" class="field w-24" /></label>
						</div>

						<div class="card space-y-2">
							<b>💰 {{ __("Closing the shift") }}</b>
							<Toggle v-model="F.closing.hide_expected_amount" :label="__('Blind closing: the cashier doesn\'t see the expected amount')" />
							<Toggle v-model="F.closing.xpos_show_close_result" :label="__('Show the cashier over / short after closing')" />
						</div>

						<div class="card space-y-2">
							<b>🔐 {{ __("Devices and hours") }}</b>
							<Toggle v-model="F.devices.xpos_require_approved_device" :label="__('Only approved devices')" />
							<div class="row">{{ __("Cashiers can sign in") }}
								<span class="flex items-center gap-1 text-sm">
									<input v-model="F.devices.xpos_open_from" type="time" class="field w-28" dir="ltr" />
									←
									<input v-model="F.devices.xpos_open_to" type="time" class="field w-28" dir="ltr" />
								</span>
							</div>
							<p class="text-xs text-muted-foreground">{{ __("Leave both empty for no limit. May run past midnight, e.g. 10:00 to 03:00.") }}</p>
						</div>

						<div class="card space-y-2">
							<b>🖨 {{ __("Receipt printer") }}</b>
							<label class="row">{{ __("Printer IP") }}<input v-model.trim="F.printer.xpos_receipt_printer_ip" class="field w-40" dir="ltr" placeholder="192.168.1.51" /></label>
							<label class="row">{{ __("Port") }}<input v-model.number="F.printer.xpos_receipt_printer_port" type="number" class="field w-24" dir="ltr" /></label>
							<label class="row">{{ __("Paper width") }}
								<select v-model="F.printer.xpos_receipt_paper_width" class="field w-auto"><option>80mm</option><option>58mm</option></select>
							</label>
						</div>
					</fieldset>
					<div class="flex flex-wrap items-center gap-3">
						<button v-if="till.can_edit" class="btn-primary" :disabled="busy" @click="saveTill">{{ __("Save") }}</button>
						<a class="text-xs text-muted-foreground underline" :href="`/desk/pos-profile/${encodeURIComponent(till.name)}`" target="_top">{{ __("More settings (full form)") }}</a>
					</div>
				</template>
			</section>

			<!-- Kitchen sections of a branch -->
			<section v-if="tab === 'kitchen'" class="mx-auto max-w-3xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<select v-model="kBranch" class="field w-auto" @change="loadKitchen">
						<option v-for="b in kitchen.branches" :key="b" :value="b">🏪 {{ b }}</option>
					</select>
					<span v-if="!kitchen.can_edit" class="text-xs text-muted-foreground">👁 {{ __("Only the owner changes these settings.") }}</span>
				</div>
				<template v-if="kitchen.branch">
					<fieldset :disabled="!kitchen.can_edit" class="space-y-3">
						<div class="card space-y-2">
							<b>🍳 {{ __("Kitchen of the branch") }}</b>
							<Toggle v-model="kitchen.send" :label="__('Send orders to the kitchen')" />
							<Toggle v-model="kitchen.screen" :label="__('Kitchen screen')" />
							<p class="text-xs text-muted-foreground">{{ __("With the screen on, the tickets show on the screen and print too.") }}</p>
							<p v-if="kitchen.screen" class="text-xs text-muted-foreground">📺 {{ __("Which computer is each section's screen, and its IP: the Printers tab.") }}</p>
							<label class="row">{{ __("An order is late after (minutes)") }}<input v-model.number="kitchen.late_minutes" type="number" min="1" class="field w-24" /></label>
							<Toggle v-model="kitchen.bill_on_kitchen" :label="__('Print the customer\'s bill when the order goes to the kitchen')" />
							<p class="text-xs text-muted-foreground">{{ kitchen.bill_on_kitchen ? __("A bill marked \"not paid yet\" prints with the kitchen ticket, and the receipt prints again when paid.") : __("The customer's receipt prints once: at payment (hall, takeaway, pickup) or when the driver takes the order (delivery).") }}</p>
						</div>

						<div class="card space-y-2">
							<b>📦 {{ __("Packing (gathering the order)") }}</b>
							<Toggle v-model="kitchen.packing.screen" :label="__('Packing screen')" />
							<div v-if="kitchen.packing.screen">
								<div class="mb-1 text-xs text-muted-foreground">{{ __("Who works on the packing screen") }}</div>
								<div class="flex flex-wrap gap-1">
									<button v-for="u in kitchen.users" :key="u.user" type="button" class="chip !text-sm" :class="kitchen.packing.users.includes(u.user) ? 'ok' : ''" @click="toggleIn(kitchen.packing.users, u.user)">{{ kitchen.packing.users.includes(u.user) ? "✓ " : "" }}{{ u.name }}</button>
								</div>
							</div>
							<label class="row">{{ __("Packing printer IP") }}<input v-model.trim="kitchen.packing.ip" class="field w-40" dir="ltr" placeholder="192.168.1.70" /></label>
							<label v-if="kitchen.packing.ip" class="row">{{ __("Port") }}<input v-model.number="kitchen.packing.port" type="number" class="field w-24" dir="ltr" /></label>
							<label v-if="kitchen.packing.ip" class="row">{{ __("Paper width") }}<select v-model="kitchen.packing.paper_width" class="field w-auto"><option>80mm</option><option>58mm</option></select></label>
							<Toggle v-if="!kitchen.packing.ip" v-model="kitchen.packing.at_cashier" :label="__('No packing printer: print it on the cashier\'s printer')" />
							<label class="row">{{ __("Packing copy") }}
								<select v-model="kitchen.packing.copy" class="field w-auto">
									<option value="">{{ __("None") }}</option>
									<option value="Invoice">{{ __("The full invoice") }}</option>
									<option value="Slip">{{ __("Packing slip (no prices)") }}</option>
								</select>
							</label>
							<p class="text-xs text-muted-foreground">{{ packingHint }}</p>
						</div>

						<div class="card space-y-2">
							<b>🕒 {{ __("Pickup from the branch") }}</b>
							<p class="text-xs text-muted-foreground">{{ __("The order goes to the kitchen at once and waits in the active orders; it is paid when the customer comes.") }}</p>
							<label class="row">{{ __("Earliest pickup after ordering online (minutes)") }}<input v-model.number="kitchen.pickup.prep" type="number" min="0" max="240" class="field w-24" /></label>
							<label class="row">{{ __("The order shows to the cashier, to go to the kitchen, before its time by (minutes)") }}<input v-model.number="kitchen.pickup.show" type="number" min="0" max="240" class="field w-24" /></label>
							<p class="text-xs text-muted-foreground">{{ __("Until then it waits in \"Scheduled\" at the cashier (it can be opened earlier or cancelled from there).") }}</p>
							<label class="row">{{ __("Remind the cashier before the customer comes (minutes)") }}<input v-model.number="kitchen.pickup.remind" type="number" min="0" max="240" class="field w-24" /></label>
						</div>
						<button v-if="kitchen.can_edit" type="button" class="btn-primary" :disabled="busy" @click="saveKitchen">{{ __("Save") }}</button>

						<div v-if="hours" class="card space-y-3" data-testid="online-hours">
							<div class="flex flex-wrap items-center gap-2">
								<b>🌐 {{ __("Online ordering hours of {0}", [kitchen.branch]) }}</b>
								<span class="ms-auto rounded px-2 py-0.5 text-xs font-semibold" :class="hoursStatus.open ? 'bg-emerald-100 text-emerald-800' : 'bg-red-100 text-red-800'">
									{{ hoursStatus.open ? __("Taking orders now") : __("Closed now") }}
								</span>
							</div>
							<p class="text-xs text-muted-foreground">{{ __("Outside these hours nobody can order online (no orders for later). The cashier is never limited. No hours at all = always open.") }}</p>
							<Toggle v-model="hoursOnline" :label="__('This branch works online')" />
							<p v-if="hours.disabled" class="text-xs text-red-600">{{ __("Off: the branch doesn't show on the order page at all.") }}</p>
							<Toggle v-model="hoursPaused" :label="__('Close online ordering now (busy / a problem)')" />

							<div class="space-y-1">
								<div v-for="d in WEEK_ORDER" :key="d" class="flex flex-wrap items-center gap-2 text-sm">
									<span class="w-16 font-semibold">{{ __(DAY_LABELS[d]) }}</span>
									<template v-if="hours.week[d].length">
										<template v-for="(p, i) in hours.week[d]" :key="i">
											<input v-model="p[0]" type="time" class="field w-28" />
											<span>→</span>
											<input v-model="p[1]" type="time" class="field w-28" />
											<button type="button" class="btn-ghost !px-2 !py-0.5 text-xs" :title="__('Remove')" @click="hours.week[d].splice(i, 1)">✕</button>
										</template>
										<button v-if="hours.week[d].length < 2" type="button" class="btn-ghost !px-2 !py-0.5 text-xs" @click="hours.week[d].push(['17:00', '23:00'])">＋ {{ __("Second period") }}</button>
									</template>
									<template v-else>
										<span class="text-xs text-red-600">{{ __("Closed (day off)") }}</span>
										<button type="button" class="btn-ghost !px-2 !py-0.5 text-xs" @click="hours.week[d].push(['12:00', '02:00'])">＋ {{ __("Open this day") }}</button>
									</template>
								</div>
								<button type="button" class="btn-ghost !py-1 text-xs" @click="copySaturday">⇊ {{ __("Same hours as Saturday for every day") }}</button>
								<p class="text-xs text-muted-foreground">{{ __("A period may run past midnight, e.g. 12:00 → 02:00.") }}</p>
							</div>

							<label class="row">{{ __("Online stops before closing by (minutes)") }}<input v-model.number="hours.last_order" type="number" min="0" max="240" class="field w-24" /></label>
							<label class="block text-sm">{{ __("What the customer is told when closed (the opening time is added by itself)") }}
								<textarea v-model="hours.closed_message" rows="2" class="field mt-1 w-full" :placeholder="__('We\'re closed now.')"></textarea>
							</label>

							<div class="space-y-1">
								<div class="text-sm font-semibold">📅 {{ __("Days off and special days (Ramadan, Eid…)") }}</div>
								<div v-for="(s, i) in hours.special" :key="i" class="flex flex-wrap items-center gap-2 text-sm">
									<input v-model="s.date" type="date" class="field w-40" />
									<select v-model.number="s.closed" class="field w-auto">
										<option :value="1">{{ __("Closed all day") }}</option>
										<option :value="0">{{ __("Special hours") }}</option>
									</select>
									<template v-if="!s.closed">
										<input v-model="s.periods[0][0]" type="time" class="field w-28" />
										<span>→</span>
										<input v-model="s.periods[0][1]" type="time" class="field w-28" />
									</template>
									<input v-model="s.note" class="field w-32" :placeholder="__('Note')" />
									<button type="button" class="btn-ghost !px-2 !py-0.5 text-xs" @click="hours.special.splice(i, 1)">✕</button>
								</div>
								<button type="button" class="btn-ghost !py-1 text-xs" @click="addSpecial">＋ {{ __("Add a day") }}</button>
							</div>
							<button v-if="kitchen.can_edit" type="button" class="btn-primary" :disabled="busy" data-testid="save-online-hours" @click="saveHours">{{ __("Save the hours") }}</button>
						</div>

						<div class="flex items-center gap-2 pt-2">
							<b>🔪 {{ __("Sections of {0}", [kitchen.branch]) }}</b>
							<button v-if="kitchen.can_edit" type="button" class="btn-ghost ms-auto !py-1 text-xs" @click="newSection">＋ {{ __("New section") }}</button>
						</div>
						<p class="text-xs text-muted-foreground">{{ __("Each section gets the items of its menu groups and prints on its printer. Anything else goes to the main section; a section without a printer uses the main one.") }}</p>
						<div v-for="s in kitchen.sections" :key="s.name" class="card flex flex-wrap items-center gap-2" :class="s.disabled ? 'opacity-50' : ''">
							<b>🍳 {{ s.label }}</b>
							<span v-if="s.is_default" class="chip ok">{{ __("Main") }}</span>
							<span v-if="s.disabled" class="chip">{{ __("Off") }}</span>
							<span class="text-xs text-muted-foreground" dir="ltr">🖨 {{ s.ip || __("main printer") }}</span>
							<span v-if="s.users.length" class="text-xs text-muted-foreground">👤 {{ s.users.map(userName).join("، ") }}</span>
							<span v-if="s.screens?.length" class="text-xs text-muted-foreground">📺 {{ s.screens.join("، ") }}</span>
							<span class="w-full text-xs text-muted-foreground">{{ s.groups.length ? s.groups.join("، ") : s.is_default ? __("Everything not in another section") : __("No groups") }}</span>
							<div v-if="kitchen.can_edit" class="ms-auto flex gap-1">
								<button type="button" class="btn-ghost !py-1 text-xs" @click="editSection(s)">✏️ {{ __("Edit") }}</button>
								<button v-if="!s.is_default" type="button" class="btn-ghost !py-1 text-xs text-red-600" @click="removeSection(s)">🗑</button>
							</div>
						</div>
					</fieldset>

					<div v-if="section" class="card space-y-2">
						<label class="col">{{ __("Section name") }}<input v-model.trim="section.label" class="field" :placeholder="__('e.g. Grill, Drinks')" /></label>
						<label class="row">{{ __("Printer IP") }}<input v-model.trim="section.ip" class="field w-40" dir="ltr" :placeholder="section.is_default ? '192.168.1.60' : __('main printer')" /></label>
						<template v-if="section.ip">
							<label class="row">{{ __("Port") }}<input v-model.number="section.port" type="number" class="field w-24" dir="ltr" /></label>
							<label class="row">{{ __("Paper width") }}<select v-model="section.paper_width" class="field w-auto"><option>80mm</option><option>58mm</option></select></label>
						</template>
						<label class="row">{{ __("Copies") }}<input v-model.number="section.copies" type="number" min="1" class="field w-24" /></label>
						<Toggle v-model="section.is_default" :label="__('Main section (the branch\'s kitchen printer)')" />
						<Toggle v-if="!section.is_default" v-model="section.disabled" :label="__('Off')" />
						<div>
							<div class="mb-1 text-sm text-muted-foreground">{{ __("Menu groups for this section") }}</div>
							<div class="flex flex-wrap gap-1">
								<button v-for="g in kitchen.groups" :key="g" type="button" class="chip !text-sm" :class="section.groups.includes(g) ? 'ok' : ''" @click="toggleIn(section.groups, g)">{{ section.groups.includes(g) ? "✓ " : "" }}{{ g }}</button>
							</div>
						</div>
						<div>
							<div class="mb-1 text-sm text-muted-foreground">📺 {{ __("Kitchen screen of this section: who works on it") }}</div>
							<div class="flex flex-wrap gap-1">
								<button v-for="u in kitchen.users" :key="u.user" type="button" class="chip !text-sm" :class="section.users.includes(u.user) ? 'ok' : ''" @click="toggleIn(section.users, u.user)">{{ section.users.includes(u.user) ? "✓ " : "" }}{{ u.name }}</button>
							</div>
							<p class="mt-1 text-xs text-muted-foreground">{{ __("They see only this section's orders, with the order number.") }}</p>
						</div>
						<div class="flex gap-2">
							<button class="btn-primary" :disabled="busy || !section.label" @click="saveSection">{{ __("Save") }}</button>
							<button class="btn-ghost" @click="section = null">{{ __("Cancel") }}</button>
						</div>
					</div>
				</template>
			</section>

			<!-- Printers of a branch: each till and each device -->
			<section v-if="tab === 'printers'" class="mx-auto max-w-3xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<select v-model="pBranch" class="field w-auto" @change="loadPrinters">
						<option v-for="b in printers.branches" :key="b" :value="b">🏪 {{ b }}</option>
					</select>
					<span v-if="!printers.can_edit" class="text-xs text-muted-foreground">👁 {{ __("Only the owner changes these settings.") }}</span>
				</div>
				<p class="text-xs text-muted-foreground">{{ __("Network (IP) printing works in the desktop program and the Android app. A device without its own printer prints on its cashier's printer.") }}</p>

				<b class="block pt-1">🧾 {{ __("Cashiers") }}</b>
				<div v-for="t in printers.tills" :key="t.name" class="card flex flex-wrap items-center gap-2">
					<b class="flex-1">🧾 {{ t.name }}</b>
					<input v-model.trim="t.ip" class="field w-40" dir="ltr" placeholder="192.168.1.51" :disabled="!printers.can_edit" />
					<select v-model="t.paper_width" class="field w-auto" :disabled="!printers.can_edit"><option>80mm</option><option>58mm</option></select>
					<button v-if="printers.can_edit" class="btn-ghost !py-1 text-xs" :disabled="busy" @click="savePrinter('till', t)">💾 {{ __("Save") }}</button>
				</div>

				<div class="card space-y-1">
					<label class="flex items-center gap-2">
						<input type="checkbox" :checked="!!printers.lan_tables" :disabled="!printers.can_edit || busy" @change="saveLanTables(($event.target as HTMLInputElement).checked)" />
						<b>🔗 {{ __("Share tables between cashiers without internet") }}</b>
					</label>
					<p class="text-xs text-muted-foreground">
						{{ __("Off by default. When on, each cashier computer tells the others (over the shop network) which tables it opened or closed while the internet is down. Put each cashier's address below.") }}
					</p>
				</div>

				<b class="block pt-2">💻📱 {{ __("Devices") }}</b>
				<p v-if="!printers.devices.length" class="text-sm text-muted-foreground">{{ __("No devices yet. A desktop shows here once it is linked; a phone once it is approved (Only approved devices).") }}</p>
				<div v-for="d in printers.devices" :key="d.name" class="card space-y-1">
					<div class="flex flex-wrap items-center gap-2">
						<b>{{ KIND_ICON[d.kind] || "📱" }} {{ d.title }}</b>
						<span v-if="d.code" class="chip" dir="ltr">{{ d.code }}</span>
						<span v-if="d.status !== 'Approved'" class="chip">{{ __(d.status) }}</span>
						<span class="text-xs text-muted-foreground">{{ d.last_user_name || d.last_user }}{{ d.till ? ` · ${d.till}` : "" }}{{ d.last_seen ? ` · ${d.last_seen}` : "" }}</span>
					</div>
					<div v-if="printers.kitchen_screen || printers.packing_screen || d.screen_kind" class="flex flex-wrap items-center gap-2">
						<select v-model="d.screen_kind" class="field w-auto" :disabled="!printers.can_edit">
							<option value="">🧾 {{ __("Cashier") }}</option>
							<option v-if="printers.kitchen_screen || d.screen_kind === 'Kitchen'" value="Kitchen">📺 {{ __("Kitchen screen") }}</option>
							<option v-if="printers.packing_screen || d.screen_kind === 'Packing'" value="Packing">📦 {{ __("Packing screen") }}</option>
						</select>
						<select v-if="d.screen_kind === 'Kitchen'" v-model="d.screen_station" class="field w-auto" :disabled="!printers.can_edit">
							<option value="">{{ __("Choose the section") }}</option>
							<option v-for="sec in printers.sections" :key="sec.name" :value="sec.name">🍳 {{ sec.label }}</option>
						</select>
						<input v-if="d.screen_kind" v-model.trim="d.screen_ip" class="field w-40" dir="ltr" :placeholder="__('Screen IP, e.g. 192.168.1.80')" :disabled="!printers.can_edit" />
						<button v-if="printers.can_edit" class="btn-ghost !py-1 text-xs" :disabled="busy" @click="saveScreen(d)">💾 {{ __("Save") }}</button>
						<span v-if="d.kind !== 'desktop' && d.screen_kind" class="text-xs text-amber-700">{{ __("Screens work from the desktop program.") }}</span>
					</div>
					<div v-if="!d.screen_kind && printers.lan_tables && d.kind === 'desktop'" class="flex flex-wrap items-center gap-2">
						<input v-model.trim="d.screen_ip" class="field w-40" dir="ltr" :placeholder="__('Cashier address on the shop network, e.g. 192.168.1.21')" :disabled="!printers.can_edit" />
						<button v-if="printers.can_edit" class="btn-ghost !py-1 text-xs" :disabled="busy" @click="saveScreen(d)">💾 {{ __("Save") }}</button>
					</div>
					<div v-if="!d.screen_kind" class="flex flex-wrap items-center gap-2">
						<input v-model.trim="d.ip" class="field w-40" dir="ltr" :placeholder="__('Cashier printer')" :disabled="!printers.can_edit" />
						<select v-if="d.ip" v-model="d.paper_width" class="field w-auto" :disabled="!printers.can_edit"><option>80mm</option><option>58mm</option></select>
						<button v-if="printers.can_edit" class="btn-ghost !py-1 text-xs" :disabled="busy" @click="savePrinter('device', d)">💾 {{ __("Save") }}</button>
						<span v-if="!d.ip" class="text-xs text-muted-foreground">{{ __("Prints on its cashier's printer") }}</span>
					</div>
				</div>
			</section>

			<!-- Tables -->
			<section v-if="tab === 'tables'" class="mx-auto max-w-3xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<select v-if="tables.branches.length > 1" v-model="tableBranch" class="field w-auto">
						<option v-for="b in tables.branches" :key="b" :value="b">🏪 {{ b }}</option>
					</select>
					<span class="text-sm text-muted-foreground">{{ branchTables.length }} {{ __("tables") }}</span>
				</div>
				<div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
					<button
						v-for="t in branchTables"
						:key="t.name"
						class="card text-start"
						:class="t.disabled ? 'opacity-50' : ''"
						@click="editTable(t)"
					>
						<b>🪑 {{ t.name }}</b>
						<div class="text-xs text-muted-foreground">{{ t.seats }} {{ __("seats") }}{{ t.floor ? ` · ${t.floor}` : "" }}{{ t.disabled ? ` · ${__("Off")}` : "" }}</div>
					</button>
				</div>
				<div class="flex flex-wrap gap-2">
					<button class="btn-primary !py-1.5 text-sm" @click="newTable">＋ {{ __("New table") }}</button>
					<button class="btn-ghost" @click="bulk = { count: 5, floor: '', seats: 4 }">＋＋ {{ __("Add several tables") }}</button>
				</div>

				<div v-if="bulk" class="card grid gap-2 sm:grid-cols-3">
					<label class="col">{{ __("How many") }}<input v-model.number="bulk.count" type="number" min="1" max="100" class="field" /></label>
					<label class="col">{{ __("Area") }}<input v-model.trim="bulk.floor" class="field" :placeholder="__('Indoor, outdoor…')" /></label>
					<label class="col">{{ __("Seats") }}<input v-model.number="bulk.seats" type="number" min="1" class="field" /></label>
					<div class="flex gap-2 sm:col-span-3">
						<button class="btn-primary" :disabled="busy || !bulk.count" @click="addTables">{{ __("Add") }}</button>
						<button class="btn-ghost" @click="bulk = null">{{ __("Cancel") }}</button>
					</div>
				</div>

				<div v-if="table" class="card grid gap-2 sm:grid-cols-2">
					<label class="col">{{ __("Table name or number") }}<input v-model.trim="table.name" class="field" /></label>
					<label class="col">{{ __("Area") }}<input v-model.trim="table.floor" class="field" :placeholder="__('Indoor, outdoor…')" /></label>
					<label class="col">{{ __("Seats") }}<input v-model.number="table.seats" type="number" min="1" class="field" /></label>
					<label class="col">{{ __("Order on the screen") }}<input v-model.number="table.sort_order" type="number" class="field" /></label>
					<label class="col sm:col-span-2">{{ __("Branch") }}
						<select v-model="table.branch" class="field">
							<option v-for="b in tables.branches" :key="b" :value="b">🏪 {{ b }}</option>
						</select>
					</label>
					<div class="sm:col-span-2"><Toggle v-model="table.disabled" :label="__('Off')" /></div>
					<div class="flex flex-wrap gap-2 sm:col-span-2">
						<button class="btn-primary" :disabled="busy || !table.name" @click="saveTable">{{ __("Save") }}</button>
						<button class="btn-ghost" @click="table = null">{{ __("Cancel") }}</button>
						<button v-if="table.old_name" class="btn-ghost ms-auto text-red-600" @click="removeTable">🗑 {{ __("Delete") }}</button>
					</div>
				</div>
			</section>

			<!-- WhatsApp -->
			<section v-if="tab === 'charges'" class="mx-auto max-w-2xl">
				<ChargesPanel />
			</section>

			<section v-if="tab === 'whatsapp'" class="mx-auto max-w-2xl space-y-3">
				<div v-if="waSetup" class="card space-y-2" data-testid="all-branches-switches">
					<b>🌍 {{ __("Every branch at once") }}</b>
					<Toggle :model-value="!waSetup.switches.online_off" :label="__('Online ordering works (all branches)')" @update:model-value="(v: boolean) => saveSwitch('online_off', !v)" />
					<Toggle :model-value="!waSetup.switches.whatsapp_off" :label="__('WhatsApp works (all branches): replies, receipts, alerts')" @update:model-value="(v: boolean) => saveSwitch('whatsapp_off', !v)" />
					<p class="text-xs text-muted-foreground">{{ __("Turned off here = off for every branch, whatever each branch says. The cashier keeps working.") }}</p>
				</div>

				<!-- Numbers linked by QR (WhatsApp Web), per branch. -->
				<div v-if="waSetup" class="card space-y-3" data-testid="wa-numbers">
					<div class="flex flex-wrap items-center gap-2">
						<b>📱 {{ __("WhatsApp numbers of the branch") }}</b>
						<select v-if="waBranches.length > 1" v-model="waBranch" class="field ms-auto w-auto" @change="loadWa">
							<option v-for="b in waBranches" :key="b" :value="b">🏪 {{ b }}</option>
						</select>
					</div>
					<p class="rounded-lg bg-amber-50 p-2 text-xs text-amber-800 dark:bg-amber-900/20 dark:text-amber-300">
						⚠️ {{ __("Linking works like WhatsApp Web. WhatsApp may block a number that sends a lot automatically: use a second number for the restaurant, not your personal one, and keep the phone charged and online sometimes.") }}
					</p>
					<p v-if="!waSetup.service" class="rounded-lg bg-red-50 p-2 text-xs text-red-700">{{ __("The WhatsApp service isn't running on the server yet. It starts with the next update (within 10 minutes).") }}</p>
					<div v-for="n in waSetup.numbers" :key="n.name" class="rounded-lg border border-border p-2 text-sm">
						<div class="flex flex-wrap items-center gap-2">
							<b>{{ n.label }}</b>
							<span v-if="n.phone" dir="ltr" class="text-muted-foreground">{{ n.phone }}</span>
							<span class="rounded px-1.5 text-xs font-semibold" :class="n.live === 'open' ? 'bg-emerald-100 text-emerald-800' : 'bg-muted text-muted-foreground'">{{ waStatusText(n.live) }}</span>
							<span v-if="n.live === 'open'" class="text-xs text-muted-foreground">✉️ {{ __("{0} sent today", [n.today || 0]) }}</span>
							<div class="ms-auto flex flex-wrap gap-1">
								<button v-if="n.live !== 'open'" type="button" class="btn-primary !py-1 text-xs" :disabled="busy" @click="waLink(n)">🔗 {{ __("Link (QR)") }}</button>
								<button v-if="n.live === 'open'" type="button" class="btn-ghost !py-1 text-xs" @click="waTest(n)">✉️ {{ __("Test") }}</button>
								<button v-if="n.live === 'open'" type="button" class="btn-ghost !py-1 text-xs" @click="waUnlink(n)">⛓️‍💥 {{ __("Unlink") }}</button>
								<button type="button" class="btn-ghost !py-1 text-xs text-red-600" @click="waRemove(n)">🗑</button>
							</div>
						</div>
						<div v-if="qrFor === n.name" class="mt-2 space-y-2 text-center">
							<img v-if="qr.qr" :src="qr.qr" alt="QR" class="mx-auto h-64 w-64 rounded bg-white p-2" />
							<p v-else class="text-xs text-muted-foreground">⏳ {{ waStatusText(qr.status) }}</p>
							<p class="text-xs text-muted-foreground">{{ __("On the phone of this number: WhatsApp → ⋮ → Linked devices → Link a device, then scan the code.") }}</p>
							<button type="button" class="btn-ghost !py-1 text-xs" @click="stopQr">{{ __("Close") }}</button>
						</div>
					</div>
					<p v-if="waSetup.numbers.length > 1" class="text-xs text-muted-foreground">🔀 {{ __("The numbers share the work: each customer always hears from the same number (the one they wrote to); a new customer gets the number that sent the least today; if a number is down its customers move to another. Messages go out a few seconds apart.") }}</p>
					<div class="flex flex-wrap items-center gap-2">
						<input v-model.trim="newNumberLabel" class="field w-48" :placeholder="__('Name (e.g. Orders, Complaints)')" />
						<button type="button" class="btn-ghost !py-1 text-xs" :disabled="busy" @click="waAdd">＋ {{ __("Add a number") }}</button>
					</div>
				</div>

				<!-- The numbered menu: one for every branch, or the branch's own. -->
				<div v-if="menuDef && waEdit" class="card space-y-2" data-testid="wa-menu">
					<div class="flex flex-wrap items-center gap-2">
						<b>🔢 {{ menuDef.own ? __("The menu of {0} (its own)", [waBranch]) : __("The menu (every branch)") }}</b>
						<Toggle class="ms-auto" :model-value="menuDef.own" :label="__('{0} has its own menu', [waBranch])" @update:model-value="(v: number) => setOwnMenu(!!v)" />
					</div>
					<label class="col">{{ __("First line") }}<input v-model="waEdit.greeting" class="field" /></label>
					<div v-for="(o, i) in waEdit.options" :key="i" class="space-y-1 rounded-lg border border-border p-2 text-sm" :class="o.enabled ? '' : 'opacity-60'">
						<div class="flex flex-wrap items-center gap-2">
							<input v-model="o.key" class="field w-14 text-center" inputmode="numeric" maxlength="1" />
							<input v-model="o.label" class="field min-w-[10rem] flex-1" :placeholder="__('Its name in the menu')" />
							<select v-model="o.action" class="field w-auto">
								<option v-for="a in MENU_ACTIONS" :key="a.id" :value="a.id">{{ a.icon }} {{ __(a.label) }}</option>
							</select>
							<label class="flex items-center gap-1 text-xs"><input v-model="o.enabled" type="checkbox" :true-value="1" :false-value="0" /> {{ __("On") }}</label>
							<button type="button" class="btn-ghost !px-2 !py-0.5 text-xs text-red-600" @click="waEdit.options.splice(i, 1)">✕</button>
						</div>
						<textarea v-if="actionOf(o.action).text" v-model="o.text" rows="2" class="field w-full" :placeholder="__(actionOf(o.action).hint)" />
						<p v-else class="text-xs text-muted-foreground">{{ __(actionOf(o.action).hint) }}</p>
					</div>
					<button v-if="waEdit.options.length < 9" type="button" class="btn-ghost !py-1 text-xs" @click="addMenuOption">＋ {{ __("Add a choice") }}</button>
					<div class="row">{{ __("\"Talk to staff\": no automatic answers to that customer for") }}<Duration v-model="waEdit.staff_minutes" /></div>
					<div class="rounded-lg bg-muted/60 p-2 text-xs">
						<div class="mb-1 font-semibold">👀 {{ __("What the customer sees") }}</div>
						<pre class="whitespace-pre-wrap font-sans" dir="rtl">{{ menuPreview }}</pre>
					</div>
					<button type="button" class="btn-primary" :disabled="busy" @click="saveMenu">{{ __("Save the menu") }}</button>
				</div>

				<div v-if="waSetup" class="card space-y-2" data-testid="wa-branch-settings">
					<Toggle v-model="waOn" :label="__('WhatsApp of {0} works (replies, receipts, alerts)', [waBranch])" />
					<p v-if="waSetup.official" class="text-xs text-muted-foreground">🛟 {{ __("If no number linked by QR is connected, the official account (Meta) below does the same work (except writing to groups).") }}</p>
					<b class="block pt-2">🤖 {{ __("Automatic replies of {0}", [waBranch]) }}</b>
					<Toggle v-model="waAuto" :label="__('Reply automatically to customers who write')" />
					<template v-if="waSetup.settings.auto_reply">
						<Toggle v-model="waMenu" :label="__('Send the menu to any message')" />
						<p class="text-xs text-muted-foreground">{{ waSetup.settings.menu_auto ? __("Once per customer, then not again for the time below (staff may be talking to them). The menu's numbers are always answered.") : __("Off: the menu is never sent by itself; only the menu's numbers are answered.") }}</p>
						<div v-if="waSetup.settings.menu_auto" class="row">{{ __("Send the menu again after") }}<Duration v-model="waSetup.settings.menu_minutes" /></div>
						<Toggle v-model="waSetup.settings.menu_again" :label="__('Send the menu again after a choice was answered (on their next message)')" />
						<Toggle v-model="waSetup.settings.menu_keyword" :label="__('The customer can ask for the menu at any time')" />
						<label v-if="waSetup.settings.menu_keyword" class="col">{{ __("Words that bring the menu (separated by commas)") }}<input v-model="waSetup.settings.menu_keywords" class="field" /></label>

						<b class="block pt-2">📵 {{ __("Stopping the automatic answers") }}</b>
						<Toggle v-model="waSetup.settings.auto_pause_staff" :label="__('When someone from the staff writes to a customer from the phone, stop the automatic answers to that customer')" />
						<div v-if="waSetup.settings.auto_pause_staff" class="row">{{ __("For") }}<Duration v-model="waSetup.settings.pause_minutes" /></div>
						<Toggle v-model="waSetup.settings.block_on" :label="__('Numbers never answered automatically, and stopping a number by hand')" />
						<Toggle v-model="waSetup.settings.list_on" :label="__('Show the list of customers whose automatic answers are stopped')" />
						<label class="row">{{ __("Complaints number") }}<input v-model.trim="waSetup.settings.complaints_phone" class="field w-40" dir="ltr" /></label>
						<p class="text-xs text-muted-foreground">{{ __("When the branch is closed, the reply is the closed message of the online hours (Kitchen tab).") }}</p>
					</template>
					<b class="block pt-2">🛵 {{ __("Following the order") }}</b>
					<Toggle v-model="waSetup.settings.notify_ready" :label="__('Tell the customer when a pickup order is ready')" />
					<template v-if="waSetup.settings.notify_ready">
						<label class="col"><small>{ticket}</small><textarea v-model="waSetup.settings.ready_text" rows="2" class="field" /></label>
						<p class="text-xs text-muted-foreground">{{ __("Sent when the kitchen screen marks it ready, or when the cashier presses \"Ready\" on it in the active orders.") }}</p>
					</template>
					<Toggle v-model="waSetup.settings.notify_out" :label="__('Tell the customer when the delivery leaves with the driver')" />
					<template v-if="waSetup.settings.notify_out">
						<label class="col"><small>{ticket} {driver}</small><textarea v-model="waSetup.settings.out_text" rows="2" class="field" /></label>
						<Toggle v-model="waSetup.settings.out_driver_phone" sub :label="__('Add the driver\'s phone number')" />
					</template>
					<b class="block pt-2">🧾 {{ __("Receipt to the customer on WhatsApp") }}</b>
					<p class="text-xs text-muted-foreground">{{ __("Delivery and pickup: always, once the order goes to the kitchen (online or by phone). A changed total sends an updated receipt; a cancelled order sends a note.") }}</p>
					<Toggle v-model="waTakeaway" :label="__('Takeaway at the cashier: send when paid (customer with a number)')" />
					<Toggle v-model="waDineIn" :label="__('Dine-in: send when paid (customer with a number)')" />
					<b class="block pt-2">⚠️ {{ __("Online order nobody opened") }}</b>
					<label class="row">{{ __("Alert the work group after (minutes, 0 = off)") }}<input v-model.number="waSetup.settings.late_minutes" type="number" min="0" class="field w-24" /></label>
					<div class="flex flex-wrap items-center gap-2 text-sm">
						<span>{{ __("Work group") }}:</span>
						<b v-if="waSetup.settings.alert_group_name">{{ waSetup.settings.alert_group_name }}</b>
						<span v-else class="text-muted-foreground">{{ __("None chosen") }}</span>
						<button v-for="n in waSetup.numbers.filter((x: Row) => x.live === 'open')" :key="n.name" type="button" class="btn-ghost !py-1 text-xs" @click="waLoadGroups(n)">📋 {{ __("Choose from {0}'s groups", [n.label]) }}</button>
					</div>
					<label class="col">{{ __("Or / also staff numbers (when there is no group, or the official account is used)") }}<input v-model.trim="waSetup.settings.alert_phones" class="field" dir="ltr" placeholder="01012345678, 01123456789" /></label>
					<div v-if="waGroups.length" class="flex flex-wrap gap-1">
						<button v-for="g in waGroups" :key="g.id" type="button" class="chip !text-sm" :class="waSetup.settings.alert_group === g.id ? 'ok' : ''" @click="waPickGroup(g)">{{ g.subject }}</button>
					</div>
					<button type="button" class="btn-primary" :disabled="busy" @click="waSave">{{ __("Save") }}</button>
				</div>

				<div v-if="waSetup && (waSetup.settings.list_on || waSetup.settings.block_on)" class="card space-y-2" data-testid="wa-paused">
					<div class="flex items-center gap-2">
						<b>📵 {{ __("Automatic answers stopped for") }}</b>
						<button type="button" class="btn-ghost ms-auto !py-1 text-xs" @click="loadPaused">↻</button>
					</div>
					<div v-if="waSetup.settings.block_on" class="flex flex-wrap items-center gap-2 rounded-lg bg-muted/50 p-2 text-sm">
						<input v-model.trim="pauseForm.phone" class="field w-40" dir="ltr" :placeholder="__('Number')" />
						<input v-model.trim="pauseForm.label" class="field w-36" :placeholder="__('Who (e.g. supplier)')" />
						<select v-model="pauseForm.how" class="field w-auto">
							<option value="60">{{ __("An hour") }}</option>
							<option value="1440">{{ __("A day") }}</option>
							<option value="forever">{{ __("Always") }}</option>
						</select>
						<button type="button" class="btn-primary !py-1 text-xs" :disabled="busy || !pauseForm.phone" @click="pauseNumber">⏸ {{ __("Stop answering this number") }}</button>
					</div>
					<template v-if="waSetup.settings.list_on || waSetup.settings.block_on">
						<p v-if="!pausedList.length" class="text-xs text-muted-foreground">{{ __("Nobody: the automatic answers work for everyone.") }}</p>
						<div v-for="p in pausedList" :key="p.phone" class="flex flex-wrap items-center gap-2 rounded border border-border p-2 text-sm">
							<b v-if="p.name">{{ p.name }}</b>
							<span dir="ltr">{{ p.phone }}</span>
							<span class="rounded bg-muted px-1.5 text-xs">{{ pauseReason(p.reason) }}</span>
							<span class="text-xs text-muted-foreground">{{ p.forever ? __("Always") : __("Until {0}", [clockOf(p.until)]) }}</span>
							<button type="button" class="btn-ghost ms-auto !py-1 text-xs" :disabled="busy" @click="resumeNumber(p.phone)">▶ {{ __("Answer again") }}</button>
						</div>
					</template>
				</div>

				<template v-if="wa">
					<div class="card space-y-2">
						<Toggle v-model="wa.enabled" :label="__('Take orders on WhatsApp')" />
						<template v-if="wa.enabled">
							<label class="row">{{ __("Orders go to the till") }}
								<select v-model="wa.pos_profile" class="field w-auto"><option v-for="t in wa.tills" :key="t" :value="t">{{ t }}</option></select>
							</label>
							<label class="row">{{ __("Orders are made by the user") }}
								<select v-model="wa.order_user" class="field w-auto" dir="ltr"><option v-for="u in wa.users" :key="u" :value="u">{{ u }}</option></select>
							</label>
							<label class="row">{{ __("Order type") }}
								<select v-model="wa.default_order_type" class="field w-auto">
									<option value="Delivery">{{ __("Delivery") }}</option>
									<option value="Takeaway">{{ __("Takeaway") }}</option>
								</select>
							</label>
							<Toggle v-model="wa.allow_web_orders" :label="__('Allow ordering from the link without WhatsApp')" />
							<Toggle v-model="wa.notify_on_ready" :label="__('Message the customer when the order is ready')" />
							<label class="row">{{ __("The order link works for (hours)") }}<input v-model.number="wa.link_expiry_hours" type="number" min="1" class="field w-24" /></label>
						</template>
					</div>
					<div v-if="wa.enabled" class="card space-y-2">
						<b>💬 {{ __("Messages") }}</b>
						<label class="col">{{ __("Reply with the menu link") }} <small>{link}</small><textarea v-model="wa.welcome_message" rows="2" class="field" /></label>
						<label class="col">{{ __("Order received") }} <small>{ticket} {total}</small><textarea v-model="wa.accepted_message" rows="2" class="field" /></label>
						<label class="col">{{ __("Order ready") }} <small>{ticket}</small><textarea v-model="wa.ready_message" rows="2" class="field" /></label>
					</div>
					<details class="card">
						<summary class="cursor-pointer font-bold">🔗 {{ __("WhatsApp account connection (Meta)") }}</summary>
						<div class="mt-2 space-y-2">
							<label class="col">{{ __("Phone Number ID") }}<input v-model.trim="wa.phone_number_id" class="field" dir="ltr" /></label>
							<label class="col">{{ __("Access Token") }}
								<input v-model="secrets.access_token" type="password" autocomplete="new-password" class="field" dir="ltr" :placeholder="wa.access_token_set ? __('Saved — type a new one to change it') : ''" />
							</label>
							<label class="col">{{ __("App Secret") }}
								<input v-model="secrets.app_secret" type="password" autocomplete="new-password" class="field" dir="ltr" :placeholder="wa.app_secret_set ? __('Saved — type a new one to change it') : ''" />
							</label>
							<label class="col">{{ __("Webhook Verify Token") }}<input v-model.trim="wa.verify_token" class="field" dir="ltr" /></label>
							<label class="col">{{ __("Graph API Version") }}<input v-model.trim="wa.graph_api_version" class="field w-32" dir="ltr" /></label>
							<label class="col">{{ __("Webhook URL") }}<input :value="wa.webhook_url" readonly class="field" dir="ltr" @focus="($event.target as HTMLInputElement).select()" /></label>

							<div v-if="wa.templates" class="space-y-2 rounded-lg border border-border p-2">
								<b class="text-sm">📄 {{ __("Templates (backup through the official account)") }}</b>
								<p class="text-xs text-muted-foreground">{{ __("Meta lets the official account write freely only to a customer who wrote in the last 24 hours. For anyone else the system uses these templates. Make each one in Meta (category Utility, language Arabic) with exactly this text, then write its name here.") }}</p>
								<label class="row">{{ __("Language code") }}<input v-model.trim="wa.templates.lang" class="field w-24" dir="ltr" /></label>
								<div v-for="t in TEMPLATE_GUIDE" :key="t.key" class="space-y-1 rounded bg-muted/50 p-2 text-xs">
									<div class="font-semibold">{{ __(t.label) }}</div>
									<pre class="whitespace-pre-wrap font-sans" dir="rtl">{{ t.text }}</pre>
									<input v-model.trim="wa.templates[t.key]" class="field w-full" dir="ltr" :placeholder="__('Template name in Meta, e.g. {0}', [t.example])" />
								</div>
							</div>
						</div>
					</details>
					<button class="btn-primary" :disabled="busy" @click="saveWhatsapp">{{ __("Save") }}</button>
				</template>
			</section>
		</main>
	</div>
</template>

<script setup lang="ts">
import ChargesPanel from "@/components/settings/ChargesPanel.vue";
// Cashier settings per till, kitchen stations, tables and WhatsApp ordering: the set-once settings,
// with only the fields people actually change. The full ERPNext forms stay for the rest.
import { computed, defineComponent, h, onBeforeUnmount, onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";

type Row = Record<string, any>;

// Minutes typed as a number and a unit (minutes / hours / days).
const Duration = defineComponent({
	props: { modelValue: { type: Number, default: 60 } },
	emits: ["update:modelValue"],
	setup(props, { emit }) {
		const UNITS = [
			{ v: 1, label: "minutes" },
			{ v: 60, label: "hours" },
			{ v: 1440, label: "days" },
		];
		const unitOf = (m: number) => (m && m % 1440 === 0 ? 1440 : m && m % 60 === 0 ? 60 : 1);
		const unit = ref(unitOf(props.modelValue || 60));
		return () =>
			h("span", { class: "inline-flex items-center gap-1" }, [
				h("input", {
					type: "number",
					min: 1,
					class: "field w-20",
					value: Math.max(1, Math.round((props.modelValue || 60) / unit.value)),
					onChange: (e: Event) => emit("update:modelValue", Math.max(1, Number((e.target as HTMLInputElement).value) || 1) * unit.value),
				}),
				h(
					"select",
					{
						class: "field w-auto",
						value: unit.value,
						onChange: (e: Event) => {
							const n = Math.max(1, Math.round((props.modelValue || 60) / unit.value));
							unit.value = Number((e.target as HTMLSelectElement).value);
							emit("update:modelValue", n * unit.value);
						},
					},
					UNITS.map((u) => h("option", { value: u.v, selected: u.v === unit.value }, __(u.label === "minutes" ? "Minutes" : u.label === "hours" ? "Hours" : "Days"))),
				),
			]);
	},
});

const Toggle = defineComponent({
	props: { modelValue: { type: [Number, Boolean], default: 0 }, label: { type: String, default: "" }, sub: Boolean },
	emits: ["update:modelValue"],
	setup(props, { emit }) {
		return () =>
			h("label", { class: ["flex items-center gap-2 text-sm", props.sub ? "ms-6 text-muted-foreground" : ""] }, [
				h("input", {
					type: "checkbox",
					checked: !!props.modelValue,
					onChange: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).checked ? 1 : 0),
				}),
				props.label,
			]);
	},
});

const TABS = [
	{ id: "tills", label: "Cashier Settings", icon: "🧾" },
	{ id: "kitchen", label: "Kitchen Stations", icon: "🍳" },
	{ id: "printers", label: "Printers", icon: "🖨" },
	{ id: "tables", label: "Restaurant Tables", icon: "🪑" },
	{ id: "whatsapp", label: "WhatsApp", icon: "💬" },
	{ id: "charges", label: "Service and tax", icon: "🧮" },
];
const KIND_ICON: Record<string, string> = { desktop: "💻", app: "📱", browser: "🌐" };
const params = new URLSearchParams(location.search);
const tab = ref(TABS.some((t) => t.id === params.get("tab")) ? String(params.get("tab")) : "tills");
const busy = ref(false);
const error = ref("");
const okMsg = ref("");

const tills = ref<{ rows: Row[]; can_edit: boolean }>({ rows: [], can_edit: false });
const tillName = ref("");
const till = ref<Row | null>(null);
const F = computed(() => till.value?.fields as Record<string, Row>);
const payments = ref<Row[]>([]);
const defaultMode = computed(() => payments.value.find((p) => p.default)?.mode || payments.value[0]?.mode);

// The branch to open first: ?branch= or the one picked on the Branches screen.
const branchHint = params.get("branch") || (() => {
	try {
		const b = localStorage.getItem("xpos_settings_branch") || "";
		localStorage.removeItem("xpos_settings_branch");
		return b;
	} catch {
		return "";
	}
})();
const kBranch = ref(branchHint);
const kitchen = ref<Row>({ branches: [], branch: null, sections: [], groups: [], users: [], packing: { users: [] }, pickup: { remind: 10, prep: 20, show: 30 }, can_edit: false });
/** Where the packing paper goes, and when, in plain words. */
const packingHint = computed(() => {
	const p = kitchen.value.packing || {};
	if (!p.copy) return __("Nothing extra is printed.");
	if (!p.ip && !p.at_cashier) return __("No packing printer and the cashier's printer is off: nothing is printed.");
	const where = p.ip ? __("the packing printer") : __("the cashier's printer");
	return kitchen.value.send
		? __("Prints on {0} with the kitchen ticket; a change to the order prints the change only.", [where])
		: __("Prints on {0} when the order is paid.", [where]);
});
const section = ref<Row | null>(null);
const pBranch = ref(branchHint);
const printers = ref<Row>({ branches: [], branch: null, tills: [], devices: [], can_edit: false });

const tables = ref<{ rows: Row[]; branches: string[]; all_branches: boolean }>({ rows: [], branches: [], all_branches: false });
const tableBranch = ref("");
const table = ref<Row | null>(null);
const bulk = ref<Row | null>(null);
const branchTables = computed(() => tables.value.rows.filter((t) => !tableBranch.value || t.branch === tableBranch.value || (!t.branch && tables.value.branches.length <= 1)));

const wa = ref<Row | null>(null);
const secrets = ref({ access_token: "", app_secret: "" });

function fail(e: unknown) {
	error.value = e instanceof Error ? e.message : String(e);
}
function setTab(t: string) {
	tab.value = t;
	error.value = "";
	okMsg.value = "";
	void load();
}
async function run(fn: () => Promise<void>, msg = "Saved") {
	busy.value = true;
	error.value = "";
	okMsg.value = "";
	try {
		await fn();
		okMsg.value = msg ? `✓ ${__(msg)}` : "";
	} catch (e) {
		fail(e);
	} finally {
		busy.value = false;
	}
}

// ---- tills
function hasMode(m: string) {
	return payments.value.some((p) => p.mode === m);
}
function toggleMode(m: string) {
	payments.value = hasMode(m) ? payments.value.filter((p) => p.mode !== m) : [...payments.value, { mode: m, default: 0 }];
}
function setDefaultMode(m: string) {
	payments.value = payments.value.map((p) => ({ ...p, default: p.mode === m ? 1 : 0 }));
}
async function loadTill() {
	if (!tillName.value) return;
	till.value = await call<Row>("xpos.api.setup_simple.get_till", { name: tillName.value });
	payments.value = (till.value?.payments || []).map((p: Row) => ({ ...p }));
}
async function saveTill() {
	if (!till.value) return;
	await run(async () => {
		till.value = await call<Row>("xpos.api.setup_simple.save_till", {
			name: tillName.value,
			data: JSON.stringify({ fields: till.value!.fields, payments: payments.value }),
		});
		payments.value = (till.value?.payments || []).map((p: Row) => ({ ...p }));
	});
}

// ---- payment methods
const pm = ref("");
const payList = ref<{ rows: Row[]; tills: string[] }>({ rows: [], tills: [] });
const newMode = ref<{ name: string; kind: string; tills: string[] }>({ name: "", kind: "Bank", tills: [] });
const example = computed(() => {
	const m = F.value?.money || {};
	const sym = m.xpos_currency_symbol || till.value?.currency_symbol || till.value?.currency || "";
	return m.xpos_symbol_on_right ? `150 ${sym}` : `${sym} 150`;
});
async function openPayments(mode: string) {
	pm.value = mode;
	await run(async () => {
		payList.value = await call<typeof payList.value>("xpos.api.setup_simple.get_payment_methods");
		newMode.value = { name: "", kind: "Bank", tills: [tillName.value] };
	}, "");
}
function toggleNewTill(t: string) {
	const l = newMode.value.tills;
	newMode.value.tills = l.includes(t) ? l.filter((x) => x !== t) : [...l, t];
}
async function addMode() {
	await run(async () => {
		payList.value = await call<typeof payList.value>("xpos.api.setup_simple.add_payment_method", {
			name: newMode.value.name,
			kind: newMode.value.kind,
			tills: JSON.stringify(newMode.value.tills),
		});
		pm.value = "";
		await loadTill();
	}, "Added");
}
async function removeMode(name: string) {
	if (!confirm(__("Remove {0} from every till?", [name]))) return;
	await run(async () => {
		payList.value = await call<typeof payList.value>("xpos.api.setup_simple.remove_payment_method", { name });
		await loadTill();
	}, "Removed");
}

// ---- kitchen sections of a branch
function toggleIn(list: string[], v: string) {
	const i = list.indexOf(v);
	if (i >= 0) list.splice(i, 1);
	else list.push(v);
}
function userName(u: string) {
	return (kitchen.value.users as Row[]).find((x) => x.user === u)?.name || u;
}
async function loadKitchen() {
	kitchen.value = (await call<Row>("xpos.api.kitchen_setup.get_branch_kitchen", { branch: kBranch.value || null })) || kitchen.value;
	kBranch.value = kitchen.value.branch || "";
	section.value = null;
	void loadHours();
}

// ---- When the branch takes online orders.
type Period = [string, string];
interface Hours {
	week: Record<string, Period[]>;
	special: { date: string; closed: number; periods: Period[]; note: string }[];
	last_order: number;
	paused: number;
	closed_message: string;
	disabled?: number;
}
const DAY_LABELS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const WEEK_ORDER = ["5", "6", "0", "1", "2", "3", "4"].map(Number); // Saturday first
const hours = ref<Hours | null>(null);
const hoursStatus = ref<{ open: boolean; message?: string }>({ open: true });
const hoursOnline = computed({
	get: () => !hours.value?.disabled,
	set: (v: boolean) => {
		if (hours.value) hours.value.disabled = v ? 0 : 1;
	},
});
const hoursPaused = computed({
	get: () => !!hours.value?.paused,
	set: (v: boolean) => {
		if (hours.value) hours.value.paused = v ? 1 : 0;
	},
});
async function loadHours() {
	if (!kBranch.value) return;
	const r = await call<{ hours: Hours; status: { open: boolean; message?: string } }>("xpos.api.online_hours.get_online_hours", { branch: kBranch.value }).catch(() => null);
	if (!r) return;
	const h = r.hours;
	for (let d = 0; d < 7; d++) h.week[d] = h.week[d] || [];
	h.special = (h.special || []).map((s) => ({ ...s, periods: s.periods?.length ? s.periods : [["12:00", "02:00"]] }));
	hours.value = h;
	hoursStatus.value = r.status;
}
function copySaturday() {
	if (!hours.value) return;
	const sat = hours.value.week[5] || [];
	for (let d = 0; d < 7; d++) hours.value.week[d] = sat.map((p) => [p[0], p[1]] as Period);
}
function addSpecial() {
	hours.value?.special.push({ date: new Date().toISOString().slice(0, 10), closed: 1, periods: [["12:00", "02:00"]], note: "" });
}
async function saveHours() {
	if (!hours.value) return;
	const h = hours.value;
	const out = { ...h, special: h.special.map((s) => ({ ...s, periods: s.closed ? [] : s.periods })) };
	await run(async () => {
		const r = await call<{ hours: Hours; status: { open: boolean } }>("xpos.api.online_hours.save_online_hours", { branch: kBranch.value, hours: JSON.stringify(out) });
		if (r) {
			hours.value = null;
			await loadHours();
		}
	});
}
async function saveKitchen() {
	await run(async () => {
		kitchen.value = await call<Row>("xpos.api.kitchen_setup.save_branch_kitchen", { branch: kBranch.value, data: JSON.stringify(kitchen.value) });
	});
}
function newSection() {
	section.value = { name: "", label: "", ip: "", port: 9100, paper_width: "80mm", copies: 1, is_default: 0, disabled: 0, groups: [], users: [] };
}
function editSection(s: Row) {
	section.value = { ...s, groups: [...s.groups], users: [...s.users] };
}
async function saveSection() {
	await run(async () => {
		kitchen.value = await call<Row>("xpos.api.kitchen_setup.save_section", { branch: kBranch.value, data: JSON.stringify(section.value) });
		section.value = null;
	});
}
async function removeSection(s: Row) {
	if (!confirm(__("Delete the section {0}?", [s.label]))) return;
	await run(async () => {
		kitchen.value = await call<Row>("xpos.api.kitchen_setup.delete_section", { name: s.name });
	}, "Deleted");
}

// ---- printers of a branch
async function loadPrinters() {
	printers.value = (await call<Row>("xpos.api.kitchen_setup.get_branch_printers", { branch: pBranch.value || null })) || printers.value;
	pBranch.value = printers.value.branch || "";
}
async function saveScreen(d: Row) {
	await run(async () => {
		printers.value = await call<Row>("xpos.api.kitchen_setup.save_device_screen", { name: d.name, branch: pBranch.value, data: JSON.stringify(d) });
	});
}
async function saveLanTables(on: boolean) {
	await run(async () => {
		printers.value = await call<Row>("xpos.api.kitchen_setup.save_lan_tables", { branch: pBranch.value, on: on ? 1 : 0 });
	});
}
async function savePrinter(kind: string, row: Row) {
	await run(async () => {
		await call("xpos.api.kitchen_setup.save_printer", { kind, name: row.name, data: JSON.stringify(row) });
	});
}

// ---- tables
function newTable() {
	bulk.value = null;
	table.value = { old_name: "", name: "", floor: "", seats: 4, sort_order: branchTables.value.length + 1, branch: tableBranch.value || tables.value.branches[0], disabled: 0 };
}
function editTable(t: Row) {
	bulk.value = null;
	table.value = { ...t, old_name: t.name, branch: t.branch || tableBranch.value || tables.value.branches[0] };
}
async function saveTable() {
	await run(async () => {
		await call("xpos.api.setup_simple.save_table", { data: JSON.stringify(table.value) });
		table.value = null;
		await load();
	});
}
async function removeTable() {
	if (!table.value || !confirm(__("Delete the table {0}?", [table.value.old_name]))) return;
	await run(async () => {
		await call("xpos.api.setup_simple.delete_table", { name: table.value!.old_name });
		table.value = null;
		await load();
	}, "Deleted");
}
async function addTables() {
	await run(async () => {
		await call("xpos.api.setup_simple.add_tables", { branch: tableBranch.value || tables.value.branches[0] || null, count: bulk.value!.count, floor: bulk.value!.floor || null, seats: bulk.value!.seats });
		bulk.value = null;
		await load();
	}, "Added");
}

// The official templates: the exact text to make in Meta for each (the system fills the blanks).
const TEMPLATE_GUIDE = [
	{ key: "receipt", label: "Receipt (and updated receipt)", example: "order_receipt", text: "🧾 {{1}} من {{2}} — أوردر رقم #{{3}}\nالطلب: {{4}}\nالإجمالي: {{5}}\nشكراً لطلبك 🙏" },
	{ key: "cancelled", label: "Order cancelled", example: "order_cancelled", text: "❌ أوردرك رقم #{{1}} اتلغى. لو فيه أي استفسار كلّمنا." },
	{ key: "accepted", label: "Order received (online)", example: "order_received", text: "✅ تم استلام طلبك رقم #{{1}}، الإجمالي {{2}}." },
	{ key: "ready", label: "Order ready", example: "order_ready", text: "🍔 طلبك رقم #{{1}} جاهز." },
	{ key: "out", label: "Out with the driver", example: "order_out", text: "🛵 طلبك رقم #{{1}} خرج مع الطيار {{2}} وفي الطريق ليك." },
	{ key: "alert", label: "Staff alert (online order nobody opened)", example: "staff_late_order", text: "⚠️ أوردر أونلاين رقم #{{1}} عدّى {{2}} دقيقة ومحدش فتحه. العميل: {{3}}. الإجمالي: {{4}}." },
];

// ---- whatsapp numbers linked by QR
const waBranches = ref<string[]>([]);
const waBranch = ref("");
const waSetup = ref<Row | null>(null);
const waGroups = ref<{ id: string; subject: string }[]>([]);
const newNumberLabel = ref("");
const qrFor = ref("");
const qr = ref<{ status: string; qr: string }>({ status: "", qr: "" });
let qrTimer: ReturnType<typeof setInterval> | null = null;
const flagOf = (key: string) =>
	computed({
		get: () => !!Number(waSetup.value?.settings?.[key] || 0),
		set: (v: boolean) => {
			if (waSetup.value) waSetup.value.settings[key] = v ? 1 : 0;
		},
	});
const waAuto = flagOf("auto_reply");
const waOn = flagOf("enabled");
const waMenu = flagOf("menu_auto");
async function saveSwitch(key: "online_off" | "whatsapp_off", off: boolean) {
	await run(async () => {
		const s = await call<Row>("xpos.api.wa_web.save_switches", { [key]: off ? 1 : 0 });
		if (waSetup.value && s) waSetup.value.switches = s;
	});
}
const waTakeaway = flagOf("receipt_takeaway");
const waDineIn = flagOf("receipt_dine_in");
function waStatusText(s: string): string {
	const map: Record<string, string> = {
		open: __("Connected"),
		qr: __("Scan the code"),
		connecting: __("Connecting…"),
		logged_out: __("Not linked"),
		qr_expired: __("The code expired: press Link again"),
		stopped: __("Not linked"),
		no_service: __("Service not running"),
	};
	return map[s] || __("Not linked");
}
// ---- the numbered WhatsApp menu
type MenuOption = { key: string; label: string; action: string; text: string; enabled: number };
type WaMenu = { greeting: string; staff_minutes: number; options: MenuOption[] };
const MENU_ACTIONS = [
	{ id: "order", icon: "🍔", label: "The order link", text: true, hint: "The reply; {link} is the customer's order link." },
	{ id: "text", icon: "💬", label: "A message you write", text: true, hint: "The reply, e.g. today's offers or the delivery prices." },
	{ id: "hours", icon: "🕒", label: "The branch's hours", text: false, hint: "Written by itself from the online hours, with open / closed now." },
	{ id: "location", icon: "📍", label: "The branch's location", text: true, hint: "Paste the branch's Google Maps link (or lat,lng)." },
	{ id: "complaints", icon: "📞", label: "Complaints", text: true, hint: "The reply; {phone} is the complaints number below." },
	{ id: "staff", icon: "👤", label: "Talk to staff", text: true, hint: "The reply; the automatic answers stop for that customer and the work group is told." },
	{ id: "status", icon: "🛵", label: "My order's status", text: false, hint: "Says where their latest order of today is: received, in the kitchen, ready, out with the driver." },
];
const actionOf = (id: string) => MENU_ACTIONS.find((a) => a.id === id) || MENU_ACTIONS[1];
const menuDef = ref<{ shared: WaMenu; own: number; branch_menu: WaMenu } | null>(null);
const waEdit = ref<WaMenu | null>(null);
const menuPreview = computed(() => {
	const m = waEdit.value;
	if (!m) return "";
	return [m.greeting, ...m.options.filter((o) => o.enabled).sort((a, b) => Number(a.key) - Number(b.key)).map((o) => `${o.key}\ufe0f\u20e3 ${o.label}`)].join("\n");
});
function addMenuOption() {
	if (!waEdit.value) return;
	const used = new Set(waEdit.value.options.map((o) => o.key));
	const key = ["1", "2", "3", "4", "5", "6", "7", "8", "9"].find((k) => !used.has(k)) || "9";
	waEdit.value.options.push({ key, label: "", action: "text", text: "", enabled: 1 });
}
async function loadMenu() {
	menuDef.value = await call<typeof menuDef.value>("xpos.api.wa_menu.get_menu", { branch: waBranch.value || null }).catch(() => null);
	if (menuDef.value) waEdit.value = JSON.parse(JSON.stringify(menuDef.value.own ? menuDef.value.branch_menu : menuDef.value.shared));
}
async function setOwnMenu(own: boolean) {
	if (!menuDef.value) return;
	await run(async () => {
		const menu = own ? menuDef.value!.shared : menuDef.value!.branch_menu;
		menuDef.value = await call<typeof menuDef.value>("xpos.api.wa_menu.save_menu", { menu: JSON.stringify(menu), branch: waBranch.value, own: own ? 1 : 0 });
		if (menuDef.value) waEdit.value = JSON.parse(JSON.stringify(own ? menuDef.value.branch_menu : menuDef.value.shared));
	});
}
async function saveMenu() {
	if (!waEdit.value || !menuDef.value) return;
	await run(async () => {
		const own = !!menuDef.value!.own;
		menuDef.value = await call<typeof menuDef.value>("xpos.api.wa_menu.save_menu", { menu: JSON.stringify(waEdit.value), branch: own ? waBranch.value : null, own: own ? 1 : 0 });
		if (own) menuDef.value = await call<typeof menuDef.value>("xpos.api.wa_menu.get_menu", { branch: waBranch.value });
		if (menuDef.value) waEdit.value = JSON.parse(JSON.stringify(own ? menuDef.value.branch_menu : menuDef.value.shared));
	});
}

// ---- customers whose automatic answers are stopped
const pausedList = ref<{ phone: string; name: string; until: string; forever: number; reason: string }[]>([]);
const pauseForm = ref({ phone: "", label: "", how: "60" });
const pauseReason = (r: string) => ({ handoff: __("Asked for staff"), staff: __("Staff replied"), manual: __("Stopped by hand") })[r] || r;
const clockOf = (v: string) => {
	const t = Date.parse(String(v || "").replace(" ", "T"));
	if (!Number.isFinite(t)) return "";
	const d = new Date(t);
	const time = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
	return d.toDateString() === new Date().toDateString() ? time : `${d.toLocaleDateString()} ${time}`;
};
async function loadPaused() {
	pausedList.value = (await call<typeof pausedList.value>("xpos.api.wa_menu.list_paused").catch(() => [])) || [];
}
async function pauseNumber() {
	await run(async () => {
		const f = pauseForm.value;
		pausedList.value = (await call<typeof pausedList.value>("xpos.api.wa_menu.pause_number", { phone: f.phone, label: f.label, minutes: f.how === "forever" ? 0 : Number(f.how), forever: f.how === "forever" ? 1 : 0 })) || [];
		pauseForm.value = { phone: "", label: "", how: "60" };
	});
}
async function resumeNumber(phone: string) {
	await run(async () => {
		pausedList.value = (await call<typeof pausedList.value>("xpos.api.wa_menu.resume_number", { phone })) || [];
	}, "");
}

async function loadWa() {
	if (!waBranch.value) return;
	void loadMenu();
	void loadPaused();
	waGroups.value = [];
	waSetup.value = await call<Row>("xpos.api.wa_web.get_setup", { branch: waBranch.value }).catch((e) => {
		fail(e);
		return null;
	});
}
async function waAdd() {
	await run(async () => {
		waSetup.value = await call<Row>("xpos.api.wa_web.add_number", { branch: waBranch.value, label: newNumberLabel.value });
		newNumberLabel.value = "";
	});
}
function stopQr() {
	if (qrTimer) clearInterval(qrTimer);
	qrTimer = null;
	qrFor.value = "";
	void loadWa();
}
async function waLink(n: Row) {
	await run(async () => {
		qr.value = (await call<{ status: string; qr: string }>("xpos.api.wa_web.link", { number: n.name })) || { status: "", qr: "" };
		qrFor.value = n.name;
		if (qrTimer) clearInterval(qrTimer);
		qrTimer = setInterval(async () => {
			const s = await call<{ status: string; qr: string }>("xpos.api.wa_web.link_status", { number: n.name }).catch(() => null);
			if (!s) return;
			qr.value = s;
			if (s.status === "open") {
				okMsg.value = `✓ ${__("Linked")}`;
				stopQr();
			} else if (["qr_expired", "logged_out", "no_service"].includes(s.status)) {
				if (qrTimer) clearInterval(qrTimer);
				qrTimer = null;
			}
		}, 3000);
	}, "");
}
async function waUnlink(n: Row) {
	if (!confirm(__("Unlink {0}? It stops answering until linked again.", [n.label]))) return;
	await run(async () => {
		waSetup.value = await call<Row>("xpos.api.wa_web.unlink", { number: n.name });
	});
}
async function waRemove(n: Row) {
	if (!confirm(__("Remove {0}?", [n.label]))) return;
	await run(async () => {
		waSetup.value = await call<Row>("xpos.api.wa_web.remove_number", { number: n.name });
	});
}
async function waTest(n: Row) {
	const phone = window.prompt(__("Send a test message to which number?")) || "";
	if (!phone.trim()) return;
	await run(async () => {
		const r = await call<{ ok: boolean; error?: string }>("xpos.api.wa_web.send_test", { number: n.name, phone });
		if (!r?.ok) throw new Error(r?.error === "not_on_whatsapp" ? __("This number isn't on WhatsApp.") : __("Not sent: {0}", [r?.error || ""]));
	}, "Sent");
}
async function waLoadGroups(n: Row) {
	await run(async () => {
		waGroups.value = (await call<{ id: string; subject: string }[]>("xpos.api.wa_web.groups", { number: n.name })) || [];
		if (waSetup.value) waSetup.value.settings.alert_number = n.name;
		if (!waGroups.value.length) throw new Error(__("This number isn't in any group yet. Add it to the work group from the phone."));
	}, "");
}
function waPickGroup(g: { id: string; subject: string }) {
	if (!waSetup.value) return;
	waSetup.value.settings.alert_group = g.id;
	waSetup.value.settings.alert_group_name = g.subject;
}
async function waSave() {
	await run(async () => {
		waSetup.value = await call<Row>("xpos.api.wa_web.save_settings", { branch: waBranch.value, data: JSON.stringify(waSetup.value?.settings || {}) });
	});
}
onBeforeUnmount(() => {
	if (qrTimer) clearInterval(qrTimer);
});

// ---- whatsapp
async function saveWhatsapp() {
	await run(async () => {
		wa.value = await call<Row>("xpos.api.setup_simple.save_whatsapp", { data: JSON.stringify({ ...wa.value, ...secrets.value }) });
		secrets.value = { access_token: "", app_secret: "" };
	});
}

async function load() {
	error.value = "";
	try {
		if (tab.value === "tills") {
			tills.value = (await call<typeof tills.value>("xpos.api.setup_simple.get_tills")) || tills.value;
			if (!tills.value.rows.some((t) => t.name === tillName.value)) tillName.value = tills.value.rows[0]?.name || "";
			await loadTill();
		}
		if (tab.value === "kitchen") await loadKitchen();
		if (tab.value === "printers") await loadPrinters();
		if (tab.value === "tables") {
			tables.value = (await call<typeof tables.value>("xpos.api.setup_simple.get_tables")) || tables.value;
			if (!tables.value.branches.includes(tableBranch.value)) tableBranch.value = tables.value.branches[0] || "";
		}
		if (tab.value === "whatsapp") {
			wa.value = await call<Row>("xpos.api.setup_simple.get_whatsapp");
			if (!waBranches.value.length) {
				const k = await call<Row>("xpos.api.kitchen_setup.get_branch_kitchen", { branch: branchHint || null });
				waBranches.value = (k?.branches as string[]) || [];
				waBranch.value = waBranch.value || String(k?.branch || waBranches.value[0] || "");
			}
			await loadWa();
		}
	} catch (e) {
		fail(e);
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
.chip.ok { background: rgb(220 252 231); color: rgb(22 101 52); }
fieldset:disabled { opacity: 0.85; }
</style>
