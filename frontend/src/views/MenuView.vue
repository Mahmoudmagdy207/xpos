<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-background text-foreground" dir="rtl">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="text-lg font-extrabold">🍽️ {{ __("Menu") }}</div>
			<nav class="flex gap-1 rounded-xl bg-muted p-1 text-sm">
				<button class="rounded-lg px-3 py-1.5 font-semibold" :class="tab === 'items' ? 'bg-card text-primary shadow' : 'text-muted-foreground'" @click="tab = 'items'">
					{{ __("Menu items") }}
				</button>
				<button v-if="canDo('menu_modifiers')" class="rounded-lg px-3 py-1.5 font-semibold" :class="tab === 'extras' ? 'bg-card text-primary shadow' : 'text-muted-foreground'" @click="tab = 'extras'">
					{{ __("Extras") }}
				</button>
				<button class="rounded-lg px-3 py-1.5 font-semibold" :class="tab === 'categories' ? 'bg-card text-primary shadow' : 'text-muted-foreground'" @click="openCategories">
					{{ __("Categories") }}
				</button>
			</nav>
			<span v-if="!data.can_edit" class="text-xs text-muted-foreground">👁 {{ __("Only the owner changes the menu.") }}</span>
		</header>

		<p v-if="error" class="mx-4 mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">{{ error }}</p>

		<!-- Menu items: list on one side, the item on the other -->
		<div v-if="tab === 'items'" class="flex min-h-0 flex-1">
			<aside class="flex w-80 flex-none flex-col border-e border-border bg-card/50">
				<div class="space-y-2 p-3">
					<!-- Items taken off the menu are kept apart, so the list holds only what is sold. -->
					<div class="flex gap-1 rounded-lg bg-muted p-1 text-xs">
						<button class="flex-1 rounded-md px-2 py-1 font-semibold" :class="!showStopped ? 'bg-card text-primary shadow' : 'text-muted-foreground'" data-testid="menu-active-tab" @click="showStopped = false">
							{{ __("On the menu") }} ({{ activeCount }})
						</button>
						<button class="flex-1 rounded-md px-2 py-1 font-semibold" :class="showStopped ? 'bg-card text-primary shadow' : 'text-muted-foreground'" data-testid="menu-stopped-tab" @click="showStopped = true">
							⏸ {{ __("Stopped") }} ({{ stoppedCount }})
						</button>
					</div>
					<input v-model.trim="search" class="field w-full" :placeholder="__('Search')" />
					<div class="flex items-center gap-2">
						<select v-model="groupFilter" class="field flex-1">
							<option value="">{{ __("All categories") }}</option>
							<option v-for="g in usedGroups" :key="g" :value="g">{{ g }}</option>
						</select>
						<button v-if="can('items')" class="btn-primary !px-3 !py-1.5 text-sm" data-testid="menu-new" @click="newItem">＋ {{ __("New") }}</button>
					</div>
				</div>
				<div class="flex-1 overflow-y-auto px-2 pb-24">
					<template v-for="g in listGroups" :key="g">
						<div class="px-2 pt-3 text-xs font-bold text-muted-foreground">{{ g }}</div>
						<button
							v-for="it in listItems.filter((x) => x.group === g)"
							:key="it.item"
							class="flex w-full items-center gap-2 rounded-lg p-2 text-start text-sm hover:bg-muted"
							:class="[form.item === it.item ? 'bg-primary/10 ring-1 ring-primary' : '', it.disabled ? 'opacity-50' : '']"
							@click="openItem(it.item)"
						>
							<img v-if="it.image" :src="it.image" class="h-9 w-9 flex-none rounded-md object-cover" alt="" />
							<div v-else class="flex h-9 w-9 flex-none items-center justify-center rounded-md bg-muted">🍽️</div>
							<span class="flex-1 truncate">{{ it.item_name }}</span>
							<span class="text-xs font-semibold">{{ money(it.price) }}</span>
							<span v-if="!it.has_recipe && !showStopped" :title="__('No recipe')" class="text-xs">⚠️</span>
							<span
								v-if="showStopped && can('items')"
								role="button"
								class="rounded border border-emerald-300 bg-emerald-50 px-1.5 py-0.5 text-[11px] font-semibold text-emerald-700 hover:bg-emerald-100"
								data-testid="menu-restore"
								@click.stop="restore(it)"
							>
								↩ {{ __("Bring back") }}
							</span>
						</button>
					</template>
				</div>
			</aside>

			<main class="min-w-0 flex-1 overflow-y-auto p-4 pb-24">
				<p v-if="!form.item_name && !form.isNew" class="mt-10 text-center text-muted-foreground">{{ __("Choose an item from the list, or add a new one.") }}</p>
				<div v-else class="mx-auto max-w-3xl space-y-4">
					<div class="card flex flex-wrap items-start gap-4">
						<label class="group relative flex h-32 w-32 flex-none cursor-pointer items-center justify-center overflow-hidden rounded-xl bg-muted">
							<img v-if="form.image" :src="form.image" class="h-full w-full object-cover" alt="" />
							<span v-else class="text-center text-xs text-muted-foreground">📷<br />{{ __("Picture") }}</span>
							<input v-if="can('items')" type="file" accept="image/*" class="hidden" :disabled="!form.item" @change="onPicture" />
							<span v-if="can('items') && form.item" class="absolute inset-x-0 bottom-0 bg-black/50 py-0.5 text-center text-[11px] text-white opacity-0 group-hover:opacity-100">{{ __("Change") }}</span>
						</label>
						<div class="grid min-w-64 flex-1 gap-2 sm:grid-cols-2">
							<label class="col sm:col-span-2">{{ __("Name") }}<input v-model.trim="form.item_name" class="field" :disabled="!can('items')" /></label>
							<label class="col">{{ __("Category") }}
								<input v-model.trim="form.group" list="menu-groups" class="field" :disabled="!can('items')" :placeholder="__('Choose or write a new one')" />
								<datalist id="menu-groups"><option v-for="g in data.groups" :key="g" :value="g" /></datalist>
							</label>
							<label class="col">{{ __("Price") }}<input v-model.number="form.price" type="number" min="0" step="any" class="field" :disabled="!can('prices')" /></label>
							<label class="col sm:col-span-2">{{ __("Description (optional)") }}<input v-model.trim="form.description" class="field" :disabled="!can('items')" /></label>
							<label class="flex items-center gap-2 text-sm"><input v-model="form.active" type="checkbox" :disabled="!can('items')" /> {{ __("On the menu (the cashiers can sell it)") }}</label>
						</div>
					</div>

					<p v-if="data.scope?.length" class="rounded-lg bg-muted p-2 text-xs">🏪 {{ __("Your changes stay in") }}: <b>{{ data.scope.join("، ") }}</b> — {{ __("the price is your branch's price, and turning an item off stops it in your branch only.") }}</p>
					<div v-if="(data.branches || []).length > 1 && !data.scope?.length" class="card space-y-2">
						<b class="text-sm">🏪 {{ __("A different price in a branch") }}</b>
						<p class="text-xs text-muted-foreground">{{ __("The other branches sell at the price above.") }}</p>
						<div v-for="(bp, i) in form.branch_prices" :key="i" class="flex flex-wrap items-center gap-2">
							<select v-model="bp.branch" class="field w-auto" :disabled="!can('prices')">
								<option v-for="b in data.branches" :key="b" :value="b" :disabled="form.branch_prices.some((x, j) => j !== i && x.branch === b)">{{ b }}</option>
							</select>
							<input v-model.number="bp.price" type="number" min="0" step="any" class="field w-28" :disabled="!can('prices')" />
							<button v-if="can('prices')" class="btn-ghost !py-1 text-xs text-red-600" @click="form.branch_prices.splice(i, 1)">✕</button>
						</div>
						<button v-if="can('prices') && form.branch_prices.length < data.branches.length" class="btn-ghost !py-1 text-xs" @click="addBranchPrice">＋ {{ __("Price for a branch") }}</button>
					</div>

					<div class="card space-y-2">
						<b class="text-sm">🧂 {{ __("Extras the cashier asks for") }}</b>
						<div class="flex flex-wrap gap-2">
							<label
								v-for="m in data.modifier_groups"
								:key="m.name"
								class="flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1 text-sm"
								:class="form.modifiers.includes(m.name) ? 'border-primary bg-primary/10 text-primary' : 'border-border'"
							>
								<input v-model="form.modifiers" type="checkbox" :value="m.name" class="hidden" :disabled="!can('items')" />
								{{ form.modifiers.includes(m.name) ? "✓" : "" }} {{ m.group_name }}
							</label>
						</div>
						<p v-if="!data.modifier_groups.length" class="text-xs text-muted-foreground">{{ __("No extras yet: add them from the Extras tab.") }}</p>
					</div>

					<div class="card space-y-2">
						<div class="flex items-center gap-2">
							<b class="text-sm">🥘 {{ __("Recipe: the materials one portion uses") }}</b>
							<span v-if="data.show_costs !== false" class="ms-auto text-sm">{{ __("Cost") }}: <b>{{ money(recipeCost) }}</b></span>
							<span v-if="form.price && data.show_costs !== false" class="rounded-full px-2 py-0.5 text-xs font-bold" :class="margin >= 60 ? 'bg-green-100 text-green-800' : margin >= 40 ? 'bg-amber-100 text-amber-800' : 'bg-red-100 text-red-800'">
								{{ __("Profit") }} {{ margin }}%
							</span>
						</div>
						<table class="tbl">
							<thead><tr><th>{{ __("Material") }}</th><th>{{ __("Quantity") }}</th><th>{{ __("Cost") }}</th><th></th></tr></thead>
							<tbody>
								<tr v-for="(r, i) in form.recipe" :key="i">
									<td>
										<input v-model="r.label" list="menu-materials" class="field w-full" :disabled="!can('recipes')" :placeholder="__('Type to search')" @change="pickMaterial(r)" />
									</td>
									<td class="whitespace-nowrap">
										<input v-model.number="r.qty" type="number" min="0" step="any" class="field w-24" :disabled="!can('recipes')" />
										<span class="ms-1 text-xs text-muted-foreground">{{ materialOf(r.item)?.uom }}</span>
									</td>
									<td class="text-sm">{{ money((r.qty || 0) * (materialOf(r.item)?.rate || 0)) }}</td>
									<td><button v-if="can('recipes')" class="text-red-600" @click="form.recipe.splice(i, 1)">✕</button></td>
								</tr>
							</tbody>
						</table>
						<datalist id="menu-materials"><option v-for="m in data.materials" :key="m.item" :value="matLabel(m)" /></datalist>
						<div class="flex flex-wrap items-start gap-2">
							<button v-if="can('recipes')" class="btn-ghost" @click="form.recipe.push({ label: '', item: '', qty: null })">＋ {{ __("Add a material") }}</button>
							<MaterialQuickAdd v-if="can('recipes')" @added="onNewMaterial" />
						</div>
						<p v-if="!form.recipe.length" class="text-xs text-amber-700">⚠️ {{ __("No recipe: selling it won't take anything from the store.") }}</p>
					</div>

					<div v-if="data.can_edit" class="flex items-center gap-3">
						<button class="btn-primary" :disabled="busy || !form.item_name || !form.group" data-testid="menu-save" @click="saveItem">{{ __("Save") }}</button>
						<span v-if="saved" class="text-sm text-green-700">✓ {{ __("Saved") }}</span>
					</div>
				</div>
			</main>
		</div>

		<!-- Extras groups -->
		<div v-if="tab === 'extras'" class="flex min-h-0 flex-1">
			<aside class="w-72 flex-none overflow-y-auto border-e border-border bg-card/50 p-3 pb-24">
				<button v-if="can('modifiers')" class="btn-primary mb-2 w-full !py-1.5 text-sm" @click="newGroup">＋ {{ __("New extras group") }}</button>
				<button
					v-for="m in data.modifier_groups"
					:key="m.name"
					class="block w-full rounded-lg p-2 text-start text-sm hover:bg-muted"
					:class="grp.name === m.name ? 'bg-primary/10 ring-1 ring-primary' : ''"
					@click="openGroup(m.name)"
				>
					{{ m.group_name }}
				</button>
			</aside>
			<main class="min-w-0 flex-1 overflow-y-auto p-4 pb-24">
				<p v-if="!grp.name && !grp.isNew" class="mt-10 text-center text-muted-foreground">{{ __("Choose a group, or add a new one (Size, Sauces, Remove...).") }}</p>
				<div v-else class="mx-auto max-w-2xl space-y-3">
					<div class="card grid gap-2 sm:grid-cols-3">
						<label class="col sm:col-span-3">{{ __("Group name") }}<input v-model.trim="grp.group_name" class="field" :disabled="!can('modifiers')" /></label>
						<label class="col">{{ __("Must choose at least") }}<input v-model.number="grp.min_select" type="number" min="0" class="field" :disabled="!can('modifiers')" /></label>
						<label class="col">{{ __("Can choose up to") }}<input v-model.number="grp.max_select" type="number" min="0" class="field" :disabled="!can('modifiers')" /></label>
						<p class="text-xs text-muted-foreground sm:col-span-3">{{ __("0 and 0: optional, as many as they like. 1 and 1: must pick exactly one (like a size).") }}</p>
					</div>
					<table class="tbl">
						<thead><tr><th>{{ __("Choice") }}</th><th>{{ __("Extra price") }}</th><th>{{ __("Default") }}</th><th></th></tr></thead>
						<tbody>
							<tr v-for="(o, i) in grp.options" :key="i">
								<td><input v-model.trim="o.option_name" class="field w-full" :disabled="!can('modifiers')" /></td>
								<td><input v-model.number="o.price" type="number" min="0" step="any" class="field w-28" :disabled="!can('modifiers')" /></td>
								<td><input v-model="o.is_default" type="checkbox" :true-value="1" :false-value="0" :disabled="!can('modifiers')" /></td>
								<td><button v-if="can('modifiers')" class="text-red-600" @click="grp.options.splice(i, 1)">✕</button></td>
							</tr>
						</tbody>
					</table>
					<button v-if="can('modifiers')" class="btn-ghost" @click="grp.options.push({ option_name: '', price: 0, item: '', is_default: 0 })">＋ {{ __("Add a choice") }}</button>
					<p v-if="grp.used_by?.length" class="text-xs text-muted-foreground">{{ __("Used by {0} items", [grp.used_by.length]) }}</p>
					<div v-if="can('modifiers')" class="flex items-center gap-3">
						<button class="btn-primary" :disabled="busy || !grp.group_name" @click="saveGroup">{{ __("Save") }}</button>
						<span v-if="saved" class="text-sm text-green-700">✓ {{ __("Saved") }}</span>
					</div>
				</div>
			</main>
		</div>

		<!-- The cashier's category buttons: picture, order, shown or not -->
		<div v-if="delCat" class="fixed inset-0 z-30 flex items-center justify-center bg-black/40 p-4" @click.self="delCat = null">
			<div class="w-full max-w-sm space-y-3 rounded-2xl bg-card p-4 text-sm">
				<b>🗑 {{ __("Delete the category {0}?", [delCat.name]) }}</b>
				<template v-if="delCat.items">
					<p class="text-muted-foreground">{{ __("Its {0} items move to:", [String(delCat.items)]) }}</p>
					<select v-model="delCat.to" class="field w-full">
						<option value="">{{ __("Choose the category") }}</option>
						<option v-for="c in cats.filter((x) => x.name !== delCat!.name)" :key="c.name" :value="c.name">{{ c.name }}</option>
					</select>
				</template>
				<div class="flex gap-2">
					<button class="btn-primary !bg-red-600" :disabled="catBusy || (delCat.items > 0 && !delCat.to)" @click="deleteCat">{{ __("Delete") }}</button>
					<button class="btn-ghost" @click="delCat = null">{{ __("Cancel") }}</button>
				</div>
			</div>
		</div>

		<div v-if="tab === 'categories'" class="flex-1 overflow-y-auto p-4 pb-24">
			<div class="mx-auto max-w-2xl space-y-2">
				<p class="text-sm text-muted-foreground">{{ __("These are the buttons above the items on the cashier. Put the most used first, and add a picture to make them easy to find.") }}</p>
				<form v-if="can('items')" class="flex gap-2" data-testid="cat-new" @submit.prevent="addCat">
					<input v-model.trim="newCat" class="field flex-1" :placeholder="__('New category name')" />
					<button class="btn-primary !py-1.5 text-sm" :disabled="!newCat || catBusy">＋ {{ __("New category") }}</button>
				</form>
				<div v-for="(c, i) in cats" :key="c.name" class="flex items-center gap-3 rounded-2xl border border-border bg-card p-2" :class="c.hidden ? 'opacity-50' : ''">
					<label class="relative flex h-14 w-14 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-xl bg-muted text-xl font-extrabold" :class="can('items') ? '' : 'pointer-events-none'">
						<img v-if="c.image" :src="c.image" class="h-full w-full object-cover" alt="" />
						<span v-else>{{ c.name.charAt(0) }}</span>
						<input type="file" accept="image/*" class="hidden" :disabled="!can('items')" @change="onCategoryPicture(c, $event)" />
					</label>
					<div class="min-w-0 flex-1">
						<b class="block truncate">{{ c.name }}</b>
						<span class="text-xs text-muted-foreground">{{ c.items }} {{ __("items") }} · {{ can("items") ? __("tap the picture to change it") : "" }}</span>
					</div>
					<template v-if="can('items')">
						<button class="btn-ghost !px-2 !py-1" :disabled="i === 0" @click="moveCat(i, -1)">▲</button>
						<button class="btn-ghost !px-2 !py-1" :disabled="i === cats.length - 1" @click="moveCat(i, 1)">▼</button>
						<label class="flex items-center gap-1 text-xs"><input type="checkbox" :checked="!c.hidden" @change="c.hidden = c.hidden ? 0 : 1; saveCats()" /> {{ __("On the cashier") }}</label>
						<button class="btn-ghost !px-2 !py-1" :title="__('Rename')" @click="renameCat(c)">✏️</button>
						<button class="btn-ghost !px-2 !py-1 text-red-600" :title="__('Delete')" @click="delCat = { name: c.name, items: c.items, to: '' }">🗑</button>
					</template>
				</div>
				<p v-if="!cats.length" class="text-sm text-muted-foreground">{{ __("Nothing yet.") }}</p>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
