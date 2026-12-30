import { getWindowsReceiptPrinter } from "@/services/electronBridge";
import { usePosStore } from "@/stores/posStore";
import { call, showError } from "@/services/api";
import { getCachedReceiptContext } from "@/services/dbBridge";
import { buildReceiptHtml } from "@/services/receiptTemplate";
import type { ReceiptSnapshot } from "@/types/pos.types";
import { __ } from "@/lib/translate";
import { get_full_url } from "@/utils";
import { cachedReceiptPrinter, canPrintToNetwork, networkOnly, printNetworkOnly, printToNetwork } from "@/services/networkPrinter";

function insideAndroidApp(): boolean {
	return !!(window as unknown as { XPOSAndroid?: unknown }).XPOSAndroid;
}

/** A receipt goes to the network receipt printer when there is one (Android app), else the dialog. */
/** Same as networkOnly() without waiting for an import (it is read from this device's storage). */
function networkOnlySync(): boolean {
	return localStorage.getItem("xpos_network_print_only") === "1" && canPrintToNetwork();
}

export async function printReceiptHtml(html: string): Promise<void> {
	// This device prints only to its network printer: never the print window.
	if (networkOnly()) return printNetworkOnly(html);
	// 1) the network (IP) printer, 2) the Windows printer chosen for this computer, 3) the dialog.
	const printer = cachedReceiptPrinter();
	if (printer && canPrintToNetwork()) {
		if (await printToNetwork(html, printer)) return;
		showError(__("Receipt printer {0} did not answer; printing here instead", [printer.ip]));
	}
	const windowsPrinter = getWindowsReceiptPrinter();
	if (windowsPrinter && window.electronAPI?.print?.printReport) {
		const result = await window.electronAPI.print.printReport(html, { deviceName: windowsPrinter });
		if (result?.success) return;
	}
	printHtml(html);
}

/** Inside the Android app there are no pop-up windows: fetch the print view and print it in place. */
async function printUrlInApp(url: string): Promise<boolean> {
	if (!insideAndroidApp()) return false;
	const res = await fetch(url.replace("&trigger_print=1", ""), { credentials: "include" });
	if (!res.ok) throw new Error(`print view ${res.status}`);
	await printReceiptHtml(await res.text());
	return true;
}

export interface PrintInvoiceOptions {
	format?: string;
	doctype?: "Sales Invoice" | "POS Invoice";
	/** Print the order's notes on the customer's receipt too (off by default). */
	notes?: boolean;
}

/**
 * Print an HTML document from a hidden iframe. Unlike window.open, this is not caught by
 * popup blockers after an await, and needs no network.
 */
export function printHtml(html: string): HTMLIFrameElement {
	const frame = document.createElement("iframe");
	// Network printer only on this device: the paper goes to it (or waits), no print window.
	if (networkOnlySync()) {
		void printNetworkOnly(html);
		return frame;
	}
	// Inside the Android app: hand the document to Android printing (a WebView cannot print an iframe).
	const android = (window as unknown as { XPOSAndroid?: { printHtml?: (h: string, t: string) => void } })
		.XPOSAndroid;
	if (android?.printHtml) {
		android.printHtml(html, document.title || "XPOS");
		return frame;
	}
	frame.setAttribute("aria-hidden", "true");
	Object.assign(frame.style, {
		position: "fixed",
		right: "0",
		bottom: "0",
		width: "0",
		height: "0",
		border: "0",
	});
	frame.onload = () => {
		const win = frame.contentWindow;
		if (!win) return;
		win.onafterprint = () => setTimeout(() => frame.remove(), 0);
		// Give the logo a moment to load before the print dialog snapshots the page.
		setTimeout(() => {
			win.focus();
			win.print();
		}, 250);
	};
	frame.srcdoc = html;
	document.body.appendChild(frame);
	return frame;
}

/**
 * Shared invoice printing helpers used by the payment dialog (genuine receipt),
 * the terminal backup receipt, and the cashier settlement screen.
 */
