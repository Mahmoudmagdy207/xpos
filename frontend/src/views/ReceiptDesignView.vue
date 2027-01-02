<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground antialiased">
		<header class="flex flex-none items-center gap-2 border-b border-border bg-card px-3 py-2 sm:px-5">
			<router-link
				v-if="!isEmbedded()"
				to="/pos"
				class="flex items-center gap-2 rounded-lg px-2 py-1 text-sm font-medium text-muted-foreground hover:bg-muted no-underline"
			>
				<ArrowLeft class="h-4 w-4 rtl:rotate-180" />
				{{ __("POS") }}
			</router-link>
			<div class="flex items-center gap-2 text-lg font-extrabold tracking-tight">
				<Receipt class="h-6 w-6 text-primary" />
				{{ __("Receipt Design") }}
			</div>
			<div class="flex-1" />
			<template v-if="canEdit">
				<button class="btn-ghost" @click="reset">{{ __("Default") }}</button>
				<button class="btn-ghost" :disabled="busy" @click="testPrint">
					<Printer class="h-4 w-4" /> {{ __("Test Print") }}
				</button>
				<button class="btn-primary" :disabled="busy" @click="save">{{ __("Save") }}</button>
			</template>
		</header>

		<p v-if="loading" class="p-5 text-sm text-muted-foreground">{{ __("Loading...") }}</p>
		<main v-else class="flex flex-1 flex-col overflow-y-auto md:flex-row md:overflow-hidden">
			<!-- Settings -->
			<section class="w-full shrink-0 border-b border-border bg-card p-4 md:w-[380px] md:max-w-[45%] md:overflow-y-auto md:border-b-0 md:border-e">
				<p v-if="!canEdit" class="mb-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
					{{ __("Only a manager can change the receipt.") }}
				</p>
				<fieldset :disabled="!canEdit" class="flex flex-col gap-5">
					<div class="card">
						<h3>{{ __("Top of the receipt") }}</h3>
						<label class="row"><span>{{ __("Show logo") }}</span><input v-model="d.show_logo" type="checkbox" /></label>
						<label v-if="d.show_logo" class="row">
							<span>{{ __("Logo size") }}</span>
							<input v-model.number="d.logo_size" type="range" min="30" max="160" /><b>{{ d.logo_size }}</b>
						</label>
						<label class="row"><span>{{ __("Show store name") }}</span><input v-model="d.show_name" type="checkbox" /></label>
						<label v-if="d.show_name" class="row">
							<span>{{ __("Name size") }}</span>
							<input v-model.number="d.name_size" type="range" min="12" max="36" /><b>{{ d.name_size }}</b>
						</label>
						<label class="col">
							<span>{{ __("Text under the name") }}</span>
							<textarea v-model="d.header_text" rows="2" :placeholder="__('e.g. Delivery: 0100 000 0000')" />
						</label>
						<label class="row"><span>{{ __("Address") }}</span><input v-model="d.show_address" type="checkbox" /></label>
						<label class="row"><span>{{ __("Phone") }}</span><input v-model="d.show_phone" type="checkbox" /></label>
						<label class="row"><span>{{ __("Tax ID") }}</span><input v-model="d.show_tax_id" type="checkbox" /></label>
					</div>

					<div class="card">
						<h3>{{ __("Order details") }}</h3>
						<label class="row"><span>{{ __("Cashier") }}</span><input v-model="d.show_cashier" type="checkbox" /></label>
						<label class="row"><span>{{ __("Cashier device") }}</span><input v-model="d.show_device" type="checkbox" /></label>
						<label class="row"><span>{{ __("Customer") }}</span><input v-model="d.show_customer" type="checkbox" /></label>
						<label class="row"><span>{{ __("Item code") }}</span><input v-model="d.show_item_code" type="checkbox" /></label>
						<label class="row"><span>{{ __("Item notes and options") }}</span><input v-model="d.show_notes" type="checkbox" /></label>
						<label class="row"><span>{{ __("Payment details") }}</span><input v-model="d.show_payments" type="checkbox" /></label>
						<label class="row"><span>{{ __("Invoice number at the bottom") }}</span><input v-model="d.show_invoice_code" type="checkbox" /></label>
					</div>

					<div class="card">
						<h3>{{ __("Look") }}</h3>
						<label class="row">
							<span>{{ __("Font") }}</span>
							<select v-model="d.font">
								<option v-for="f in fonts" :key="f" :value="f">{{ f }}</option>
							</select>
						</label>
						<label class="row">
							<span>{{ __("Text size") }}</span>
							<input v-model.number="d.font_size" type="range" min="9" max="18" /><b>{{ d.font_size }}</b>
						</label>
						<label class="row">
							<span>{{ __("Total size") }}</span>
							<input v-model.number="d.total_size" type="range" min="12" max="32" /><b>{{ d.total_size }}</b>
						</label>
						<label class="row">
							<span>{{ __("Lines") }}</span>
							<select v-model="d.separator">
								<option value="dashed">- - - -</option>
								<option value="dotted">· · · ·</option>
								<option value="solid">———</option>
							</select>
						</label>
					</div>

					<div class="card">
						<h3>{{ __("Bottom of the receipt") }}</h3>
						<label class="col">
							<span>{{ __("Thank-you line") }}</span>
							<input v-model="d.thank_you" type="text" :placeholder="__('Thank you for your visit')" />
						</label>
						<label class="col">
							<span>{{ __("Footer text") }}</span>
							<textarea v-model="d.footer_text" rows="3" :placeholder="__('e.g. Follow us on Facebook: KAK')" />
						</label>
					</div>
				</fieldset>
			</section>

			<!-- Live preview -->
			<section class="flex min-w-0 justify-center overflow-auto p-6 md:flex-1">
				<div class="flex flex-col items-center gap-2">
					<span class="text-xs font-semibold text-muted-foreground">{{ __("Preview") }} · {{ paper }}</span>
					<!-- An iframe keeps the receipt's own CSS from touching this page. -->
					<iframe
						class="rounded-md bg-white shadow-lg ring-1 ring-black/5"
						:style="{ width: paper === '58mm' ? '240px' : '320px', height: '75vh' }"
						:srcdoc="previewDoc"
					/>
				</div>
			</section>
		</main>
	</div>
