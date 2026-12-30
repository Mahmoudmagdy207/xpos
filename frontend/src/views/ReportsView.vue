<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">📈 {{ __("Sales & profit") }}</div>
			<nav v-if="groups.length > 1" class="flex gap-1 rounded-xl bg-muted p-1 text-sm">
				<button v-for="g in groups" :key="g.id" class="rounded-lg px-3 py-1.5 font-bold" :class="group === g.id ? 'bg-primary text-primary-foreground shadow' : 'text-muted-foreground'" @click="setGroup(g.id)">
					{{ g.icon }} {{ __(g.label) }}
				</button>
			</nav>
			<nav class="ms-auto flex flex-wrap gap-1 rounded-xl bg-muted p-1 text-sm">
				<button
					v-for="t in shownTabs.filter((x) => (x.group || 'sales') === group)"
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

			<div class="mx-auto mb-3 flex max-w-6xl flex-wrap items-center gap-2">
				<select v-if="!['pl', 'trend'].includes(tab) && branches.length > 1" v-model="branch" class="field w-auto" @change="load">
					<option value="">🏢 {{ __("All branches") }}</option>
					<option v-for="b in branches" :key="b" :value="b">🏪 {{ b }}</option>
				</select>
				<div class="flex gap-1">
					<button v-for="p in PERIODS" :key="p.id" class="btn-ghost !py-1 text-xs" :class="period === p.id ? 'ring-1 ring-primary text-primary' : ''" @click="setPeriod(p.id)">
						{{ __(p.label) }}
					</button>
				</div>
				<label class="text-sm">{{ __("From") }} <input v-model="fromDate" type="date" class="field w-40" @change="period = ''; load()" /></label>
				<label class="text-sm">{{ __("To") }} <input v-model="toDate" type="date" class="field w-40" @change="period = ''; load()" /></label>
				<input v-if="tab === 'invoices'" v-model.trim="search" class="field w-48" :placeholder="__('Receipt no. or customer')" @keyup.enter="load" />
			</div>

			<!-- Invoices -->
			<section v-if="tab === 'invoices'" class="mx-auto max-w-6xl space-y-2">
				<div class="flex gap-4 text-sm">
					<span>{{ __("Invoices") }}: <b>{{ inv.count }}</b></span>
					<span>{{ __("Total") }}: <b>{{ money(inv.total) }}</b></span>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Receipt") }}</th><th>{{ __("Time") }}</th><th>{{ __("Customer") }}</th><th>{{ __("Type") }}</th><th>{{ __("Paid by") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Total") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in inv.rows" :key="r.name" class="cursor-pointer hover:bg-muted" @click="openInvoice(r.name)">
							<td dir="ltr" class="text-xs font-semibold">{{ r.receipt || r.name }}</td>
							<td dir="ltr" class="text-xs">{{ r.time }}</td>
							<td>{{ r.customer }}</td>
							<td class="text-xs">{{ r.type ? __(r.type) : "" }}</td>
							<td class="text-xs">{{ r.paid_by }}</td>
							<td class="text-xs">{{ r.branch }}</td>
							<td class="font-bold" :class="r.is_return ? 'text-red-600' : ''">{{ money(r.total) }}</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!inv.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Items: sales and profit -->
			<section v-if="tab === 'items'" class="mx-auto max-w-6xl space-y-2">
				<div class="grid gap-2 sm:grid-cols-3">
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Sales") }}</div><div class="text-xl font-extrabold">{{ money(items.total) }}</div></div>
					<div v-if="!items.hide_costs" class="card"><div class="text-xs text-muted-foreground">{{ __("Cost of materials") }}</div><div class="text-xl font-extrabold">{{ money(items.cost) }}</div></div>
					<div v-if="!items.hide_costs" class="card"><div class="text-xs text-muted-foreground">{{ __("Profit") }}</div><div class="text-xl font-extrabold text-green-700">{{ money(items.profit) }}</div></div>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Item") }}</th><th>{{ __("Category") }}</th><th>{{ __("Sold") }}</th><th>{{ __("Sales") }}</th><template v-if="!items.hide_costs"><th>{{ __("Cost") }}</th><th>{{ __("Profit") }}</th><th>%</th></template></tr></thead>
					<tbody>
						<tr v-for="r in items.rows" :key="r.item">
							<td><b>{{ r.item_name }}</b></td>
							<td class="text-xs text-muted-foreground">{{ __(r.group) }}</td>
							<td>{{ r.qty }}</td>
							<td>{{ money(r.amount) }}</td>
							<template v-if="!items.hide_costs">
								<td>{{ money(r.cost) }}</td>
								<td class="font-semibold">{{ money(r.profit) }}</td>
								<td><span class="chip" :class="r.margin >= 60 ? 'ok' : r.margin >= 40 ? 'warn' : 'bad'">{{ r.margin }}%</span></td>
							</template>
						</tr>
					</tbody>
				</table>
				<p class="text-xs text-muted-foreground">{{ __("Cost is what the recipe materials taken from the store were worth. An item without a recipe shows no cost.") }}</p>
			</section>

			<!-- Busy hours: orders by hour and day of the week -->
			<section v-if="tab === 'peak'" class="mx-auto max-w-6xl space-y-3">
				<div class="flex flex-wrap items-center gap-2 text-sm">
					<button v-for="m in PEAK_METRICS" :key="m.id" class="btn-ghost !py-1 text-xs" :class="peakMetric === m.id ? 'ring-1 ring-primary text-primary' : ''" @click="peakMetric = m.id">{{ __(m.label) }}</button>
					<span v-if="peakTop" class="ms-auto">🔥 {{ __("Busiest") }}: <b>{{ __(DAYS[peakTop.day]) }} {{ hourLabel(peakTop.hour) }}</b></span>
				</div>
				<div class="card overflow-x-auto">
					<table class="w-full border-separate text-center text-xs" style="border-spacing: 2px">
						<thead><tr><th></th><th v-for="h in peak.hours" :key="h" class="font-normal text-muted-foreground" dir="ltr">{{ hourLabel(h) }}</th></tr></thead>
						<tbody>
							<tr v-for="d in peak.days" :key="d.day">
								<th class="whitespace-nowrap pe-2 text-start font-semibold">{{ __(DAYS[d.day]) }}</th>
								<td v-for="c in d.hours" :key="c.hour" class="h-8 min-w-[2.2rem] rounded" :style="{ background: heat(c[peakMetric]) }" :title="`${c.orders} · ${money(c.amount)}`">
									<span v-if="c[peakMetric]" :class="heatDark(c[peakMetric]) ? 'text-white' : ''">{{ peakMetric === "amount" ? short(c.amount) : c.orders }}</span>
								</td>
							</tr>
						</tbody>
					</table>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Hour") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Sales") }}</th><th>{{ __("Average order") }}</th><th>{{ __("Per day") }}</th><th></th></tr></thead>
					<tbody>
						<tr v-for="h in peak.by_hour" :key="h.hour">
							<td dir="ltr" class="font-semibold">{{ hourLabel(h.hour) }} – {{ hourLabel((h.hour + 1) % 24) }}</td>
							<td>{{ h.orders }}</td>
							<td>{{ money(h.amount) }}</td>
							<td>{{ money(h.avg) }}</td>
							<td class="text-xs text-muted-foreground">{{ (h.orders / Math.max(1, peak.period_days)).toFixed(1) }}</td>
							<td class="w-1/3"><div class="h-2 rounded bg-primary/70" :style="{ width: `${(h.orders / peakMaxHour) * 100}%` }" /></td>
						</tr>
					</tbody>
				</table>
				<p v-if="!peak.by_hour.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Order kinds -->
			<section v-if="tab === 'kinds'" class="mx-auto max-w-6xl space-y-3">
				<table class="tbl">
					<thead><tr><th>{{ __("Kind") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Sales") }}</th><th>{{ __("Average order") }}</th><th>{{ __("Returns") }}</th><th>{{ __("Share") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in kinds.rows" :key="r.kind">
							<td class="font-bold">{{ KIND_ICON[r.kind] || "" }} {{ __(r.kind) }}</td>
							<td>{{ r.orders }}</td>
							<td class="font-semibold">{{ money(r.amount) }}</td>
							<td>{{ money(r.avg) }}</td>
							<td :class="r.returns ? 'text-red-600' : 'text-muted-foreground'">{{ r.returns ? money(r.returns) : "—" }}</td>
							<td class="w-1/4"><div class="flex items-center gap-2"><div class="h-2 rounded bg-primary/70" :style="{ width: `${r.share}%` }" /><span class="text-xs">{{ r.share }}%</span></div></td>
						</tr>
					</tbody>
				</table>
				<template v-if="new Set(kinds.branches.map((b) => b.branch)).size > 1">
					<b class="text-sm">{{ __("By branch") }}</b>
					<table class="tbl">
						<thead><tr><th>{{ __("Branch") }}</th><th>{{ __("Kind") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Sales") }}</th><th>{{ __("Average order") }}</th></tr></thead>
						<tbody>
							<tr v-for="r in kinds.branches" :key="r.branch + r.kind"><td class="font-semibold">{{ r.branch }}</td><td>{{ __(r.kind) }}</td><td>{{ r.orders }}</td><td>{{ money(r.amount) }}</td><td>{{ money(r.avg) }}</td></tr>
						</tbody>
					</table>
				</template>
				<p v-if="!kinds.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Cashiers -->
			<section v-if="tab === 'cashiers'" class="mx-auto max-w-6xl space-y-2">
				<table class="tbl">
					<thead>
						<tr>
							<th>{{ __("Cashier") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Sales") }}</th><th>{{ __("Average order") }}</th><th>{{ __("Discounts") }}</th><th>{{ __("Returns") }}</th><th>{{ __("Cancelled") }}</th>
							<template v-if="cashiers.drawer"><th>{{ __("Shifts") }}</th><th>{{ __("Drawer over / short") }}</th></template>
						</tr>
					</thead>
					<tbody>
						<tr v-for="r in cashiers.rows" :key="r.user">
							<td class="font-bold">{{ r.name }}</td>
							<td>{{ r.orders }}</td>
							<td class="font-semibold">{{ money(r.sales) }}</td>
							<td>{{ money(r.avg) }}</td>
							<td :class="r.discount_pct >= 10 ? 'text-red-600 font-semibold' : ''">{{ r.discounts ? `${money(r.discounts)} (${r.discount_pct}%)` : "—" }}</td>
							<td>{{ r.returns ? `${r.returns} · ${money(r.returned)}` : "—" }}</td>
							<td :class="r.cancelled ? 'text-amber-700 font-semibold' : 'text-muted-foreground'">{{ r.cancelled || "—" }}</td>
							<template v-if="cashiers.drawer">
								<td>{{ r.shifts || "—" }}</td>
								<td :class="r.over_short < 0 ? 'text-red-600 font-bold' : r.over_short > 0 ? 'text-green-700 font-bold' : ''">{{ r.shifts ? money(r.over_short) : "—" }}</td>
							</template>
						</tr>
					</tbody>
				</table>
				<p class="text-xs text-muted-foreground">{{ __("Discounts include the bill discount and prices lowered on items. Drawer over / short is the total of the closings in this period (minus = short).") }}</p>
				<p v-if="!cashiers.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Menu: what sells and what earns -->
			<section v-if="tab === 'menu'" class="mx-auto max-w-6xl space-y-3">
				<div class="flex flex-wrap gap-2">
					<button class="chip cursor-pointer" :class="!menuClass ? 'ring-1 ring-primary' : ''" @click="menuClass = ''">{{ __("All") }} ({{ menu.rows.length }})</button>
					<button v-for="c in menuClasses" :key="c" class="chip cursor-pointer" :class="[CLASS_CHIP[c], menuClass === c ? 'ring-1 ring-primary' : '']" @click="menuClass = c">
						{{ CLASS_ICON[c] }} {{ __(c) }} ({{ menu.counts[c] || 0 }})
					</button>
				</div>
				<p class="text-xs text-muted-foreground">
					<template v-if="menu.costs">{{ __("Star: sells a lot and earns a lot · Workhorse: sells a lot, earns little (check its cost or price) · Puzzle: earns a lot, sells little (promote it) · Weak: both low. Profit on each one sold is compared with the average ({0}).", [money(menu.margin_line)]) }}</template>
					<template v-else>{{ __("Popular: sells more than 70% of an equal share; Slow: less.") }}</template>
					{{ __("Sales and profit are at the prices and costs of the time they were sold.") }}
				</p>
				<div class="overflow-x-auto">
					<table class="tbl">
						<thead>
							<tr>
								<th>{{ __("Item") }}</th><th>{{ __("Group") }}</th><th>{{ __("Sold") }}</th><th>{{ __("Share") }}</th><th>{{ __("Average price") }}</th><th>{{ __("Price now") }}</th>
								<template v-if="menu.costs"><th>{{ __("Cost of one") }}</th><th>{{ __("Profit on one") }}</th><th>%</th><th>{{ __("Recipe cost now") }}</th><th>{{ __("% now") }}</th></template>
								<th>{{ __("Notes") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="r in shownMenu" :key="r.item">
								<td><b>{{ r.item_name }}</b><div class="text-xs text-muted-foreground">{{ __(r.group) }}</div></td>
								<td><span class="chip" :class="CLASS_CHIP[r.class]">{{ CLASS_ICON[r.class] }} {{ __(r.class) }}</span></td>
								<td>{{ r.qty }}</td>
								<td class="text-xs">{{ r.share }}%</td>
								<td>{{ money(r.avg_price) }}<div v-if="r.notes.includes('price_varied')" class="text-xs text-muted-foreground" dir="ltr">{{ money(r.min_price) }} – {{ money(r.max_price) }}</div></td>
								<td :class="r.notes.includes('price_changed') ? 'font-bold text-amber-700' : ''">{{ r.price_now ? money(r.price_now) : "—" }}</td>
								<template v-if="menu.costs">
									<td>{{ money(r.unit_cost) }}</td>
									<td class="font-semibold">{{ money(r.unit_margin) }}</td>
									<td><span class="chip" :class="r.margin >= 60 ? 'ok' : r.margin >= 40 ? 'warn' : 'bad'">{{ r.margin }}%</span></td>
									<td>{{ r.recipe_cost_now ? money(r.recipe_cost_now) : "—" }}</td>
									<td>{{ r.margin_now != null ? `${r.margin_now}%` : "—" }}</td>
								</template>
								<td class="text-xs">
									<div v-for="n in r.notes" :key="n" :class="n === 'cost_missing' || n === 'no_recipe' ? 'text-red-600' : 'text-amber-700'">{{ NOTE_TEXT[n] ? __(NOTE_TEXT[n]) : n }}</div>
								</td>
							</tr>
						</tbody>
					</table>
				</div>
				<p v-if="!menu.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Materials: recipes against counts -->
			<section v-if="tab === 'consumption'" class="mx-auto max-w-6xl space-y-3">
				<div v-if="cons.costs" class="grid gap-2 sm:grid-cols-3">
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Used by what was sold (recipes)") }}</div><div class="text-xl font-extrabold">{{ money(cons.total.sold_value) }}</div></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Waste") }}</div><div class="text-xl font-extrabold text-amber-700">{{ money(cons.total.waste_value) }}</div></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Count difference (missing − / found +)") }}</div><div class="text-xl font-extrabold" :class="(cons.total.count_value || 0) < 0 ? 'text-red-600' : 'text-green-700'">{{ money(cons.total.count_value) }}</div></div>
				</div>
				<p v-if="cons.negative" class="rounded-lg bg-red-50 p-2 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">⚠️ {{ __("{0} materials have stock below zero: their cost is not right until you receive or count them.", [cons.negative]) }}</p>
				<p class="text-xs text-muted-foreground">{{ __("The count difference is the gap between the recipes and what was really used: minus = more was used than the recipes say (waste not recorded, a recipe too small, or loss). It shows only where you counted.") }}</p>
				<div class="overflow-x-auto">
					<table class="tbl">
						<thead>
							<tr>
								<th>{{ __("Material") }}</th><th>{{ __("At the start") }}</th><th>{{ __("Received") }}</th><th>{{ __("Transferred") }}</th><th>{{ __("Sold (recipes)") }}</th><th>{{ __("Waste") }}</th><th>{{ __("Count difference") }}</th><th>{{ __("At the end") }}</th>
								<th v-if="cons.costs">{{ __("Value of the difference") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="r in cons.rows" :key="r.item" :class="r.negative ? 'bg-red-50 dark:bg-red-950/30' : ''">
								<td><b>{{ r.item_name }}</b> <span class="text-xs text-muted-foreground">{{ __(r.uom) }}</span><div v-if="r.negative" class="text-xs text-red-600">{{ __("Stock below zero") }}</div></td>
								<td>{{ num(r.opening) }}</td>
								<td>{{ r.received ? num(r.received) : "—" }}</td>
								<td class="text-xs">{{ r.transfer_in || r.transfer_out ? `+${num(r.transfer_in)} / −${num(r.transfer_out)}` : "—" }}</td>
								<td>{{ r.sold ? num(r.sold) : "—" }}</td>
								<td>{{ r.waste ? num(r.waste) : "—" }}</td>
								<td :class="r.count < 0 ? 'text-red-600 font-bold' : r.count > 0 ? 'text-green-700 font-bold' : 'text-muted-foreground'">
									{{ r.count ? num(r.count) : "—" }}<span v-if="r.gap_pct" class="ms-1 text-xs">({{ r.gap_pct }}%)</span>
								</td>
								<td :class="r.closing < 0 ? 'text-red-600 font-bold' : ''">{{ num(r.closing) }}</td>
								<td v-if="cons.costs" :class="r.count_value < 0 ? 'text-red-600' : ''">{{ r.count_value ? money(r.count_value) : "—" }}</td>
							</tr>
						</tbody>
					</table>
				</div>
				<p v-if="!cons.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Waste -->
			<section v-if="tab === 'waste'" class="mx-auto max-w-6xl space-y-3">
				<div v-if="wasteR.costs" class="text-sm">{{ __("Total") }}: <b class="text-amber-700">{{ money(wasteR.total) }}</b></div>
				<div class="grid gap-3 lg:grid-cols-2">
					<div>
						<b class="text-sm">{{ __("By reason") }}</b>
						<table class="tbl mt-1">
							<thead><tr><th>{{ __("Reason") }}</th><th>{{ __("Times") }}</th><th v-if="wasteR.costs">{{ __("Value") }}</th></tr></thead>
							<tbody><tr v-for="r in wasteR.reasons" :key="r.reason"><td>{{ r.reason }}</td><td>{{ r.times }}</td><td v-if="wasteR.costs" class="font-semibold">{{ money(r.value) }}</td></tr></tbody>
						</table>
					</div>
					<div>
						<b class="text-sm">{{ __("By material") }}</b>
						<table class="tbl mt-1">
							<thead><tr><th>{{ __("Material") }}</th><th>{{ __("Qty") }}</th><th>{{ __("Times") }}</th><th v-if="wasteR.costs">{{ __("Value") }}</th></tr></thead>
							<tbody><tr v-for="r in wasteR.materials" :key="r.item"><td>{{ r.item_name }}</td><td>{{ num(r.qty) }} {{ __(r.uom) }}</td><td>{{ r.times }}</td><td v-if="wasteR.costs" class="font-semibold">{{ money(r.value) }}</td></tr></tbody>
						</table>
					</div>
				</div>
				<b class="text-sm">{{ __("Each time") }}</b>
				<table class="tbl">
					<thead><tr><th>{{ __("Date") }}</th><th>{{ __("Reason") }}</th><th>{{ __("By") }}</th><th>{{ __("Number of materials") }}</th><th v-if="wasteR.costs">{{ __("Value") }}</th></tr></thead>
					<tbody><tr v-for="d in wasteR.docs" :key="d.name"><td dir="ltr" class="text-xs">{{ d.date }}</td><td>{{ d.reason }}</td><td class="text-xs">{{ d.by }}</td><td>{{ d.lines }}</td><td v-if="wasteR.costs">{{ money(d.value) }}</td></tr></tbody>
				</table>
				<p v-if="!wasteR.docs.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- What we paid for each material -->
			<section v-if="tab === 'prices'" class="mx-auto max-w-6xl space-y-3">
				<p class="text-xs text-muted-foreground">{{ __("Prices are for one stock unit (a box is divided by what it holds). The change is from the last price before this period (or the first in it) to the last one.") }}</p>
				<table class="tbl">
					<thead><tr><th>{{ __("Material") }}</th><th>{{ __("Bought") }}</th><th>{{ __("Before") }}</th><th>{{ __("Lowest") }}</th><th>{{ __("Highest") }}</th><th>{{ __("Last") }}</th><th>{{ __("Change") }}</th><th>{{ __("Suppliers") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in prices.rows" :key="r.item" class="cursor-pointer hover:bg-muted" @click="priceItem = priceItem === r.item ? '' : r.item">
							<td><b>{{ r.item_name }}</b> <span class="text-xs text-muted-foreground">/ {{ __(r.uom) }}</span></td>
							<td class="text-xs">{{ r.times }} × · {{ num(r.qty) }}</td>
							<td>{{ r.before != null ? money(r.before) : "—" }}</td>
							<td>{{ money(r.low) }}</td>
							<td>{{ money(r.high) }}</td>
							<td class="font-bold">{{ money(r.last) }}</td>
							<td><span v-if="r.change_pct" class="chip" :class="r.change_pct > 0 ? 'bad' : 'ok'" dir="ltr">{{ r.change_pct > 0 ? "▲" : "▼" }} {{ Math.abs(r.change_pct) }}%</span><span v-else class="text-muted-foreground">—</span></td>
							<td class="text-xs">{{ r.suppliers.join("، ") }}</td>
						</tr>
					</tbody>
				</table>
				<template v-if="priceItem">
					<b class="text-sm">{{ prices.rows.find((r) => r.item === priceItem)?.item_name }}</b>
					<table class="tbl">
						<thead><tr><th>{{ __("Date") }}</th><th>{{ __("Supplier") }}</th><th>{{ __("Qty") }}</th><th>{{ __("Price") }}</th><th>{{ __("Per unit") }}</th></tr></thead>
						<tbody><tr v-for="l in prices.lines.filter((x) => x.item === priceItem)" :key="l.invoice + l.rate"><td dir="ltr" class="text-xs">{{ l.date }}</td><td>{{ l.supplier }}</td><td>{{ num(l.qty) }} {{ __(l.uom) }}</td><td>{{ money(l.rate) }}</td><td class="font-semibold">{{ money(l.unit_rate) }}</td></tr></tbody>
					</table>
				</template>
				<p v-if="!prices.rows.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Customers -->
			<section v-if="tab === 'customers'" class="mx-auto max-w-6xl space-y-3">
				<div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Customers who ordered") }}</div><b class="text-xl">{{ cust.summary.customers || 0 }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("New") }}</div><b class="text-xl text-green-700">{{ cust.summary.new || 0 }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Came back") }}</div><b class="text-xl">{{ cust.summary.returning || 0 }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Orders per customer") }}</div><b class="text-xl">{{ cust.summary.per_customer || 0 }}</b></div>
				</div>
				<p class="text-xs text-muted-foreground">{{ __("Only customers with a name or a phone (the walk-in customer is left out).") }}</p>
				<b class="text-sm">{{ __("Best customers") }}</b>
				<table class="tbl">
					<thead><tr><th>{{ __("Customer") }}</th><th>{{ __("Phone") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Sales") }}</th><th>{{ __("Average order") }}</th><th>{{ __("Last order") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in cust.top" :key="r.customer">
							<td class="font-semibold">{{ r.name }} <span v-if="r.new" class="chip ok">{{ __("New") }}</span></td>
							<td dir="ltr" class="text-xs">{{ r.phone }}</td>
							<td>{{ r.orders }}<span v-if="r.all_orders > r.orders" class="text-xs text-muted-foreground"> / {{ r.all_orders }}</span></td>
							<td class="font-semibold">{{ money(r.amount) }}</td>
							<td>{{ money(r.avg) }}</td>
							<td dir="ltr" class="text-xs">{{ r.last }}</td>
						</tr>
					</tbody>
				</table>
				<div class="flex items-center gap-2 pt-2">
					<b class="text-sm">{{ __("Stopped ordering") }}</b>
					<label class="text-xs">{{ __("No order for (days)") }} <input v-model.number="lapsedDays" type="number" min="7" class="field w-20" @change="load" /></label>
				</div>
				<table class="tbl">
					<thead><tr><th>{{ __("Customer") }}</th><th>{{ __("Phone") }}</th><th>{{ __("Orders (ever)") }}</th><th>{{ __("Spent (ever)") }}</th><th>{{ __("Last order") }}</th></tr></thead>
					<tbody><tr v-for="r in cust.lapsed" :key="r.customer"><td class="font-semibold">{{ r.name }}</td><td dir="ltr" class="text-xs">{{ r.phone }}</td><td>{{ r.orders }}</td><td>{{ money(r.amount) }}</td><td dir="ltr" class="text-xs text-red-600">{{ r.last }}</td></tr></tbody>
				</table>
				<p v-if="!cust.lapsed.length" class="text-xs text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Delivery: zones and drivers -->
			<section v-if="tab === 'delivery'" class="mx-auto max-w-6xl space-y-3">
				<div class="flex gap-4 text-sm">
					<span>{{ __("Delivery orders") }}: <b>{{ deliv.orders }}</b></span>
					<span>{{ __("Sales") }}: <b>{{ money(deliv.amount) }}</b></span>
				</div>
				<p class="text-xs text-muted-foreground">{{ __("Until it went out: from the order until it was given to the driver. Driver out: from going out until the driver settled on the cashier.") }}</p>
				<template v-for="part in DELIV_PARTS" :key="part.id">
					<b class="text-sm">{{ part.icon }} {{ __(part.label) }}</b>
					<table class="tbl">
						<thead><tr><th>{{ __(part.col) }}</th><th>{{ __("Orders") }}</th><th>{{ __("Sales") }}</th><th>{{ __("Average order") }}</th><th>{{ __("Until it went out") }}</th><th>{{ __("Driver out") }}</th><th>{{ __("Brought back") }}</th></tr></thead>
						<tbody>
							<tr v-for="r in deliv[part.id]" :key="r.key">
								<td class="font-semibold">{{ r.label }}</td>
								<td>{{ r.orders }}</td>
								<td>{{ money(r.amount) }}</td>
								<td>{{ money(r.avg) }}</td>
								<td>{{ r.avg_out != null ? `${r.avg_out} ${__("min")}` : "—" }}</td>
								<td>{{ r.avg_trip != null ? `${r.avg_trip} ${__("min")}` : "—" }}</td>
								<td :class="r.returned ? 'text-red-600 font-bold' : 'text-muted-foreground'">{{ r.returned || "—" }}</td>
							</tr>
						</tbody>
					</table>
				</template>
				<p v-if="!deliv.orders" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Profit and loss -->
			<section v-if="tab === 'pl'" class="mx-auto grid max-w-6xl gap-3" style="grid-template-columns: repeat(auto-fill, minmax(300px, 1fr))">
				<div v-for="b in pl.branches" :key="b.branch" class="card space-y-1 text-sm">
					<b class="text-base">🏪 {{ b.branch }}</b>
					<div class="flex justify-between"><span>{{ __("Sales") }}</span><b>{{ money(b.sales) }}</b></div>
					<div v-if="b.compensation?.count" class="flex justify-between text-xs text-violet-700"><span>🎁 {{ __("Of which customer compensation ({0} orders, already off the sales)", [b.compensation.count]) }}</span><span>{{ money(b.compensation.amount) }}</span></div>
					<div class="flex justify-between text-muted-foreground"><span>− {{ __("Cost of materials") }}</span><span>{{ money(b.cogs) }}</span></div>
					<div class="flex justify-between border-t pt-1"><span>{{ __("Gross profit") }}</span><b>{{ money(b.gross) }}</b></div>
					<div v-for="e in b.expenses" :key="e.name" class="flex justify-between text-muted-foreground"><span>− {{ e.name }}</span><span>{{ money(e.amount) }}</span></div>
					<div class="flex justify-between border-t pt-1 text-base">
						<span>{{ __("Net profit") }}</span><b :class="b.net < 0 ? 'text-red-600' : 'text-green-700'">{{ money(b.net) }}</b>
					</div>
				</div>
			</section>

			<!-- Trend -->
			<section v-if="tab === 'trend'" class="card mx-auto max-w-6xl">
				<svg :viewBox="`0 0 ${W} ${H}`" class="w-full" role="img">
					<line v-for="g in 4" :key="g" :x1="P" :x2="W - 8" :y1="y(g * maxV / 4)" :y2="y(g * maxV / 4)" stroke="currentColor" stroke-opacity=".08" />
					<text v-for="g in 4" :key="'t' + g" :x="P - 4" :y="y(g * maxV / 4) + 4" font-size="10" text-anchor="end" fill="currentColor" fill-opacity=".5">{{ short(g * maxV / 4) }}</text>
					<polyline v-for="(s, i) in trend.series" :key="s.branch" :points="s.values.map((v, j) => `${x(j)},${y(v)}`).join(' ')" fill="none" :stroke="COLORS[i % COLORS.length]" stroke-width="2.5" stroke-linejoin="round" />
					<text v-for="(d, j) in trend.days" v-show="j % labelEvery === 0" :key="d" :x="x(j)" :y="H - 4" font-size="10" text-anchor="middle" fill="currentColor" fill-opacity=".6">{{ d.slice(5) }}</text>
				</svg>
				<div class="mt-2 flex flex-wrap gap-4 text-sm">
					<span v-for="(s, i) in trend.series" :key="s.branch" class="flex items-center gap-1">
						<span class="inline-block h-2.5 w-2.5 rounded-full" :style="{ background: COLORS[i % COLORS.length] }" />{{ s.branch }}:
						<b>{{ money(s.values.reduce((a, v) => a + v, 0)) }}</b>
					</span>
				</div>
			</section>

			<!-- Customer copies and invoices opened by a manager on the cashier -->
			<section v-if="tab === 'copies'" class="mx-auto max-w-6xl space-y-2">
				<table class="tbl">
					<thead><tr><th>{{ __("Time") }}</th><th>{{ __("What") }}</th><th>{{ __("Cashier") }}</th><th>{{ __("Till") }}</th><th>{{ __("Invoice") }}</th><th>{{ __("Opened by (manager)") }}</th><th>{{ __("Details") }}</th></tr></thead>
					<tbody>
						<tr v-for="(r, i) in copies" :key="i">
							<td dir="ltr" class="text-xs">{{ r.at }}</td>
							<td><span class="chip" :class="r.kind !== 'Customer copy' ? 'warn' : ''">{{ __(r.kind) }}</span><span v-if="r.offline" class="ms-1 text-xs text-muted-foreground">📴</span></td>
							<td>{{ r.user_name }}</td>
							<td class="text-xs">{{ r.pos_profile }}</td>
							<td dir="ltr" class="text-xs">{{ r.invoice }}</td>
							<td>{{ r.manager_name }}</td>
							<td class="text-xs">{{ r.details }}</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!copies.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Discounts given on the cashier: who asked, who allowed it, how much, why -->
			<section v-if="tab === 'discounts'" class="mx-auto max-w-6xl space-y-2">
				<p class="text-sm">
					{{ __("Discounts") }}: <b>{{ discounts.length }}</b> · {{ __("Total") }}:
					<b>{{ money(discounts.reduce((a, r) => a + discountValue(r), 0)) }}</b>
				</p>
				<table class="tbl">
					<thead><tr><th>{{ __("Time") }}</th><th>{{ __("Cashier") }}</th><th>{{ __("Approved by") }}</th><th>{{ __("Till") }}</th><th>{{ __("Invoice") }}</th><th>{{ __("Details") }}</th></tr></thead>
					<tbody>
						<tr v-for="(r, i) in discounts" :key="i">
							<td dir="ltr" class="text-xs">{{ r.at }}<span v-if="r.offline" class="ms-1" :title="__('Without internet')">📴</span></td>
							<td>{{ r.user_name }}</td>
							<td>{{ r.manager_name }}<span v-if="r.manager && r.manager === r.user" class="ms-1 text-xs text-muted-foreground">({{ __("himself") }})</span></td>
							<td class="text-xs">{{ r.pos_profile }}</td>
							<td dir="ltr" class="text-xs">{{ r.invoice }}</td>
							<td class="text-xs">{{ r.details }}</td>
						</tr>
					</tbody>
				</table>
				<p v-if="!discounts.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>

			<!-- Delivery orders the customer did not take (brought back by the driver) -->
			<section v-if="tab === 'returned'" class="mx-auto max-w-4xl space-y-3">
				<label class="flex items-center gap-2 text-sm">
					<input v-model="returnedPending" type="checkbox" @change="load" /> {{ __("Only those still to decide") }}
				</label>
				<p v-if="!returned.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
				<div v-for="r in returned" :key="r.name" class="card space-y-2">
					<div class="flex flex-wrap items-center gap-2">
						<b>{{ r.customer_name }}</b>
						<span dir="ltr" class="text-xs text-muted-foreground">{{ r.phone }}</span>
						<span class="chip">🛵 {{ r.driver_name || "—" }}</span>
						<span class="chip warn">{{ r.reason }}</span>
						<span class="ms-auto text-xs text-muted-foreground" dir="ltr">{{ r.returned_at }}</span>
					</div>
					<div class="text-xs text-muted-foreground">{{ r.address }} · {{ r.returned_by }} · {{ r.pos_profile }} · <b>{{ r.grand_total }}</b></div>
					<div v-if="r.result" class="text-sm">
						<span class="chip" :class="r.result === 'Wasted' ? 'warn' : ''">{{ r.result === "Wasted" ? __("Wasted") : __("Sold to another customer") }}</span>
						<span v-if="r.waste_entry" class="ms-2 text-xs" dir="ltr">{{ r.waste_entry }}</span>
					</div>
					<template v-else>
						<table class="tbl">
							<thead><tr><th>{{ __("Item") }}</th><th>{{ __("Qty") }}</th><th>{{ __("Waste qty") }}</th></tr></thead>
							<tbody>
								<tr v-for="it in r.items" :key="it.row">
									<td>{{ it.item_name }}</td>
									<td>{{ it.qty }}</td>
									<td><input v-if="it.stock" v-model.number="wasteQty[`${r.name}|${it.row}`]" type="number" min="0" :max="it.qty" step="1" class="field w-24" placeholder="0" /><span v-else class="text-xs text-muted-foreground">—</span></td>
								</tr>
							</tbody>
						</table>
						<div class="flex flex-wrap gap-2">
							<button class="btn-ghost" :disabled="returnedBusy" @click="resolveReturned(r, 'Resold')">✅ {{ __("Sold to another customer") }}</button>
							<button class="btn-ghost text-red-600" :disabled="returnedBusy" @click="resolveReturned(r, 'Wasted')">🗑 {{ __("Write off the chosen quantities as waste") }}</button>
						</div>
						<p class="text-xs text-muted-foreground">{{ __("Only the quantities you write leave the stock (a recipe by its materials); the rest stays in stock.") }}</p>
					</template>
				</div>
			</section>

			<!-- Kitchen times (from the kitchen screen's Start / Ready buttons) -->
			<section v-if="tab === 'kitchen'" class="mx-auto max-w-6xl space-y-3">
				<div class="flex flex-wrap items-center gap-2">
					<label class="text-sm">{{ __("Late after (minutes)") }} <input v-model.number="lateMin" type="number" min="1" class="field w-20" @change="load" /></label>
					<div class="flex gap-1">
						<button v-for="v in KVIEWS" :key="v.id" class="btn-ghost !py-1 text-xs" :class="kview === v.id ? 'ring-1 ring-primary text-primary' : ''" @click="kview = v.id">{{ v.icon }} {{ __(v.label) }}</button>
					</div>
				</div>
				<p class="text-xs text-muted-foreground">{{ __("Times are counted only where the kitchen screen is used: from the order reaching the kitchen until the chef presses Ready.") }}</p>
				<div class="grid grid-cols-2 gap-2 sm:grid-cols-5">
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Orders") }}</div><b class="text-xl">{{ kt.summary.orders || 0 }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Average time") }}</div><b class="text-xl">{{ kt.summary.avg || 0 }} {{ __("min") }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Longest") }}</div><b class="text-xl">{{ kt.summary.max || 0 }} {{ __("min") }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Late") }}</div><b class="text-xl text-red-600">{{ kt.summary.late || 0 }}</b></div>
					<div class="card"><div class="text-xs text-muted-foreground">{{ __("Not finished") }}</div><b class="text-xl">{{ kt.summary.open || 0 }}</b></div>
				</div>

				<table v-if="kview === 'orders' || kview === 'late'" class="tbl">
					<thead><tr><th>#</th><th>{{ __("Time") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Type") }}</th><th>{{ __("Sections") }}</th><th>{{ __("Waited") }}</th><th>{{ __("Total") }}</th></tr></thead>
					<tbody>
						<tr v-for="o in kview === 'late' ? kt.late : kt.orders" :key="`${o.day}-${o.ticket}-${o.branch}`" :class="o.late ? 'bg-red-50 dark:bg-red-950/30' : ''">
							<td class="font-bold">{{ o.ticket }}</td>
							<td dir="ltr" class="text-xs">{{ o.day.slice(5) }} {{ o.time }}</td>
							<td class="text-xs">{{ o.branch }}</td>
							<td class="text-xs">{{ o.type ? __(o.type) : "" }}{{ o.who ? ` · ${o.who}` : "" }}</td>
							<td class="text-xs"><span v-for="(sec, i) in o.sections" :key="i" class="me-2 inline-block">{{ sec.label }}: <b>{{ sec.minutes ?? "—" }}</b></span></td>
							<td class="text-xs">{{ o.wait != null ? `${o.wait} ${__("min")}` : "—" }}</td>
							<td class="font-bold" :class="o.late ? 'text-red-600' : ''">{{ o.total != null ? `${o.total} ${__("min")}` : __("Not finished") }}</td>
						</tr>
					</tbody>
				</table>

				<template v-if="kview === 'sections'">
					<table class="tbl">
						<thead><tr><th>{{ __("Section") }}</th><th>{{ __("Branch") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Average") }}</th><th>{{ __("Longest") }}</th><th>{{ __("Late") }}</th></tr></thead>
						<tbody>
							<tr v-for="r in kt.sections" :key="`${r.label}-${r.branch}`"><td class="font-bold">{{ r.label }}</td><td class="text-xs">{{ r.branch }}</td><td>{{ r.count }}</td><td class="font-bold">{{ r.avg }} {{ __("min") }}</td><td>{{ r.max }} {{ __("min") }}</td><td :class="r.late ? 'text-red-600 font-bold' : ''">{{ r.late }}</td></tr>
						</tbody>
					</table>
					<table class="tbl">
						<thead><tr><th>{{ __("Branch") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Average") }}</th><th>{{ __("Longest") }}</th><th>{{ __("Late") }}</th></tr></thead>
						<tbody>
							<tr v-for="r in kt.branches" :key="r.branch"><td class="font-bold">{{ r.branch }}</td><td>{{ r.count }}</td><td class="font-bold">{{ r.avg }} {{ __("min") }}</td><td>{{ r.max }} {{ __("min") }}</td><td :class="r.late ? 'text-red-600 font-bold' : ''">{{ r.late }}</td></tr>
						</tbody>
					</table>
				</template>

				<table v-if="kview === 'items'" class="tbl">
					<thead><tr><th>{{ __("Item") }}</th><th>{{ __("Qty") }}</th><th>{{ __("Orders") }}</th><th>{{ __("Average") }}</th><th>{{ __("Longest") }}</th><th>{{ __("Late") }}</th></tr></thead>
					<tbody>
						<tr v-for="r in kt.items" :key="r.item"><td class="font-bold" dir="auto">{{ r.item }}</td><td>{{ r.qty }}</td><td>{{ r.count }}</td><td class="font-bold">{{ r.avg }} {{ __("min") }}</td><td>{{ r.max }} {{ __("min") }}</td><td :class="r.late ? 'text-red-600 font-bold' : ''">{{ r.late }}</td></tr>
					</tbody>
				</table>
				<p v-if="!kt.orders.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</section>
		</main>

		<div v-if="sheet" class="fixed inset-0 z-20 flex items-center justify-center bg-black/40 p-4" @click.self="sheet = null">
			<div class="max-h-[85vh] w-full max-w-md overflow-y-auto rounded-2xl bg-card p-4 text-sm">
				<div class="mb-2 flex items-center gap-2">
					<b dir="ltr">{{ sheet.receipt || sheet.name }}</b><span class="text-xs text-muted-foreground" dir="ltr">{{ sheet.time }}</span>
					<button class="ms-auto" @click="sheet = null">✕</button>
				</div>
				<div class="mb-2">{{ sheet.customer }}</div>
				<div v-for="(l, i) in sheet.lines" :key="i" class="flex justify-between border-b py-1">
					<span>{{ l.qty }} × {{ l.item_name }}</span><span>{{ money(l.amount) }}</span>
				</div>
				<div v-for="t in sheet.taxes" :key="t.name" class="flex justify-between py-1 text-muted-foreground"><span>{{ t.name }}</span><span>{{ money(t.amount) }}</span></div>
				<div v-if="sheet.discount" class="flex justify-between py-1 text-muted-foreground"><span>{{ __("Discount") }}</span><span>−{{ money(sheet.discount) }}</span></div>
				<div class="flex justify-between py-1 text-base font-bold"><span>{{ __("Total") }}</span><span>{{ money(sheet.total) }}</span></div>
				<div v-for="p in sheet.payments" :key="p.mode" class="flex justify-between text-xs text-muted-foreground"><span>{{ p.mode }}</span><span>{{ money(p.amount) }}</span></div>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
// Sales & profit: invoices, items (sales, cost, profit), profit and loss by branch, trend, kitchen tickets.
import { computed, onMounted, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";
import { canDo, loadJobAccess } from "@/composables/useJobAccess";

type Row = Record<string, any>;
const TABS: { id: string; label: string; icon: string; group?: string }[] = [
	{ id: "invoices", label: "Invoices", icon: "🧾" },
	{ id: "items", label: "Items: sales & profit", icon: "🍔" },
	{ id: "menu", label: "Menu: what sells and earns", icon: "⭐" },
	{ id: "peak", label: "Busy hours", icon: "🔥" },
	{ id: "kinds", label: "Order kinds", icon: "🛵" },
	{ id: "cashiers", label: "Cashiers", icon: "👤" },
	{ id: "pl", label: "Profit and loss", icon: "📊" },
	{ id: "trend", label: "Sales trend", icon: "📈" },
	{ id: "kitchen", label: "Kitchen times", icon: "⏱" },
	{ id: "copies", label: "Copies and opened invoices", icon: "📄" },
	{ id: "discounts", label: "Discounts", icon: "🏷" },
	{ id: "returned", label: "Returned delivery orders", icon: "↩" },
	{ id: "consumption", label: "Materials: recipes and counts", icon: "🧪", group: "ops" },
	{ id: "waste", label: "Waste", icon: "🗑", group: "ops" },
	{ id: "prices", label: "Purchase prices", icon: "💲", group: "ops" },
	{ id: "customers", label: "Customers", icon: "👥", group: "ops" },
	{ id: "delivery", label: "Delivery: zones and drivers", icon: "🛵", group: "ops" },
];
const GROUPS = [
	{ id: "sales", label: "Sales", icon: "📈" },
	{ id: "ops", label: "Operations", icon: "⚙️" },
];
const DELIV_PARTS = [
	{ id: "zones" as const, label: "By zone", icon: "🗺", col: "Zone" },
	{ id: "drivers" as const, label: "By driver", icon: "🛵", col: "Driver" },
];
const KVIEWS = [
	{ id: "orders", label: "Each order", icon: "🧾" },
	{ id: "sections", label: "Sections and branches", icon: "🍳" },
	{ id: "items", label: "Items", icon: "🍔" },
	{ id: "late", label: "Late", icon: "🔴" },
];
const PERIODS = [
	{ id: "today", label: "Today" },
	{ id: "yesterday", label: "Yesterday" },
	{ id: "week", label: "7 days" },
	{ id: "month", label: "This month" },
];
const COLORS = ["#2563eb", "#16a34a", "#ea580c", "#9333ea", "#dc2626", "#0891b2"];
// The local day (after midnight "today" is the new day, not yesterday in UTC).
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const params = new URLSearchParams(location.search);
// Tabs a job (made by the owner) doesn't include are hidden; the server checks again.
const TAB_PART: Record<string, string | string[]> = { invoices: "sales_reports", items: "sales_reports", menu: "sales_reports", peak: "sales_reports", kinds: "sales_reports", cashiers: "sales_reports", pl: "costs", trend: "sales_reports", kitchen: ["sales_reports", "kitchen_report"], copies: ["sales_reports", "shift_reports"], discounts: ["sales_reports", "shift_reports"], returned: ["sales_reports", "delivery"], consumption: ["stock_balance"], waste: ["stock_waste", "stock_balance"], prices: ["purchase_invoices", "supplier_statement", "costs"], customers: "sales_reports", delivery: ["sales_reports", "delivery"] };
const shownTabs = computed(() => TABS.filter((t) => canDo(TAB_PART[t.id])));

const tab = ref(TABS.some((t) => t.id === params.get("tab")) ? String(params.get("tab")) : "invoices");
const group = ref(TABS.find((t) => t.id === tab.value)?.group || "sales");
const groups = computed(() => GROUPS.filter((g) => shownTabs.value.some((t) => (t.group || "sales") === g.id)));
function setGroup(g: string) {
	group.value = g;
	const first = shownTabs.value.find((t) => (t.group || "sales") === g);
	if (first) setTab(first.id);
}
const cons = ref<{ rows: Row[]; costs: number; total: Row; negative: number }>({ rows: [], costs: 0, total: {}, negative: 0 });
const wasteR = ref<{ reasons: Row[]; materials: Row[]; docs: Row[]; total: number; costs: number }>({ reasons: [], materials: [], docs: [], total: 0, costs: 0 });
const prices = ref<{ rows: Row[]; lines: Row[] }>({ rows: [], lines: [] });
const priceItem = ref("");
const cust = ref<{ summary: Row; top: Row[]; lapsed: Row[] }>({ summary: {}, top: [], lapsed: [] });
const lapsedDays = ref(30);
const deliv = ref<{ zones: Row[]; drivers: Row[]; orders: number; amount: number }>({ zones: [], drivers: [], orders: 0, amount: 0 });
const num = (v: number) => Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 3 });
const branches = ref<string[]>([]);
const branch = ref("");
const period = ref("today");
const fromDate = ref(iso(new Date()));
const toDate = ref(iso(new Date()));
const search = ref("");
const inv = ref<{ rows: Row[]; total: number; count: number }>({ rows: [], total: 0, count: 0 });
const items = ref<{ rows: Row[]; total: number; cost: number; profit: number; hide_costs?: number }>({ rows: [], total: 0, cost: 0, profit: 0 });
const pl = ref<{ branches: Row[] }>({ branches: [] });
const trend = ref<{ days: string[]; series: { branch: string; values: number[] }[] }>({ days: [], series: [] });
const kt = ref<Row>({ summary: {}, orders: [], late: [], sections: [], branches: [], items: [] });
const kview = ref("orders");
const copies = ref<Row[]>([]);
const discounts = ref<Row[]>([]);
// The amount is in the details ("…: 25 (10.0%) — …").
const discountValue = (r: Row) => Number(String(r.details || "").match(/:\s*([\d.]+)\s*\(/)?.[1] || 0);
const returned = ref<Row[]>([]);
const returnedPending = ref(true);
const returnedBusy = ref(false);
const wasteQty = ref<Record<string, number>>({});

async function resolveReturned(r: Row, action: "Resold" | "Wasted") {
	const waste = (r.items || [])
		.map((it: Row) => ({ row: it.row, qty: Number(wasteQty.value[`${r.name}|${it.row}`]) || 0 }))
		.filter((w: Row) => w.qty > 0);
	if (action === "Wasted" && !waste.length) {
		error.value = __("Write the waste quantity of at least one item.");
		return;
	}
	returnedBusy.value = true;
	try {
		await call("xpos.api.delivery.resolve_returned", { invoice: r.name, action, waste: JSON.stringify(waste) });
		await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		returnedBusy.value = false;
	}
}
// ---- analysis tabs
const DAYS = ["Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];
const PEAK_METRICS = [
	{ id: "orders" as const, label: "Orders" },
	{ id: "amount" as const, label: "Sales" },
];
const KIND_ICON: Record<string, string> = { "Dine In": "🍽", Takeaway: "🥡", Delivery: "🛵", "Online delivery": "🌐", "Online pickup": "🌐🥡", "Phone pickup": "📞🥡" };
const CLASS_ICON: Record<string, string> = { Star: "⭐", Workhorse: "🐎", Puzzle: "🧩", Weak: "🔻", Popular: "🔥", Slow: "🐢" };
const CLASS_CHIP: Record<string, string> = { Star: "ok", Workhorse: "warn", Puzzle: "violet", Weak: "bad", Popular: "ok", Slow: "wait" };
const NOTE_TEXT: Record<string, string> = {
	price_changed: "The price was changed after these sales",
	price_varied: "Sold at more than one price in this period",
	no_recipe: "No recipe: no cost",
	cost_missing: "Cost incomplete (a material's stock is below zero or nothing was taken)",
};
const peakMetric = ref<"orders" | "amount">("orders");
const peak = ref<{ hours: number[]; days: { day: number; hours: Row[] }[]; by_hour: Row[]; period_days: number }>({ hours: [], days: [], by_hour: [], period_days: 1 });
const kinds = ref<{ rows: Row[]; branches: Row[] }>({ rows: [], branches: [] });
const cashiers = ref<{ rows: Row[]; drawer: number }>({ rows: [], drawer: 0 });
const menu = ref<{ rows: Row[]; costs: number; margin_line: number; counts: Record<string, number> }>({ rows: [], costs: 0, margin_line: 0, counts: {} });
const menuClass = ref("");
const menuClasses = computed(() => (menu.value.costs ? ["Star", "Workhorse", "Puzzle", "Weak"] : ["Popular", "Slow"]));
const shownMenu = computed(() => menu.value.rows.filter((r) => !menuClass.value || r.class === menuClass.value));
const peakMax = computed(() => Math.max(1, ...peak.value.days.flatMap((d) => d.hours.map((c) => Number(c[peakMetric.value]) || 0))));
const peakMaxHour = computed(() => Math.max(1, ...peak.value.by_hour.map((h) => h.orders)));
const peakTop = computed(() => {
	let best: { day: number; hour: number; v: number } | null = null;
	for (const d of peak.value.days) for (const c of d.hours) if (c[peakMetric.value] && (!best || c[peakMetric.value] > best.v)) best = { day: d.day, hour: c.hour, v: c[peakMetric.value] };
	return best;
});
const heat = (v: number) => (v ? `hsl(var(--primary) / ${(0.12 + (0.83 * v) / peakMax.value).toFixed(2)})` : "hsl(var(--muted) / .5)");
const heatDark = (v: number) => v / peakMax.value > 0.5;
const hourLabel = (h: number) => {
	const t = h % 12 || 12;
	return `${t}${h < 12 ? __("am") : __("pm")}`;
};

const lateMin = ref<number | null>(null);
const sheet = ref<Row | null>(null);
const error = ref("");

const money = (v: number) => Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 2 });
const short = (v: number) => (v >= 1000 ? `${Math.round(v / 100) / 10}k` : String(Math.round(v)));

const W = 900;
const H = 240;
const P = 40;
const maxV = computed(() => Math.max(1, ...trend.value.series.flatMap((s) => s.values)) * 1.1);
const x = (j: number) => P + 8 + (j * (W - P - 24)) / Math.max(1, trend.value.days.length - 1);
const y = (v: number) => 8 + (1 - v / maxV.value) * (H - 30);
const labelEvery = computed(() => Math.max(1, Math.ceil(trend.value.days.length / 12)));

function setPeriod(p: string) {
	period.value = p;
	const now = new Date();
	if (p === "today") fromDate.value = toDate.value = iso(now);
	if (p === "yesterday") fromDate.value = toDate.value = iso(new Date(Date.now() - 864e5));
	if (p === "week") {
		fromDate.value = iso(new Date(Date.now() - 6 * 864e5));
		toDate.value = iso(now);
	}
	if (p === "month") {
		fromDate.value = iso(new Date(now.getFullYear(), now.getMonth(), 1, 12));
		toDate.value = iso(now);
	}
	void load();
}
function setTab(t: string) {
	tab.value = t;
	if (["trend", "peak", "menu", "consumption", "waste", "prices", "customers", "delivery"].includes(t) && ["today", "yesterday"].includes(period.value)) setPeriod("month");
	else void load();
}

async function load() {
	error.value = "";
	const args = { branch: branch.value || null, from_date: fromDate.value, to_date: toDate.value };
	try {
		if (tab.value === "invoices") inv.value = (await call<typeof inv.value>("xpos.api.reports_simple.get_invoices", { ...args, search: search.value })) || inv.value;
		if (tab.value === "items") items.value = (await call<typeof items.value>("xpos.api.reports_simple.get_items", args)) || items.value;
		if (tab.value === "consumption") cons.value = (await call<typeof cons.value>("xpos.api.ops_reports.get_consumption", args)) || cons.value;
		if (tab.value === "waste") wasteR.value = (await call<typeof wasteR.value>("xpos.api.ops_reports.get_waste", args)) || wasteR.value;
		if (tab.value === "prices") prices.value = (await call<typeof prices.value>("xpos.api.ops_reports.get_purchase_prices", args)) || prices.value;
		if (tab.value === "customers") cust.value = (await call<typeof cust.value>("xpos.api.ops_reports.get_customers", { ...args, lapsed_days: lapsedDays.value })) || cust.value;
		if (tab.value === "delivery") deliv.value = (await call<typeof deliv.value>("xpos.api.ops_reports.get_delivery", args)) || deliv.value;
		if (tab.value === "peak") peak.value = (await call<typeof peak.value>("xpos.api.sales_analysis.get_peak_hours", args)) || peak.value;
		if (tab.value === "kinds") kinds.value = (await call<typeof kinds.value>("xpos.api.sales_analysis.get_order_kinds", args)) || kinds.value;
		if (tab.value === "cashiers") cashiers.value = (await call<typeof cashiers.value>("xpos.api.sales_analysis.get_cashiers", args)) || cashiers.value;
		if (tab.value === "menu") menu.value = (await call<typeof menu.value>("xpos.api.sales_analysis.get_menu_engineering", args)) || menu.value;
		if (tab.value === "pl") pl.value = (await call<typeof pl.value>("xpos.api.reports_simple.get_profit_and_loss", { from_date: fromDate.value, to_date: toDate.value })) || pl.value;
		if (tab.value === "trend") trend.value = (await call<typeof trend.value>("xpos.api.reports_simple.get_trend", { from_date: fromDate.value, to_date: toDate.value })) || trend.value;
		if (tab.value === "copies") copies.value = (await call<Row[]>("xpos.api.cashier_invoices.print_log", args)) || [];
		if (tab.value === "discounts") discounts.value = (await call<Row[]>("xpos.api.cashier_invoices.print_log", { ...args, kind: "Discount" })) || [];
		if (tab.value === "returned")
			returned.value =
				(await call<Row[]>("xpos.api.delivery.get_returned_orders", {
					branch: branch.value || null,
					pending_only: returnedPending.value ? 1 : 0,
					from_date: returnedPending.value ? null : fromDate.value,
					to_date: returnedPending.value ? null : toDate.value,
				})) || [];
		if (tab.value === "kitchen") {
			kt.value = (await call<Row>("xpos.api.reports_simple.get_kitchen_times", { ...args, late_minutes: lateMin.value || null })) || kt.value;
			lateMin.value = kt.value.late_minutes || lateMin.value;
		}
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

async function openInvoice(name: string) {
	try {
		sheet.value = (await call<Row>("xpos.api.reports_simple.get_invoice", { name })) || null;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}

onMounted(async () => {
	await loadJobAccess();
	if (!shownTabs.value.some((t) => t.id === tab.value) && shownTabs.value[0]) tab.value = shownTabs.value[0].id;
	try {
		branches.value = ((await call<Row>("xpos.api.reports_simple.get_report_context")) || {}).branches || [];
		group.value = shownTabs.value.find((t) => t.id === tab.value)?.group || "sales";
		if (["trend", "peak", "menu", "consumption", "waste", "prices", "customers", "delivery"].includes(tab.value)) setPeriod("month");
		else await load();
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
});
</script>

<style scoped>
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; background: hsl(var(--card)); }
</style>
