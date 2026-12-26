/**
 * Printing to network (IP) thermal printers, e.g. a kitchen printer at 192.168.1.50:9100.
 *
 * A browser cannot open a raw connection to a printer, so this works where the POS runs inside the
 * Android or the desktop app: the app renders the ticket (Arabic included) to an image and sends it
 * as ESC/POS.
 * Everywhere else, and whenever the printer cannot be reached, the normal print dialog is used.
 */
import { call } from "@/services/api";

export interface NetworkPrinter {
	ip: string;
	port?: number;
	paper_width?: string;
}

interface AndroidPrinterBridge {
	printNetwork?: (html: string, ip: string, port: number, widthDots: number, callbackId: string) => void;
	printHtml?: (html: string, title: string) => void;
}

const RECEIPT_KEY = "xpos_receipt_printer";
// Printers typed on this device by a manager (Printers screen), used before the server's: for
// when the settings can't come from the server, or this device needs its own.
const OVERRIDE_KEY = "xpos_printer_overrides";

export interface PrinterOverrides {
	receipt?: NetworkPrinter | null;
	stations?: Record<string, NetworkPrinter>;
}

export function getPrinterOverrides(): PrinterOverrides {
	try {
		return JSON.parse(localStorage.getItem(OVERRIDE_KEY) || "{}") as PrinterOverrides;
	} catch {
		return {};
	}
}

export function setPrinterOverrides(value: PrinterOverrides | null): void {
	if (!value || (!value.receipt?.ip && !Object.keys(value.stations || {}).length)) localStorage.removeItem(OVERRIDE_KEY);
	else localStorage.setItem(OVERRIDE_KEY, JSON.stringify(value));
}

/** This device's own printer for a kitchen section, if a manager set one here. */
export function stationOverride(name?: string | null): NetworkPrinter | null {
	const p = name ? getPrinterOverrides().stations?.[name] : null;
	return p?.ip ? p : null;
}
const pending = new Map<string, (result: { ok: boolean; error?: string }) => void>();

function android(): AndroidPrinterBridge | undefined {
	return (window as unknown as { XPOSAndroid?: AndroidPrinterBridge }).XPOSAndroid;
}

// The Android app reports each job's result here.
(window as unknown as Record<string, unknown>).__xposPrintDone = (id: string, ok: boolean, error?: string) => {
	const resolve = pending.get(id);
	if (resolve) {
		pending.delete(id);
		resolve({ ok, error });
	}
};

type DesktopPrint = (
	html: string,
	ip: string,
	port: number,
	widthDots: number,
) => Promise<{ success: boolean; error?: string }>;

function desktop(): DesktopPrint | undefined {
	const api = (window as unknown as { electronAPI?: { print?: { printNetwork?: DesktopPrint } } }).electronAPI;
	return api?.print?.printNetwork;
}

/** True inside the Android app or the desktop (Windows) app: both talk to IP printers directly. */
export function canPrintToNetwork(): boolean {
	return typeof android()?.printNetwork === "function" || typeof desktop() === "function";
}

/** Printer dots per line: 576 for 80 mm paper, 384 for 58 mm. */
export function widthDots(paper?: string): number {
	return String(paper || "").startsWith("58") ? 384 : 576;
}

/** Send a ready HTML document to an IP printer. Resolves false when it could not be printed there. */
export function printToNetwork(html: string, printer: NetworkPrinter): Promise<boolean> {
	const desktopPrint = desktop();
	if (desktopPrint && printer?.ip) {
		return desktopPrint(html, printer.ip.trim(), Number(printer.port) || 9100, widthDots(printer.paper_width))
			.then((r) => {
				if (!r.success) console.warn("[XPOS] network print failed:", r.error);
				return r.success;
			})
			.catch(() => false);
	}
	const bridge = android();
	if (!bridge?.printNetwork || !printer?.ip) return Promise.resolve(false);
	const id = `p${Date.now()}${Math.random().toString(36).slice(2, 8)}`;
	return new Promise((resolve) => {
		const timer = setTimeout(() => {
			pending.delete(id);
			resolve(false);
		}, 20_000);
		pending.set(id, (result) => {
			clearTimeout(timer);
			if (!result.ok) console.warn("[XPOS] network print failed:", result.error);
			resolve(result.ok);
		});
		bridge.printNetwork!(html, printer.ip.trim(), Number(printer.port) || 9100, widthDots(printer.paper_width), id);
	});
}