</template>

<script setup lang="ts">
import { isEmbedded } from "@/services/embed";
import { computed, onMounted, reactive, ref } from "vue";
import { ArrowLeft, Printer, Receipt } from "lucide-vue-next";
import { call, showError, showSuccess } from "@/services/api";
import { __ } from "@/lib/translate";
import { usePosStore } from "@/stores/posStore";
import { buildReceiptHtml, DEFAULT_RECEIPT_DESIGN, type ReceiptDesign } from "@/services/receiptTemplate";
import { canPrintToNetwork, printToNetwork, refreshReceiptPrinter } from "@/services/networkPrinter";
import { mediaUrl } from "@/services/electronBridge";
import type { ReceiptContext, ReceiptSnapshot } from "@/types/pos.types";

const posStore = usePosStore();
const profileName = ref("");
const loading = ref(true);
const busy = ref(false);
const canEdit = ref(false);
const ctx = ref<ReceiptContext | null>(null);
const d = reactive<ReceiptDesign>({ ...DEFAULT_RECEIPT_DESIGN });
const fonts = ["Tahoma", "Arial", "Segoe UI", "Cairo", "Courier New"];
const paper = computed(() => String((posStore.posProfile as Record<string, unknown> | null)?.xpos_receipt_paper_width || "80mm"));

const sample: ReceiptSnapshot = {
	name: "ACC-SINV-2026-00123",
	posting_date: new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10),
	posting_time: new Date().toTimeString().slice(0, 8),
	is_return: false,
	cashier: "cashier1",
	customer_name: "عميل نقدي",
	items: [
		{ item_code: "WG-01", item_name: "بافلو وينجز", qty: 2, rate: 65, amount: 130, pos_notes: "6 قطع، رانش حار" },
		{ item_code: "FR-01", item_name: "بطاطس كلاسيك", qty: 1, rate: 35, amount: 35 },
		{ item_code: "DR-01", item_name: "بيبسي", qty: 2, rate: 20, amount: 40 },
	],
	taxes: [],
	payments: [{ mode_of_payment: "Cash", amount: 205 }],
	subtotal: 205,
	total_discount: 0,
	net_total: 205,
	grand_total: 205,
	total_qty: 5,
	change: 0,
};