// The simple menu: items (price, picture, extras, recipe) and the extras groups.
import { computed, onMounted, reactive, ref } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";
import { canDo, loadJobAccess } from "@/composables/useJobAccess";
import MaterialQuickAdd, { type NewMaterial } from "@/components/MaterialQuickAdd.vue";

interface Material { item: string; item_name: string; uom: string; rate: number }
interface MenuItem { item: string; item_name: string; group: string; image: string; disabled: number; price: number; cost: number; has_recipe: boolean }
interface RecipeLine { label: string; item: string; qty: number | null }
type Row = Record<string, any>;

const startTab = new URLSearchParams(location.search).get("tab");
const tab = ref<"items" | "extras" | "categories">(startTab === "extras" ? "extras" : startTab === "categories" ? "categories" : "items");
type Cat = { name: string; image: string; order: number; hidden: number; items: number };
const cats = ref<Cat[]>([]);
async function openCategories() {
	tab.value = "categories";
	try {
		cats.value = (await call<Cat[]>("xpos.api.menu_simple.get_categories")) || [];
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}
const newCat = ref("");
const catBusy = ref(false);
const delCat = ref<{ name: string; items: number; to: string } | null>(null);
async function catCall(method: string, args: Record<string, unknown>) {
	catBusy.value = true;
	error.value = "";
	try {
		cats.value = (await call<Cat[]>(`xpos.api.menu_simple.${method}`, args)) || cats.value;
		return true;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
		return false;
	} finally {
		catBusy.value = false;
	}
}
async function addCat() {
	if (await catCall("add_category", { name: newCat.value })) newCat.value = "";
}
async function renameCat(c: Cat) {
	const name = (prompt(__("New name"), c.name) || "").trim();
	if (name && name !== c.name) await catCall("rename_category", { name: c.name, new_name: name });
}
async function deleteCat() {
	if (!delCat.value) return;
	if (await catCall("delete_category", { name: delCat.value.name, move_to: delCat.value.to || null })) delCat.value = null;
}

async function saveCats() {
	try {
		cats.value =
			(await call<Cat[]>("xpos.api.menu_simple.save_categories", {
				rows: JSON.stringify(cats.value.map((c) => ({ name: c.name, hidden: c.hidden }))),
			})) || cats.value;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}
function moveCat(i: number, step: number) {
	const list = [...cats.value];
	const [c] = list.splice(i, 1);
	list.splice(i + step, 0, c);
	cats.value = list;
	void saveCats();
}
async function onCategoryPicture(c: Cat, ev: Event) {
	const file = (ev.target as HTMLInputElement).files?.[0];
	if (!file) return;
	try {
		const r = await call<{ image: string }>("xpos.api.menu_simple.upload_category_image", { group: c.name, data_url: await shrink(file) });
		c.image = r?.image || c.image;
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	}
}
const data = ref<{
	can_edit: boolean;
	can?: Record<string, boolean>;
	show_costs?: boolean;
	scope?: string[] | null;
	groups: string[];
	items: MenuItem[];
	materials: Material[];
	modifier_groups: Row[];
	branches: string[];
}>({
	can_edit: false,
	branches: [],
	groups: [],
	items: [],
	materials: [],
	modifier_groups: [],
});
const search = ref("");
const groupFilter = ref("");
const busy = ref(false);
const saved = ref(false);
const error = ref("");

const emptyForm = () => ({
	isNew: false,
	item: "",
	item_name: "",
	group: "",
	price: 0 as number,
	description: "",
	image: "",
	active: true,
	modifiers: [] as string[],
	recipe: [] as RecipeLine[],
	branch_prices: [] as { branch: string; price: number }[],
});
const form = reactive(emptyForm());
const grp = reactive<Row>({ name: "", isNew: false, group_name: "", min_select: 0, max_select: 0, options: [], used_by: [] });

const money = (v: number) => Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 2 });
const matLabel = (m: Material) => `${m.item_name} — ${m.item}`;
const materialOf = (code: string) => data.value.materials.find((m) => m.item === code);
const showStopped = ref(false);
const activeCount = computed(() => data.value.items.filter((i) => !i.disabled).length);
const stoppedCount = computed(() => data.value.items.filter((i) => i.disabled).length);
const shown = computed(() => data.value.items.filter((i) => !!i.disabled === showStopped.value));
const usedGroups = computed(() => [...new Set(shown.value.map((i) => i.group))].sort());
const listItems = computed(() => {
	const q = search.value.toLowerCase();
	return shown.value.filter((i) => (!q || i.item_name.toLowerCase().includes(q)) && (!groupFilter.value || i.group === groupFilter.value));
});
/** A stopped item back on the menu (the cashiers can sell it again). */
async function restore(it: MenuItem) {
	try {
		await call("xpos.api.menu_simple.set_item_active", { item: it.item, active: 1 });
		it.disabled = 0;
		flash();
	} catch (e) {
		fail(e);
	}
}
const listGroups = computed(() => [...new Set(listItems.value.map((i) => i.group))]);
const recipeCost = computed(() => form.recipe.reduce((a, r) => a + (r.qty || 0) * (materialOf(r.item)?.rate || 0), 0));
const margin = computed(() => (form.price ? Math.round(((form.price - recipeCost.value) / form.price) * 100) : 0));