export function usePrintInvoice() {
	const posStore = usePosStore();

	function resolveDoctype(): "Sales Invoice" | "POS Invoice" {
		return xpos.boot?.pos_settings?.invoice_type === "POS Invoice" ? "POS Invoice" : "Sales Invoice";
	}

	/** The format the POS Profile's print rules pick for this invoice (online), else the default. */
	async function resolveInvoicePrintFormat(doctype: string, name: string): Promise<string> {
		try {
			const result = await call<{ print_format: string }>(
				"xpos.api.print_formats.get_invoice_print_format",
				{ doctype, name },
			);
			if (result?.print_format) return result.print_format;
		} catch {
			/* offline or no read access: fall back to the profile default */
		}
		return posStore?.defaultPrintFormat || "XPOS Thermal Receipt";
	}

	/**
	 * Open the server print view (reprints included) with the rule-selected format.
	 * The window is opened before the lookup so the click still counts as user-initiated.
	 */
	async function openInvoicePrintView(
		name: string,
		doctype: string = posStore.invoiceType || resolveDoctype(),
		options: { notes?: boolean } = {},
	) {
		const notes = options.notes ? "&xpos_notes=1" : "";
		if (networkOnlySync()) {
			const format = await resolveInvoicePrintFormat(doctype, name);
			const url = get_full_url(
				`/printview?doctype=${encodeURIComponent(doctype)}&name=${encodeURIComponent(name)}&format=${encodeURIComponent(format)}&no_letterhead=0${notes}`,
			);
			const res = await fetch(url, { credentials: "include" }).catch(() => null);
			if (res?.ok) await printReceiptHtml(await res.text());
			else showError(__("This copy needs the internet."));
			return;
		}
		const printWindow = insideAndroidApp() ? null : window.open("about:blank", "_blank");
		const format = await resolveInvoicePrintFormat(doctype, name);
		const url = get_full_url(
			`/printview?doctype=${encodeURIComponent(doctype)}&name=${encodeURIComponent(name)}&format=${encodeURIComponent(
				format,
			)}&no_letterhead=0&trigger_print=1${notes}`,
		);
		if (await printUrlInApp(url).catch(() => false)) return;
		if (printWindow) printWindow.location.href = url;
		else window.open(url, "_blank");
	}

	async function printInvoice(invoiceName: string, options: PrintInvoiceOptions = {}) {
		try {
			const doctype = options.doctype || resolveDoctype();
			const printFormat = options.format || (await resolveInvoicePrintFormat(doctype, invoiceName));
			const letterHead = posStore.printSettings?.letter_head || "";

			const baseUrl = window.location.origin;
			const printUrl = `${baseUrl}/printview?doctype=${encodeURIComponent(doctype)}&name=${encodeURIComponent(
				invoiceName,
			)}&format=${encodeURIComponent(printFormat)}&no_letterhead=${letterHead ? "0" : "1"}${options.notes ? "&xpos_notes=1" : ""}`;
			if (await printUrlInApp(printUrl)) {
				call("xpos.api.print_formats.mark_invoice_printed", { doctype, name: invoiceName }).catch(() => {
					/* non-fatal */
				});
				return;
			}
			const printWindow = window.open(printUrl, "_blank");

			if (printWindow) {
				printWindow.onload = () => {
					printWindow.onafterprint = () => {
						printWindow.close();
					};
					setTimeout(() => {
						printWindow.print();
					}, 500);
					call("xpos.api.print_formats.mark_invoice_printed", {
						doctype,
						name: invoiceName,
					}).catch(() => {
						/* non-fatal: reprint control is best-effort */
					});
				};
			} else {
				window.open(printUrl, "_blank");
			}
		} catch (error) {
			console.error("Print error:", error);
			showError(__("Failed to print invoice"));
		}
	}

	async function printInvoiceLocal(localId: number, options: { notes?: boolean } = {}) {
		try {
			if (!window.electronAPI?.db || !window.electronAPI?.print) {
				showError(__("Print not available"));
				return;
			}

			const invoice = await window.electronAPI.db.getPendingInvoice(localId);
			if (!invoice) {
				showError(__("Invoice not found for printing"));
				return;
			}
			const snapshot = (invoice.data as Record<string, unknown>)?.receipt as
				| ReceiptSnapshot
				| undefined;
			const context = await getCachedReceiptContext(posStore.profileName);

			if (snapshot && context) {
				if (!snapshot.name) snapshot.name = `LOCAL-${localId}`;
				if (options.notes) (snapshot as ReceiptSnapshot & { print_notes?: boolean }).print_notes = true;
				const html = buildReceiptHtml(snapshot, context);
				const printer = cachedReceiptPrinter();
				if (printer && canPrintToNetwork() && (await printToNetwork(html, printer))) return;
				const result = await window.electronAPI.print.printReport(html, {
					deviceName: getWindowsReceiptPrinter() || undefined,
				});
				if (!result?.success) {
					showError(__("Failed to print invoice locally"));
				}
				return;
			}

			await window.electronAPI.print.printInvoice({
				localId,
				data: invoice.data,
				customerName: invoice.customer_name || "",
				grandTotal: invoice.grand_total,
				isReturn: invoice.is_return,
				printFormat: posStore.printSettings?.print_format || "POS Invoice",
				letterHead: posStore.printSettings?.letter_head || "",
				companyName: posStore.posProfile?.company || "",
			});
		} catch (error) {
			console.error("Local print error:", error);
			showError(__("Failed to print invoice locally"));
		}
	}

	/**
	 * Print a sale that exists only on this device. The server's print view is unreachable
	 * offline, so the receipt is built from the sale's snapshot and the cached receipt layout.
	 */
	async function printReceiptOffline(snapshot: ReceiptSnapshot): Promise<boolean> {
		try {
			const context = await getCachedReceiptContext(posStore.profileName);
			if (!context) {
				showError(
					__(
						"The receipt layout is not available offline. Reprint this sale from Order History once back online.",
					),
				);
				return false;
			}
			await printReceiptHtml(buildReceiptHtml(snapshot, context));
			return true;
		} catch (error) {
			console.error("Offline print error:", error);
			showError(__("Failed to print invoice"));
			return false;
		}
	}

	/** "Print last receipt": a sale kept on this computer prints from here (no internet needed);
	 * one on the server from its print view. */
	async function printLast() {
		const name = posStore.lastInvoiceName;
		if (!name) {
			showError(__("No sale to print yet on this computer."));
			return;
		}
		const local = /^LOCAL-(\d+)$/.exec(name);
		if (local) return printInvoiceLocal(Number(local[1]));
		const { useOfflineStore } = await import("@/stores/offlineStore");
		if (!useOfflineStore().isOnline) {
			const { getAllPendingInvoices } = await import("@/services/dbBridge");
			const rows = ((await getAllPendingInvoices().catch(() => [])) || []) as unknown as { id: number; server_name?: string }[];
			const row = rows.find((r) => r.server_name === name);
			if (row) return printInvoiceLocal(Number(row.id));
		}
		return openInvoicePrintView(name);
	}

	return { printInvoice, printInvoiceLocal, printReceiptOffline, openInvoicePrintView, printLast };
}