function absUrl(url?: string) {
	if (!url || !url.startsWith("/")) return url || "";
	return mediaUrl(url).startsWith("http") ? mediaUrl(url) : window.location.origin + url;
}

const previewHtml = computed(() => {
	if (!ctx.value) return "";
	const c = { ...ctx.value, company_logo: absUrl(ctx.value.company_logo), design: { ...d } };
	return buildReceiptHtml(sample, c as ReceiptContext);
});

const previewDoc = computed(
	() =>
		`<!doctype html><html dir="rtl"><head><meta charset="utf-8"></head><body style="margin:0;padding:10px;background:#fff">${previewHtml.value}</body></html>`,
);

onMounted(async () => {
	try {
		// Opened straight from a link: fall back to the first POS profile.
		const profile =
			posStore.profileName ||
			(await call<{ name: string }[]>("frappe.client.get_list", { doctype: "POS Profile", limit_page_length: 1 }))?.[0]?.name;
		profileName.value = profile || "";
		const [context, saved] = await Promise.all([
			call<ReceiptContext>("xpos.api.print_formats.get_receipt_context", { pos_profile: profile }),
			call<{ can_edit: boolean; design: Partial<ReceiptDesign> }>("xpos.api.restaurant.get_receipt_design", {
				pos_profile: profile,
			}),
		]);
		ctx.value = context;
		canEdit.value = !!saved.can_edit;
		Object.assign(d, DEFAULT_RECEIPT_DESIGN, saved.design || {});
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		loading.value = false;
	}
});

function reset() {
	Object.assign(d, DEFAULT_RECEIPT_DESIGN);
}

async function save() {
	busy.value = true;
	try {
		await call("xpos.api.restaurant.save_receipt_design", {
			pos_profile: profileName.value,
			design: JSON.stringify({ ...d }),
		});
		// Cache the new layout so receipts (also offline) use it right away.
		await posStore.refreshReceiptContext(profileName.value);
		showSuccess(__("Receipt saved"));
	} catch (error) {
		showError(error instanceof Error ? error.message : String(error));
	} finally {
		busy.value = false;
	}
}

async function testPrint() {
	busy.value = true;
	try {
		const html = previewDoc.value;
		const printer = canPrintToNetwork() ? await refreshReceiptPrinter(profileName.value) : null;
		if (printer) {
			const ok = await printToNetwork(html, printer);
			if (ok) showSuccess(__("Sent to the printer"));
			else showError(__("Could not reach the printer"));
		} else {
			const w = window.open("", "_blank", "width=420,height=700");
			if (!w) return;
			w.document.write(html);
			w.document.close();
			w.focus();
			w.print();
		}
	} finally {
		busy.value = false;
	}
}
</script>

<style scoped>
.card { display:flex; flex-direction:column; gap:10px; border:1px solid hsl(var(--border)); border-radius:12px; background:hsl(var(--background)); padding:12px; }
.card h3 { margin-bottom:4px; font-size:14px; font-weight:800; color:hsl(var(--primary)); }
.row { display:flex; align-items:center; justify-content:space-between; gap:12px; font-size:14px; }
.row input[type="range"] { flex:1; }
.row b { width:32px; text-align:center; font-size:12px; color:hsl(var(--muted-foreground)); }
.col { display:flex; flex-direction:column; gap:4px; font-size:14px; }
input[type="checkbox"] { width:16px; height:16px; accent-color:hsl(var(--primary)); }
input[type="text"], textarea, select { border:1px solid hsl(var(--border)); border-radius:8px; background:hsl(var(--background)); padding:6px 8px; font-size:14px; }
.btn-primary { display:flex; align-items:center; gap:6px; border-radius:8px; background:hsl(var(--primary)); color:hsl(var(--primary-foreground)); padding:6px 16px; font-size:14px; font-weight:700; }
.btn-ghost { display:flex; align-items:center; gap:6px; border-radius:8px; padding:6px 12px; font-size:14px; }
button:disabled { opacity:.5; }
</style>