function fail(e: unknown) {
	error.value = e instanceof Error ? e.message : String(e);
}
function flash() {
	saved.value = true;
	setTimeout(() => (saved.value = false), 2500);
}
function onNewMaterial(m: NewMaterial) {
	data.value.materials.push({ item: m.item, item_name: m.item_name, uom: m.uom, rate: 0 } as Material);
	let row = form.recipe.find((r) => !r.item);
	if (!row) {
		form.recipe.push({ label: "", item: "", qty: null });
		row = form.recipe[form.recipe.length - 1];
	}
	row.item = m.item;
	row.label = `${m.item_name} — ${m.item}`;
}
function pickMaterial(r: RecipeLine) {
	const m = data.value.materials.find((x) => matLabel(x) === r.label || x.item === r.label || x.item_name === r.label);
	r.item = m?.item || "";
	if (m) r.label = matLabel(m);
}

async function loadMenu() {
	data.value = (await call<typeof data.value>("xpos.api.menu_simple.get_menu")) || data.value;
}
function fillForm(d: Row) {
	Object.assign(form, emptyForm(), {
		item: d.item,
		item_name: d.item_name,
		group: d.group,
		price: d.price,
		description: d.description || "",
		image: d.image || "",
		active: !d.disabled,
		modifiers: [...(d.modifiers || [])],
		recipe: (d.recipe || []).map((r: Row) => ({ label: `${r.item_name} — ${r.item}`, item: r.item, qty: r.qty })),
		branch_prices: (d.branch_prices || []).map((r: Row) => ({ branch: r.branch, price: r.price })),
	});
}
async function openItem(item: string) {
	error.value = "";
	try {
		fillForm((await call<Row>("xpos.api.menu_simple.get_item", { item })) || {});
	} catch (e) {
		fail(e);
	}
}
/** May this user change that part of the menu (items, prices, recipes, modifiers)? */
const can = (part: string) => (data.value.can ? !!data.value.can[part] : data.value.can_edit);