export async function refreshReceiptPrinter(posProfile?: string | null): Promise<NetworkPrinter | null> {
	const own = getPrinterOverrides().receipt;
	if (own?.ip) return own;
	if (!posProfile) return cachedReceiptPrinter();
	try {
		const printer = await call<NetworkPrinter>("xpos.api.restaurant.get_receipt_printer", {
			pos_profile: posProfile,
		});
		localStorage.setItem(RECEIPT_KEY, JSON.stringify(printer || {}));
		return printer?.ip ? printer : null;
	} catch {
		return cachedReceiptPrinter();
	}
}

export function cachedReceiptPrinter(): NetworkPrinter | null {
	const own = getPrinterOverrides().receipt;
	if (own?.ip) return own;
	try {
		const printer = JSON.parse(localStorage.getItem(RECEIPT_KEY) || "{}") as NetworkPrinter;
		return printer?.ip ? printer : null;
	} catch {
		return null;
	}
}

// ------------------------------------------------------------------ network printer only (per device)

const ONLY_KEY = "xpos_network_print_only";
const QUEUE_KEY = "xpos_network_print_queue";

/**
 * This device prints only to its network printers: the print window never opens. Set per device
 * (the Printers screen) by the owner / admin. A paper the printer does not take waits here and
 * prints by itself when the printer answers again.
 */
export function networkOnly(): boolean {
	return canPrintToNetwork() && localStorage.getItem(ONLY_KEY) === "1";
}
export function setNetworkOnly(on: boolean): void {
	if (on) localStorage.setItem(ONLY_KEY, "1");
	else localStorage.removeItem(ONLY_KEY);
}

interface QueuedPrint {
	id: string;
	html: string;
	printer: NetworkPrinter;
	at: number;
}
function queue(): QueuedPrint[] {
	try {
		return JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]") as QueuedPrint[];
	} catch {
		return [];
	}
}
function saveQueue(list: QueuedPrint[]) {
	try {
		localStorage.setItem(QUEUE_KEY, JSON.stringify(list.slice(-40)));
	} catch {
		/* full: the oldest go */
		try {
			localStorage.setItem(QUEUE_KEY, JSON.stringify(list.slice(-10)));
		} catch {
			/* nothing more to do */
		}
	}
}
export function waitingPrints(): number {
	return queue().length;
}

async function notify(kind: "error" | "success", text: string) {
	const api = await import("@/services/api");
	if (kind === "error") api.showError(text);
	else api.showSuccess(text);
}

let retrying = false;
async function retryQueue() {
	if (retrying) return;
	const list = queue();
	if (!list.length) return;
	retrying = true;
	try {
		const left: QueuedPrint[] = [];
		let printed = 0;
		for (const job of list) {
			// Papers older than a day are dropped (nobody needs yesterday's ticket).
			if (Date.now() - job.at > 86400000) continue;
			if (await printToNetwork(job.html, job.printer)) printed++;
			else left.push(job);
		}
		saveQueue([...left, ...queue().filter((j) => !list.some((o) => o.id === j.id))]);
		if (printed) {
			const { __ } = await import("@/lib/translate");
			void notify("success", __("{0} waiting paper(s) printed", [printed]));
		}
	} finally {
		retrying = false;
	}
}
if (typeof window !== "undefined") setInterval(() => void retryQueue(), 15000);

/** Network-only printing: to the printer now, or wait for it (never the print window). */
export async function printNetworkOnly(html: string, printer?: NetworkPrinter | null): Promise<void> {
	const { __ } = await import("@/lib/translate");
	const target = printer?.ip ? printer : cachedReceiptPrinter();
	if (!target?.ip) {
		void notify("error", __("No network printer is set for this device (Printers)."));
		return;
	}
	if (await printToNetwork(html, target)) return;
	saveQueue([...queue(), { id: `${Date.now()}${Math.random().toString(36).slice(2, 6)}`, html, printer: target, at: Date.now() }]);
	void notify("error", __("Printer {0} is not answering: the paper will print by itself when it is back.", [target.ip]));
}
