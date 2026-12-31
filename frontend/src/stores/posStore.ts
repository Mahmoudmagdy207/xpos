import { plainClone } from "@/services/dbBridge";
import { defineStore } from "pinia";
import { ref, computed, watch } from "vue";
import { call } from "@/services/api";
import { __ } from "@/lib/translate";
import { cachePOSData, getCachedPOSData, cacheReceiptContext } from "@/services/dbBridge";
import { isElectron } from "@/services/electronBridge";
import { hasPermission, loadPermissions } from "@/services/userRights";
import {
	type POSOpeningShift,
	type POSProfile,
	type Company,
	type StockSettings,
	type ShiftCheckResult,
	type OpeningData,
	type ShiftSummary,
	type ShiftModeTotal,
	type PrintFormat,
	type TaxDetail,
	type PrintSettings,
	type ReceiptContext,
	type GiftCardConfig,
} from "@/types/pos.types";
import { isOnline, isNetworkError } from "@/utils";
import { setTillSymbol, symbolFor } from "@/composables/useCurrency";

export const usePosStore = defineStore("pos", () => {
	const isLoading = ref(true);
	const isReady = ref(false);
	const isCashier = ref(true);
	const currentView = ref("pos");
	const posOpeningShift = ref<POSOpeningShift | null>(null);
	/** Sales counted in the last offline closing (for its result slip). */
	const offlineInvoiceCount = ref(0);
	const posProfile = ref<POSProfile | null>(null);
	const company = ref<Company | null>(null);
	const stockSettings = ref<StockSettings>({});
	const taxes = ref<TaxDetail[]>([]);
	const taxInclusiveMode = ref(false);
	const disableRoundedTotal = ref(false);
	const giftCardConfig = ref<GiftCardConfig | null>(null);
	const printSettings = ref<PrintSettings | null>(null);
	const showOpeningDialog = ref(false);
	const openingData = ref<OpeningData | null>(null);
	const showClosingDialog = ref(false);
	// What a closed shift came out to (counted vs. expected), shown once the shift is closed.
	const shiftCloseResult = ref<Record<string, any> | null>(null);
	const printFormats = ref<PrintFormat[]>([]);
	// The last sale printed on this computer (kept over a restart, so "Print last receipt" works).
	const lastInvoiceName = ref(localStorage.getItem("xpos_last_invoice") || "");
	watch(lastInvoiceName, (v) => {
		try {
			if (v) localStorage.setItem("xpos_last_invoice", v);
			else localStorage.removeItem("xpos_last_invoice");
		} catch {
			/* storage full or blocked */
		}
	});
	const isShiftOpen = computed(() => !!posOpeningShift.value);

	const profileName = computed(() => posProfile.value?.name || "");
	const warehouse = computed(() => posProfile.value?.warehouse || "");
	const currency = computed(() => posProfile.value?.currency);

	watch(profileName, async (name, prev) => {
		if (isElectron() || !name || name === prev) return;
		const { useAuthStore } = await import("@/stores/authStore");
		await loadPermissions(useAuthStore().userName, name);
	});

	watch(
		() => [posProfile.value?.xpos_currency_symbol, posProfile.value?.xpos_symbol_on_right],
		([symbol, onRight]) => setTillSymbol(symbol as string | undefined, onRight as number | undefined),
		{ immediate: true, flush: "sync" },
	);

	const currencySymbol = computed(() => symbolFor(currency.value) || currency.value || "$");

	const invoiceCurrency = computed(
		() => posProfile.value?.currency || company.value?.default_currency || "",
	);

	const paymentMethods = computed(() => {
		if (!posProfile.value?.payments) return [];
		return posProfile.value.payments.map((p) => ({
			mode_of_payment: p.mode_of_payment,
			default: p.default,
			pos_tender_currency: p.pos_tender_currency || invoiceCurrency.value,
			type: p.type || "",
			is_foreign_tender: !!p.is_foreign_tender,
			takes_reference: !!p.takes_reference,
			requires_reference: !!p.requires_reference,
			exchange_rate: p.exchange_rate ?? 1,
			rate_date: p.rate_date || "",
		}));
	});

	const foreignTenderModes = computed(() => paymentMethods.value.filter((m) => m.is_foreign_tender));

	const cashTenderModes = computed(() => paymentMethods.value.filter((m) => m.type === "Cash"));

	const allowMixedCurrencyTender = computed(
		() => !!posProfile.value?.pos_mixed_currency_tender && foreignTenderModes.value.length > 0,
	);

	function tenderModeFor(modeOfPayment: string) {
		return paymentMethods.value.find((m) => m.mode_of_payment === modeOfPayment);
	}

	function tenderRateFor(modeOfPayment: string): number {
		return tenderModeFor(modeOfPayment)?.exchange_rate ?? 1;
	}

	function tenderCurrencyFor(modeOfPayment: string): string {
		return tenderModeFor(modeOfPayment)?.pos_tender_currency || invoiceCurrency.value;
	}

	const companyName = computed(() => company.value?.name || "");

	const sellingPriceList = computed(() => posProfile.value?.selling_price_list || "");

	const invoiceType = computed(() => xpos.boot?.pos_settings?.invoice_type);

	const defaultPrintFormat = computed(
		() => posProfile.value?.default_print_format || "XPOS Thermal Receipt",
	);

	const defaultCustomer = computed(() => posProfile.value?.customer || "");

	const hideImages = computed(() => !!posProfile.value?.hide_images);

	const hideUnavailableItems = computed(() => !!posProfile.value?.hide_unavailable_items);

	const blockSaleBeyondAvailableQty = computed(() => !!posProfile.value?.block_sale_beyond_available_qty);

	const defaultView = computed(() => posProfile.value?.default_view || "Card");

	const defaultPosExpenseAccount = computed(() => posProfile.value?.default_pos_expense_account);

	const requireCashMovementRemarks = computed(() => posProfile.value?.require_cash_movement_remarks);

	const backOfficeCashAccount = computed(() => posProfile.value?.back_office_cash_account);

	const useOfflineMode = computed(() => !!posProfile.value?.use_offline_mode);

	const allowChangePostingDate = computed(() => !!posProfile.value?.allow_change_posting_date);

	const showCustomerBalance = computed(() => !!posProfile.value?.show_customer_balance);

	const allowPartialPayment = computed(() => !!posProfile.value?.allow_partial_payment);

	const allowCreditSale = computed(() => !!posProfile.value?.allow_credit_sale);

	const allowReturn = computed(() => !!posProfile.value?.allow_return);

	const allowReturnWithoutInvoice = computed(() => !!posProfile.value?.allow_return_without_invoice);

	const allowSalesOrder = computed(() => !!posProfile.value?.allow_sales_order);

	const allowDeleteOfflineInvoice = computed(() => !!posProfile.value?.allow_delete_offline_invoice);

	const displayAdditionalNotes = computed(() => !!posProfile.value?.display_additional_notes);

	const allowedSalesPersons = computed(() =>
		(posProfile.value?.allowed_sales_persons ?? []).map((row) => row.sales_person).filter(Boolean),
	);

	const salesPersonEnabled = computed(() => allowedSalesPersons.value.length > 0);

	const allowWriteOffChange = computed(() => !!posProfile.value?.allow_write_off_change);

	const displayItemCode = computed(() => !!posProfile.value?.display_item_code);

	const allowZeroRatedItems = computed(() => !!posProfile.value?.allow_zero_rated_items);

	const useDeliveryCharges = computed(() => !!posProfile.value?.use_delivery_charges);

	const autoSetDeliveryCharges = computed(
		() => useDeliveryCharges.value && !!posProfile.value?.auto_set_delivery_charges,
	);

	const forcePriceFromCustomerPriceList = computed(
		() => !!posProfile.value?.force_price_from_customer_price_list,
	);

	const maxDiscountAllowed = computed(() => posProfile.value?.max_discount_percentage_allowed || 0);

	const inputQty = computed(() => !!posProfile.value?.input_qty);

	const taxInclusive = computed(() => !!posProfile.value?.tax_inclusive);

	const hideClosingShift = computed(() => !!posProfile.value?.hide_closing_shift);

	const enableCashMovement = computed(() => !!posProfile.value?.enable_cash_movement);

	const allowPosExpense = computed(() => !!posProfile.value?.allow_pos_expense);

	const allowCashDeposit = computed(() => !!posProfile.value?.allow_cash_deposit);

	const fetchCoupon = computed(() => !!posProfile.value?.auto_fetch_coupons_gifts);

	const allowCouponEntry = computed(() => !!posProfile.value?.allow_coupon_entry);

	const showTemplateItems = computed(() => !!posProfile.value?.show_template_items);

	const hideVariantsItems = computed(() => !!posProfile.value?.hide_variants_items);

	const autoSetBatch = computed(() => !!posProfile.value?.auto_set_batch);

	const enableReturnValidity = computed(() => !!posProfile.value?.enable_return_validity);

	const returnValidityDays = computed(() => posProfile.value?.return_validity_days || 0);

	const useCustomerCredit = computed(() => !!posProfile.value?.use_customer_credit);

	const applyCustomerDiscount = computed(() => !!posProfile.value?.apply_customer_discount);

	const enableCashierSettlement = computed(() => !!posProfile.value?.enable_cashier_settlement);

	const allowOpenTabRecall = computed(
		() => !!posProfile.value?.allow_open_tab_recall && hasPermission("recall_other_shift_tabs"),
	);

	const allowOutstandingSettlement = computed(
		() => !!posProfile.value?.allow_outstanding_settlement && hasPermission("settle_outstanding_invoice"),
	);

	const printBackupReceipt = computed(() => !!posProfile.value?.print_backup_receipt);

	const cashModeOfPayment = computed(() => posProfile.value?.cash_mode_of_payment || "Cash");

	/** Gift cards are online-only, so the desktop app (which queues every sale locally) never offers them. */
	const giftCards = computed(() => (isElectron() ? null : giftCardConfig.value));
	const giftCardMode = computed(() => giftCards.value?.mode_of_payment || "");

	const purchaseTaxes = computed(() => posProfile.value?.purchase_taxes || []);

	function clearShiftState(): void {
		posOpeningShift.value = null;
		posProfile.value = null;
		company.value = null;
		stockSettings.value = {};
		taxes.value = [];
		taxInclusiveMode.value = false;
		disableRoundedTotal.value = false;
		giftCardConfig.value = null;
		printSettings.value = null;
		isReady.value = false;
		isCashier.value = true;
		printFormats.value = [];
		lastInvoiceName.value = "";
	}

	function applyShiftState(result: ShiftCheckResult): void {
		posOpeningShift.value = result.pos_opening_shift;
		posProfile.value = result.pos_profile;
		company.value = result.company;
		stockSettings.value = result.stock_settings || {};
		taxes.value = result.taxes || [];
		taxInclusiveMode.value = !!result.tax_inclusive;
		disableRoundedTotal.value = !!result.disable_rounded_total;
		giftCardConfig.value = result.gift_cards || null;
		printSettings.value = result.print_settings || null;
		isCashier.value = result.is_cashier ?? true;
		showOpeningDialog.value = false;
		isReady.value = true;
	}

	// The owner can close a shift from the web (e.g. left open on a computer that was off). The till
	// looks every 2 minutes and, once its sales are up, closes it here too and asks for a new one.
	let shiftWatch: ReturnType<typeof setInterval> | undefined;
	function watchShiftClosedOnServer(): void {
		if (!isElectron() || shiftWatch) return;
		const check = async () => {
			const local = posOpeningShift.value?.name;
			if (!local || !navigator.onLine) return;
			try {
				const api = window.electronAPI!;
				const server = await api.serverShiftName?.(String(local));
				if (!server) return;
				const status = await call<string>("xpos.api.shifts.shift_status", { name: server });
				if (status !== "Closed") return;
				if (Number((await api.db.countPendingInvoices?.()) || 0) > 0) return; // sales first
				await api.db.closePosShift(String(local));
				clearShiftState();
				showOpeningDialog.value = true;
				const { showInfo } = await import("@/services/api");
				showInfo(__("This shift was closed from the web. Open a new shift to go on."));
			} catch {
				/* offline or older server: try again later */
			}
		};
		shiftWatch = setInterval(() => void check(), 120_000);
		setTimeout(() => void check(), 15_000);
	}

	async function checkExistingShift(): Promise<void> {
		isLoading.value = true;
		showOpeningDialog.value = false;
		try {
			if (isElectron()) {
				const { useAuthStore } = await import("@/stores/authStore");
				const authStore = useAuthStore();
				const currentUser = authStore.userName;

				const result = (await window.electronAPI!.db.checkOpenShift(
					currentUser,
				)) as ShiftCheckResult | null;

				if (result) {
					applyShiftState(result);
					refreshReceiptContext(result.pos_profile?.name || "");
					watchShiftClosedOnServer();

					import("@/stores/settingsStore").then(({ useSettingsStore }) => {
						const settingsStore = useSettingsStore();
						settingsStore.fetchSettings().catch((error) => {
							console.warn("[XPOS] Failed to fetch ERP settings:", error);
						});
					});
				} else {
					clearShiftState();
					showOpeningDialog.value = true;
				}
				return;
			}

			if (!isOnline()) {
				const cachedData = (await getCachedPOSData()) as ShiftCheckResult | null;

				if (cachedData) {
					applyShiftState(cachedData);

					import("@/stores/settingsStore").then(({ useSettingsStore }) => {
						const settingsStore = useSettingsStore();
						settingsStore.fetchSettings().catch((error) => {
							console.warn("[XPOS] Failed to load cached ERP settings:", error);
						});
					});
					return;
				} else {
					console.warn("[XPOS Offline] No cached POS data available");
					clearShiftState();
					showOpeningDialog.value = true;
					return;
				}
			}

			const result = await call<ShiftCheckResult | null>("xpos.api.shifts.check_open_shift");

			if (result && result.pos_opening_shift) {
				applyShiftState(result);

				fetchPrintFormats();

				import("@/stores/settingsStore").then(({ useSettingsStore }) => {
					const settingsStore = useSettingsStore();
					settingsStore.fetchSettings().catch((error) => {
						console.warn("[XPOS] Failed to fetch ERP settings:", error);
					});
				});

				if (result.pos_profile?.use_offline_mode) {
					refreshReceiptContext(result.pos_profile.name);
					try {
						await cachePOSData(result);

						import("@/stores/itemStore").then(async ({ useItemStore }) => {
							const itemStore = useItemStore();
							itemStore.cacheAllItems(result.pos_profile.name).catch((error) => {
								console.warn("[XPOS] Failed to initialize offline item cache:", error);
							});
						});

						import("@/stores/customerStore").then(async ({ useCustomerStore }) => {
							const customerStore = useCustomerStore();
							customerStore.cacheAllCustomers(result.pos_profile.name).catch((error) => {
								console.warn("[XPOS] Failed to initialize offline customer cache:", error);
							});
						});
					} catch (error) {
						console.warn("[XPOS] Failed to cache POS data:", error);
					}
				}
			} else {
				clearShiftState();
				showOpeningDialog.value = true;
			}
		} catch (error) {
			console.error("Error checking shift:", error);

			try {
				const cachedData = (await getCachedPOSData()) as ShiftCheckResult | null;
				if (cachedData && cachedData.pos_profile?.use_offline_mode) {
					applyShiftState(cachedData);
					return;
				}
			} catch {
				console.warn("[XPOS Offline] Failed to load cached POS data");
			}

			clearShiftState();
			showOpeningDialog.value = true;
		} finally {
			isLoading.value = false;
		}
	}

	async function fetchOpeningData(): Promise<OpeningData | undefined> {
		try {
			if (isElectron()) {
				const { useAuthStore } = await import("@/stores/authStore");
				const data = (await window.electronAPI!.db.getOpeningData(
					useAuthStore().userName,
				)) as unknown as OpeningData;
				openingData.value = data;
				return data;
			}

			const data = await call<OpeningData>("xpos.api.shifts.get_opening_data");
			openingData.value = data;
			return data;
		} catch (error) {
			console.error("Error fetching opening data:", error);
			throw error;
		}
	}

	interface OpenShiftResult extends ShiftCheckResult {}

	async function openShift(
		profileName: string,
		companyName: string,
		balanceDetails: Record<string, unknown>[],
	): Promise<OpenShiftResult> {
		try {
			if (isElectron()) {
				const { useAuthStore } = await import("@/stores/authStore");
				const authStore = useAuthStore();
				await window.electronAPI!.db.createPosOpeningShift(plainClone({
					pos_profile: profileName,
					company: companyName,
					user: authStore.userName,
					opening_date: new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10),
					opening_amounts: balanceDetails,
				}));
				const result = (await window.electronAPI!.db.checkOpenShift(
					authStore.userName,
				)) as unknown as OpenShiftResult;
				posOpeningShift.value = result.pos_opening_shift;
				posProfile.value = result.pos_profile;
				company.value = result.company;
				stockSettings.value = result.stock_settings || {};
				taxes.value = result.taxes || [];
				taxInclusiveMode.value = !!result.tax_inclusive;
				disableRoundedTotal.value = !!result.disable_rounded_total;
				giftCardConfig.value = result.gift_cards || null;
				printSettings.value = result.print_settings || null;
				showOpeningDialog.value = false;
				isReady.value = true;
				return result;
			}

			const result = await call<OpenShiftResult>("xpos.api.shifts.open_shift", {
				pos_profile: profileName,
				company: companyName,
				balance_details: JSON.stringify(balanceDetails),
			});
			posOpeningShift.value = result.pos_opening_shift;
			posProfile.value = result.pos_profile;
			company.value = result.company;
			stockSettings.value = result.stock_settings || {};

			taxes.value = result.taxes || [];
			taxInclusiveMode.value = !!result.tax_inclusive;

			disableRoundedTotal.value = !!result.disable_rounded_total;
			giftCardConfig.value = result.gift_cards || null;

			printSettings.value = result.print_settings || null;
			showOpeningDialog.value = false;
			isReady.value = true;

			fetchPrintFormats();
			refreshReceiptContext(profileName);

			import("@/stores/settingsStore").then(({ useSettingsStore }) => {
				const settingsStore = useSettingsStore();
				settingsStore.fetchSettings().catch((error) => {
					console.warn("[XPOS] Failed to fetch ERP settings:", error);
				});
			});

			if (result.pos_profile?.use_offline_mode) {
				try {
					await cachePOSData(result);

					import("@/stores/itemStore").then(({ useItemStore }) => {
						const itemStore = useItemStore();
						itemStore.cacheAllItems(profileName).catch((error) => {
							console.warn("[XPOS] Failed to initialize offline item cache:", error);
						});
					});

					import("@/stores/customerStore").then(({ useCustomerStore }) => {
						const customerStore = useCustomerStore();
						customerStore.cacheAllCustomers(profileName).catch((error) => {
							console.warn("[XPOS] Failed to initialize offline customer cache:", error);
						});
					});
				} catch (error) {
					console.warn("[XPOS] Failed to cache POS data:", error);
				}
			}
			return result;
		} catch (error) {
			console.error("Error opening shift:", error);
			throw error;
		}
	}

	/**
	 * Desktop tills open shifts locally and sync them; closing happens on the server copy.
	 * Pushes pending sales first so the server totals are complete.
	 */
	/** The open shift's name on the server ("" while it hasn't reached it), with no waiting. */
	async function knownServerShift(): Promise<string> {
		const local = String(posOpeningShift.value?.name || "");
		if (!isElectron() || !window.electronAPI?.serverShiftName) return local;
		return (await window.electronAPI.serverShiftName(local).catch(() => "")) || "";
	}

	async function serverShiftForClosing(): Promise<string> {
		const local = String(posOpeningShift.value?.name || "");
		if (!isElectron() || !window.electronAPI?.serverShiftName) return local;
		let name = await window.electronAPI.serverShiftName(local);
		const pending = Number((await window.electronAPI.db.countPendingInvoices?.()) || 0);
		const { useOfflineStore: offline } = await import("@/stores/offlineStore");
		// No internet: close from what this computer has, right away (no waiting on the upload).
		if ((!name || pending > 0) && (!navigator.onLine || !offline().isOnline)) throw new Error("__offline__");
		if (!name || pending > 0) {
			// Send what is waiting first, but never keep the cashier waiting long: an upload already
			// running (or a slow connection) can take minutes.
			await Promise.race([
				window.electronAPI.triggerSync().catch(() => false),
				new Promise((r) => setTimeout(r, 8000)),
			]);
			name = await window.electronAPI.serverShiftName(local);
		}
		const left = Number((await window.electronAPI.db.countPendingInvoices?.()) || 0);
		// Still sales on the way (slow connection): close from this computer's totals, as without
		// internet; the closing goes up after those sales.
		if (!name || left > 0) throw new Error("__offline__");
		return name;
	}

	/**
	 * The shift's totals worked out on this device, for closing without internet: the opening
	 * float plus every sale of this shift kept here (sent or not), so the cashier still sees what
	 * the drawer should hold and the shortage or overage after closing.
	 */
	const shiftNameCache = new Map<string, string>();
	async function serverNameOf(id: string): Promise<string> {
		if (!/^\d+$/.test(id)) return id;
		if (shiftNameCache.has(id)) return shiftNameCache.get(id) || id;
		const name = (await window.electronAPI?.serverShiftName?.(id).catch(() => null)) || "";
		if (name) shiftNameCache.set(id, name);
		return name || id;
	}
	async function sameShift(a: string, b: string): Promise<boolean> {
		if (!a || !b) return false;
		if (a === b) return true;
		return (await serverNameOf(a)) === (await serverNameOf(b));
	}

	function madeSinceOpening(row: Record<string, unknown>, inv: Record<string, any>, shift: Record<string, any>): boolean {
		const start = Date.parse(String(shift.period_start_date || "").replace(" ", "T"));
		const c = row.created_at as unknown;
		const made =
			c instanceof Date
				? c.getTime()
				: /^\d{4}-\d{2}-\d{2} /.test(String(c || ""))
					? Date.parse(String(c).replace(" ", "T"))
					: Date.parse(String(c || ""));
		if (!Number.isFinite(start) || !Number.isFinite(made)) return false;
		if (inv.pos_profile && shift.pos_profile && inv.pos_profile !== shift.pos_profile) return false;
		return made >= start - 60_000;
	}

	/** Everything this computer did in the open shift, one entry per sale / payout / return /
	 * settlement, with a key that says whether the server had it at the last snapshot. */
	async function localShiftItems(): Promise<{ key: string; sent: boolean; paid: Record<string, number>; payout?: number; invoice?: ShiftSummary["invoices"][number]; grand: number; net: number; isReturn: boolean }[]> {
		const shift = posOpeningShift.value;
		if (!shift?.name) return [];
		const cash = cashModeOfPayment.value;
		const items: Awaited<ReturnType<typeof localShiftItems>> = [];
		const { getPendingInvoices } = await import("@/services/dbBridge");
		const rows = ((await getPendingInvoices().catch(() => [])) || []) as Record<string, unknown>[];
		for (const row of rows) {
			let data: unknown = row.data;
			try {
				while (typeof data === "string") data = JSON.parse(data);
			} catch {
				continue;
			}
			const inv = (data || {}) as Record<string, any>;
			const of = String(inv.pos_opening_shift || inv.pos_opening_shift_local_id || "");
			if (["deleted", "cancelled"].includes(String(row.status))) continue;
			// The same shift has two names: this computer's id and the server's (once it synced);
			// a sale may carry either, depending on when it was made.
			// Or simply made on this computer since the shift opened (one open shift per computer).
			if (!(await sameShift(of, String(shift.name))) && !madeSinceOpening(row, inv, shift)) continue;
			// An order still open (held or placed, not paid) is not a sale of the shift.
			if (inv.is_draft) continue;
			const paid: Record<string, number> = {};
			for (const p of inv.payments || []) paid[String(p.mode_of_payment)] = (paid[String(p.mode_of_payment)] || 0) + (Number(p.amount) || 0);
			if (Number(inv.change_amount)) paid[cash] = (paid[cash] || 0) - Number(inv.change_amount);
			items.push({
				key: `inv:${row.local_id || row.id}`,
				sent: String(row.status) === "synced",
				paid,
				grand: Number(inv.grand_total ?? row.grand_total) || 0,
				net: Number(inv.net_total) || Number(inv.grand_total ?? row.grand_total) || 0,
				isReturn: !!inv.is_return,
				invoice: {
					name: String(row.local_id || row.id),
					customer: String(inv.customer || ""),
					customer_name: String(inv.customer_name || row.customer_name || ""),
					grand_total: Number(inv.grand_total ?? row.grand_total) || 0,
					is_return: !!inv.is_return,
				},
			});
		}
		// Every payout of the shift made here (sent or not): the drawer gave that money out.
		const { shiftPayouts } = await import("@/services/payoutLedger");
		for (const r of shiftPayouts(String(shift.name))) {
			items.push({ key: `pay:${r.cid}`, sent: !r.pending, paid: {}, payout: Number(r.amount) || 0, grand: 0, net: 0, isReturn: false });
		}
		// Driver settlements of server orders made without internet came into the drawer.
		const { pendingActions } = await import("@/services/offlineActions");
		for (const a of pendingActions("driver_settle", String(shift.name))) {
			// Each settled order is a sale of this shift (the server counts it once it is settled).
			for (const r of JSON.parse(String(a.args.invoices || "[]")) as { name?: string; mode: string; amount?: number }[]) {
				const amount = Number(r.amount) || 0;
				items.push({
					key: `drv:${a.id}:${r.name || ""}`,
					sent: false,
					paid: { [r.mode]: amount },
					grand: amount,
					net: amount,
					isReturn: false,
					invoice: { name: String(r.name || ""), customer: "", customer_name: "", grand_total: amount, is_return: false },
				});
			}
		}
		// Money paid back for returns / free orders made here in this shift (any order's shift).
		const { shiftReturns } = await import("@/services/orderReturns");
		const queuedReturns = new Set(
			pendingActions("order_return").map((a) => {
				try {
					return String(JSON.parse(String(a.args.data || "{}")).client_id || "");
				} catch {
					return "";
				}
			}),
		);
		for (const r of shiftReturns(String(shift.name))) {
			if (!r.mode || r.mode === "__safe__") continue;
			items.push({ key: `ret:${r.client_id}`, sent: !queuedReturns.has(r.client_id) && r.sent !== false, paid: { [r.mode]: -r.amount }, grand: 0, net: 0, isReturn: false });
		}
		return items;
	}

	const SNAP_KEY = "shift_snapshot";
	let snapRetry = 0;

	/** The server's figures of the open shift, kept here while online (every minute and after money
	 * reached the server), with what the server had of this computer's work at that moment. */
	async function snapShiftFromServer(): Promise<void> {
		const shift = posOpeningShift.value;
		if (!shift?.name || !navigator.onLine) return;
		try {
			const server = await serverShiftForClosing();
			// What the server had of this computer's work, read before and after its figures: if
			// something went up in between, read again (else it would be counted twice or missed).
			const before = (await localShiftItems()).filter((i) => i.sent).map((i) => i.key).join("|");
			let summary = (await call<ShiftSummary>("xpos.api.shifts.get_shift_summary", { opening_shift: server })) as Record<string, any> | undefined;
			// Blind closing: the figures come for this computer only (never shown on the screen).
			if (summary?.blind_closing) summary = await call<Record<string, any>>("xpos.api.shifts.device_shift_figures", { opening_shift: server });
			if (!summary?.expected_amounts || posOpeningShift.value?.name !== shift.name) return;
			const { invoices: _drop, ...figures } = summary;
			void _drop;
			const sent = (await localShiftItems()).filter((i) => i.sent).map((i) => i.key);
			if (sent.join("|") !== before) {
				if ((snapRetry = snapRetry + 1) <= 3) return snapShiftFromServer();
				return;
			}
			snapRetry = 0;
			const snap = JSON.stringify({ shift: String(shift.name), at: Date.now(), summary: figures, sent });
			// Kept in this computer's database (not the browser storage).
			const { setSetting } = await import("@/services/dbBridge");
			await setSetting(SNAP_KEY, snap, "shift");
		} catch {
			/* offline or refused: the last snapshot stays */
		}
	}

	async function localShiftSummary(): Promise<ShiftSummary | null> {
		const shift = posOpeningShift.value;
		if (!shift?.name) return null;
		const cash = cashModeOfPayment.value;
		const cur = String(posProfile.value?.currency || "");
		const add = (bag: Record<string, ShiftModeTotal>, mode: string, amount: number) => {
			bag[mode] = { amount: Math.round(((bag[mode]?.amount || 0) + amount) * 100) / 100, currency: bag[mode]?.currency || cur };
		};
		// The server's figures at the last snapshot (when this computer was online in this shift),
		// then what this computer did that the server did not have then: the same figures as online.
		let snap: { shift: string; summary: ShiftSummary; sent: string[] } | null = null;
		try {
			const { getSetting } = await import("@/services/dbBridge");
			const s = JSON.parse((await getSetting(SNAP_KEY).catch(() => null)) || "null");
			if (s && s.shift === String(shift.name) && s.summary?.expected_amounts) snap = s;
		} catch {
			snap = null;
		}
		const sentAtSnap = new Set(snap?.sent || []);
		const opening: Record<string, ShiftModeTotal> = {};
		const paid: Record<string, ShiftModeTotal> = {};
		const expected: Record<string, ShiftModeTotal> = {};
		const invoices: ShiftSummary["invoices"] = [];
		let grand = 0;
		let net = 0;
		let returns = 0;
		let snapInvoices = 0;
		if (snap) {
			const ss = snap.summary as Record<string, any>;
			for (const [m, v] of Object.entries((ss.opening_balances || {}) as Record<string, ShiftModeTotal>)) add(opening, m, Number(v.amount) || 0);
			for (const [m, v] of Object.entries((ss.payment_summary || {}) as Record<string, ShiftModeTotal>)) add(paid, m, Number(v.amount) || 0);
			for (const [m, v] of Object.entries((ss.expected_amounts || {}) as Record<string, ShiftModeTotal>)) add(expected, m, Number(v.amount) || 0);
			grand = Number(ss.grand_total) || 0;
			net = Number(ss.net_total) || 0;
			returns = Number(ss.returns_count) || 0;
			snapInvoices = Number(ss.total_invoices) || 0;
		} else {
			for (const d of shift.balance_details || []) add(opening, d.mode_of_payment, Number(d.opening_amount) || 0);
			for (const [m, v] of Object.entries(opening)) add(expected, m, v.amount);
		}
		for (const it of await localShiftItems()) {
			if (snap && sentAtSnap.has(it.key)) continue; // the server had it already
			const payout = Number(it.payout) || 0;
			if (payout) {
				add(expected, cash, -payout);
				continue;
			}
			for (const [m, v] of Object.entries(it.paid)) {
				add(paid, m, v);
				add(expected, m, v);
			}
			grand += it.grand;
			net += it.net;
			if (it.isReturn) returns++;
			if (it.invoice) invoices.push(it.invoice);
		}
		if (!Object.keys(expected).length) add(expected, cash, 0);
		return {
			net_total: net,
			grand_total: grand,
			total_invoices: snapInvoices + invoices.length,
			returns_count: returns,
			payment_summary: paid,
			opening_balances: opening,
			expected_amounts: expected,
			tax_summary: [],
			pos_profile: String(shift.pos_profile || ""),
			company: String(shift.company || ""),
			invoices,
			offline: true,
		} as ShiftSummary;
	}

	async function fetchClosingData(): Promise<ShiftSummary | undefined> {
		if (!posOpeningShift.value?.name) return;
		try {
			return await call<ShiftSummary>("xpos.api.shifts.get_shift_summary", {
				opening_shift: await serverShiftForClosing(),
			});
		} catch (error) {
			console.error("Error fetching closing data:", error);
			throw error;
		}
	}

	/** The full shift report at closing (branch option), printed after the shift is closed. */
	function takeCloseReport(closingDetails: Record<string, unknown>[]) {
		const profile = (posProfile.value || {}) as Record<string, any>;
		// Always made (the result window's Print button prints it); printed by itself only when the
		// branch asks for the full report at closing.
		return {
			print: !!Number(profile.xpos_full_close_report),
			serverShift: "",
			shift: JSON.parse(JSON.stringify(posOpeningShift.value || {})),
			details: JSON.parse(JSON.stringify(closingDetails)),
			branch: String(profile.xpos_branch || ""),
			blind: !!Number(profile.hide_expected_amount) && !hasPermission("view_expected_amount"),
			cash: cashModeOfPayment.value,
		};
	}
	// Every 5 minutes online: a copy of the server's report of this shift, so the paper printed
	// without internet is the same (it adds only the sales the server does not have yet).
	if (typeof window !== "undefined" && isElectron()) {
		const keep = async () => {
			const local = String(posOpeningShift.value?.name || "");
			if (!local || !navigator.onLine) return;
			const server = await knownServerShift().catch(() => "");
			if (!server) return;
			const { cacheServerShiftReport } = await import("@/services/shiftReportPrint");
			await cacheServerShiftReport(local, server);
		};
		setTimeout(() => void keep(), 60000);
		setInterval(() => void keep(), 5 * 60000);
	}
	/** The full report of the shift just closed (the result window's Print button prints it). */
	const lastShiftReport = ref<import("@/services/shiftReportPrint").ShiftReport | null>(null);
	async function printCloseReport(snap: ReturnType<typeof takeCloseReport>, serverShift?: string) {
		if (!snap) return;
		try {
			const { fullShiftReport, serverShiftReport, printShiftReport } = await import("@/services/shiftReportPrint");
			const { cashierRules } = await import("@/services/cashierRules");
			const { useAuthStore } = await import("@/stores/authStore");
			const blind = snap.blind || !!(cashierRules.value.restricted && cashierRules.value.no_reports);
			// The same paper as the web's report, with or without internet: the server's report plus
			// this computer's sales it has not received yet.
			const report =
				isElectron() || !serverShift
					? await fullShiftReport(snap.shift, snap.details as never, { cashier: useAuthStore().userFullName, branch: snap.branch, cash: snap.cash, serverShift: serverShift || snap.serverShift || undefined })
					: await serverShiftReport(serverShift);
			lastShiftReport.value = report;
			// Always the whole report (the manager closes and takes the paper).
			void blind;
			if (snap.print !== false) await printShiftReport(report);
		} catch (error) {
			console.error("Full shift report failed", error);
		}
	}

	async function closeShift(closingDetails: Record<string, unknown>[]): Promise<unknown> {
		if (!posOpeningShift.value?.name) return;
		// Staff meals sent to the kitchen from here and not handed over: like the active orders.
		{
			const { loadMeals, mealsNow } = await import("@/services/staffMealOrders");
			const open = mealsNow(await loadMeals(String(posProfile.value?.name || ""))).sent.filter((m) => m.here);
			if (open.length) {
				throw new Error(
					__("{0} staff meal(s) sent to the kitchen are still open: hand them over (Active orders) before closing the shift.", [open.length]) +
						" " +
						open.map((m) => m.employee_name).join("، "),
				);
			}
		}
		lastShiftReport.value = null;
		const report = takeCloseReport(closingDetails);
		if (report) report.serverShift = await knownServerShift().catch(() => "");
		try {
			const localShift = String(posOpeningShift.value.name);
			const serverShift = await serverShiftForClosing();
			// What was done here without internet (payouts, returns...) reaches the shift first,
			// so the server's expected amount has it (never waiting long).
			if (isElectron()) {
				const { flushOfflineActions } = await import("@/services/offlineActions");
				await Promise.race([flushOfflineActions().catch(() => undefined), new Promise((r) => setTimeout(r, 8000))]);
			}
			const result = await call("xpos.api.shifts.close_shift", {
				opening_shift: serverShift,
				closing_details: JSON.stringify(closingDetails),
			});
			const closed = result as Record<string, any> | undefined;
			shiftCloseResult.value = closed?.reconciliation ? { ...closed, full_report: !!report?.print } : null;
			void printCloseReport(report, serverShift);
			if (isElectron()) await window.electronAPI!.db.closePosShift(localShift);
			resetAfterClose();
			return result;
		} catch (error) {
			if (isNetworkError(error)) {
				// No internet: the same rule as the server — this cashier's active orders first.
				const { myOpenActiveOrders } = await import("@/services/activeOrders");
				const { useAuthStore } = await import("@/stores/authStore");
				const me = useAuthStore();
				const open = await myOpenActiveOrders(String(posProfile.value?.name || ""), String(me.userName || me.userEmail || ""));
				if (open.length) {
					throw new Error(
						__("{0} active order(s) are still open: pay them, send them out with a driver or delete them before closing the shift.", [open.length]) +
							" " +
							open.slice(0, 10).map((o) => o.xpos_table || o.customer_name).join("، "),
					);
				}
				// And, as the server: every order this cashier sent out with a driver settled first.
				const { offlineOutOrders } = await import("@/services/offlineDrivers");
				const out = offlineOutOrders(String(posProfile.value?.name || ""));
				if (out.length) {
					const byDriver: Record<string, { n: number; total: number }> = {};
					for (const o of out) {
						const d = (byDriver[o.driver_name || o.driver] ||= { n: 0, total: 0 });
						d.n++;
						d.total += Number(o.grand_total) || 0;
					}
					throw new Error(
						__("{0} delivery order(s) are still out with drivers. Settle them before closing the shift.", [out.length]) +
							" " +
							Object.entries(byDriver)
								.map(([d, v]) => `${d}: ${v.n} — ${v.total.toFixed(2)}`)
								.join("، "),
					);
				}
				// Server unreachable: keep the count on this device and close the till; it is sent
				// (and reconciled) when the connection returns. See services/pendingClosings.ts.
				const { queueClosing } = await import("@/services/pendingClosings");
				const queued = queueClosing({
					opening_shift: String(posOpeningShift.value.name),
					pos_profile: posProfile.value?.name,
					closing_details: closingDetails,
				});
				if (isElectron()) await window.electronAPI!.db.closePosShift(String(posOpeningShift.value.name));
				// Show the shortage/overage now, worked out on this device (the server checks it again
				// when the closing is sent).
				const rows = (closingDetails as Record<string, any>[]).map((d) => ({
					mode_of_payment: d.mode_of_payment,
					currency: d.currency,
					closing_amount: Number(d.closing_amount) || 0,
					difference: Math.round(((Number(d.closing_amount) || 0) - (Number(d.expected_amount) || 0)) * 100) / 100,
				}));
				void printCloseReport(report);
				shiftCloseResult.value = {
					full_report: !!report?.print,
					offline: true,
					name: queued.local_id,
					reconciliation: rows,
					total_difference: rows.reduce((a, r) => a + r.difference, 0),
					total_counted: rows.reduce((a, r) => a + r.closing_amount, 0),
					total_invoices: offlineInvoiceCount.value,
					pos_profile: posProfile.value?.name,
					posting_date: new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10),
				};
				resetAfterClose();
				return { name: queued.local_id, offline: true };
			}
			console.error("Error closing shift:", error);
			throw error;
		}
	}

	function resetAfterClose(): void {
		{
			posOpeningShift.value = null;
			posProfile.value = null;
			company.value = null;
			stockSettings.value = {};
			taxes.value = [];
			taxInclusiveMode.value = false;
			disableRoundedTotal.value = false;
			printSettings.value = null;
			isReady.value = false;
			showClosingDialog.value = false;
			showOpeningDialog.value = true;
			printFormats.value = [];
			lastInvoiceName.value = "";

			import("@/stores/settingsStore").then(({ useSettingsStore }) => {
				const settingsStore = useSettingsStore();
				settingsStore.reset();
			});
		}
	}

	async function fetchPrintFormats(): Promise<void> {
		try {
			const result = await call<PrintFormat[]>("xpos.api.print_formats.get_print_formats");
			printFormats.value = result || [];
		} catch (error) {
			console.error("Error fetching print formats:", error);
		}
	}

	/** This cashier computer's code (POS02), shown at the top of the till. */
	const deviceCode = ref<string>(
		(() => {
			try {
				return localStorage.getItem("xpos_device_code") || "";
			} catch {
				return "";
			}
		})(),
	);

	/** Cache the receipt layout so a sale made offline can still be printed. */
	async function refreshReceiptContext(profileName: string): Promise<void> {
		if (!isOnline() || !profileName) return;
		if (!isElectron() && !useOfflineMode.value) return;
		try {
			const ctx = await call<ReceiptContext>("xpos.api.print_formats.get_receipt_context", {
				pos_profile: profileName,
				print_format: defaultPrintFormat.value,
			});
			await cacheReceiptContext(profileName, ctx);
			if (ctx?.device_code) {
				deviceCode.value = ctx.device_code;
				try {
					localStorage.setItem("xpos_device_code", ctx.device_code);
				} catch {
					/* storage blocked */
				}
			}
		} catch (error) {
			console.warn("[XPOS] Failed to cache receipt context:", error);
		}
	}

	/** Desktop: pick up profile changes made on the server (e.g. delivery fees switched on). */
	async function reloadLocalProfile() {
		if (!isElectron() || !posProfile.value?.name) return;
		try {
			const { getPosProfile } = await import("@/services/dbBridge");
			const fresh = (await getPosProfile(posProfile.value.name)) as Record<string, unknown> | null;
			if (!fresh) return;
			const current = posProfile.value as unknown as Record<string, unknown>;
			for (const [k, v] of Object.entries(fresh)) {
				if (v !== undefined && v !== null && !Array.isArray(v)) current[k] = v;
			}
		} catch {
			/* keep what we have */
		}
	}

	return {
		reloadLocalProfile,
		refreshReceiptContext,
		deviceCode,
		closingShiftName: serverShiftForClosing,
		knownServerShift,
		isLoading,
		isReady,
		isCashier,
		currentView,
		posOpeningShift,
		posProfile,
		company,
		stockSettings,
		taxes,
		taxInclusiveMode,
		disableRoundedTotal,
		printSettings,
		showOpeningDialog,
		openingData,
		showClosingDialog,
		shiftCloseResult,
		lastShiftReport,
		printFormats,
		lastInvoiceName,
		invoiceType,
		defaultPrintFormat,
		isShiftOpen,
		profileName,
		warehouse,
		currency,
		currencySymbol,
		invoiceCurrency,
		paymentMethods,
		foreignTenderModes,
		cashTenderModes,
		allowMixedCurrencyTender,
		tenderModeFor,
		tenderRateFor,
		tenderCurrencyFor,
		companyName,
		sellingPriceList,
		defaultCustomer,
		allowChangePostingDate,
		showCustomerBalance,
		allowPartialPayment,
		allowCreditSale,
		allowReturn,
		allowReturnWithoutInvoice,
		allowSalesOrder,
		allowDeleteOfflineInvoice,
		displayAdditionalNotes,
		allowedSalesPersons,
		salesPersonEnabled,
		allowWriteOffChange,
		displayItemCode,
		allowZeroRatedItems,
		forcePriceFromCustomerPriceList,
		useDeliveryCharges,
		autoSetDeliveryCharges,
		maxDiscountAllowed,
		inputQty,
		taxInclusive,
		hideClosingShift,
		enableCashMovement,
		allowPosExpense,
		allowCashDeposit,
		fetchCoupon,
		allowCouponEntry,
		showTemplateItems,
		hideVariantsItems,
		autoSetBatch,
		enableReturnValidity,
		returnValidityDays,
		useCustomerCredit,
		applyCustomerDiscount,
		enableCashierSettlement,
		allowOpenTabRecall,
		allowOutstandingSettlement,
		printBackupReceipt,
		cashModeOfPayment,
		localShiftSummary,
		snapShiftFromServer,
		offlineInvoiceCount,
		giftCards,
		giftCardMode,
		purchaseTaxes,
		hideImages,
		hideUnavailableItems,
		blockSaleBeyondAvailableQty,
		defaultView,
		defaultPosExpenseAccount,
		backOfficeCashAccount,
		useOfflineMode,
		requireCashMovementRemarks,
		checkExistingShift,
		fetchOpeningData,
		openShift,
		fetchClosingData,
		closeShift,
		fetchPrintFormats,
	};
});