function addBranchPrice() {
	const free = (data.value.branches || []).find((b: string) => !form.branch_prices.some((x) => x.branch === b));
	if (free) form.branch_prices.push({ branch: free, price: form.price || 0 });
}
function newItem() {
	Object.assign(form, emptyForm(), { isNew: true, group: groupFilter.value, recipe: [{ label: "", item: "", qty: null }] });
}
async function saveItem() {
	busy.value = true;
	error.value = "";
	try {
		const d = await call<Row>("xpos.api.menu_simple.save_item", {
			data: JSON.stringify({
				item: form.item || null,
				item_name: form.item_name,
				group: form.group,
				price: form.price || 0,
				description: form.description,
				disabled: form.active ? 0 : 1,
				modifiers: form.modifiers,
				recipe: form.recipe.filter((r) => r.item).map((r) => ({ item: r.item, qty: r.qty || 0 })),
				branch_prices: form.branch_prices.filter((r) => r.branch),
			}),
		});
		fillForm(d || {});
		await loadMenu();
		flash();
	} catch (e) {
		fail(e);
	} finally {
		busy.value = false;
	}
}

/** Shrink the picture in the browser (max 600 px) before sending it. */
function shrink(file: File): Promise<string> {
	return new Promise((resolve, reject) => {
		const img = new Image();
		img.onload = () => {
			const scale = Math.min(1, 600 / Math.max(img.width, img.height));
			const c = document.createElement("canvas");
			c.width = Math.round(img.width * scale);
			c.height = Math.round(img.height * scale);
			c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height);
			resolve(c.toDataURL("image/jpeg", 0.82));
		};
		img.onerror = reject;
		img.src = URL.createObjectURL(file);
	});
}
async function onPicture(ev: Event) {
	const file = (ev.target as HTMLInputElement).files?.[0];
	if (!file || !form.item) return;
	busy.value = true;
	try {
		const r = await call<{ image: string }>("xpos.api.menu_simple.upload_image", { item: form.item, data_url: await shrink(file) });
		form.image = r.image;
		await loadMenu();
	} catch (e) {
		fail(e);
	} finally {
		busy.value = false;
	}
}

async function openGroup(name: string) {
	error.value = "";
	try {
		Object.assign(grp, { isNew: false }, (await call<Row>("xpos.api.menu_simple.get_modifier_group", { name })) || {});
	} catch (e) {
		fail(e);
	}
}
function newGroup() {
	Object.assign(grp, { name: "", isNew: true, group_name: "", min_select: 0, max_select: 0, options: [{ option_name: "", price: 0, item: "", is_default: 0 }], used_by: [] });
}
async function saveGroup() {
	busy.value = true;
	error.value = "";
	try {
		const d = await call<Row>("xpos.api.menu_simple.save_modifier_group", {
			data: JSON.stringify({ name: grp.name || null, group_name: grp.group_name, min_select: grp.min_select, max_select: grp.max_select, options: grp.options }),
		});
		Object.assign(grp, { isNew: false }, d || {});
		await loadMenu();
		flash();
	} catch (e) {
		fail(e);
	} finally {
		busy.value = false;
	}
}

onMounted(async () => {
	await loadJobAccess();
	if (tab.value === "extras" && !canDo("menu_modifiers")) tab.value = "items";
	if (tab.value === "categories") void openCategories();
	try {
		await loadMenu();
	} catch (e) {
		fail(e);
	}
});
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 10px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; }
.field:disabled { opacity: 0.8; }
.col { display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: hsl(var(--muted-foreground)); }
.col .field { color: hsl(var(--foreground)); }
.btn-primary { border-radius: 12px; background: hsl(var(--primary)); color: hsl(var(--primary-foreground)); padding: 9px 18px; font-weight: 700; font-size: 15px; }
.btn-primary:disabled { opacity: 0.45; }
.btn-ghost { border: 1px solid hsl(var(--border)); border-radius: 10px; padding: 6px 12px; font-size: 13px; background: hsl(var(--card)); }
.card { border: 1px solid hsl(var(--border)); border-radius: 14px; background: hsl(var(--card)); padding: 12px 14px; }
.tbl { width: 100%; font-size: 14px; border-collapse: collapse; }
.tbl th { text-align: start; font-size: 12px; color: hsl(var(--muted-foreground)); padding: 6px; border-bottom: 1px solid hsl(var(--border)); }
.tbl td { padding: 5px 6px; border-bottom: 1px solid hsl(var(--border)); }
</style>
