/**
 * The packing paper: when the branch turns it on, it prints together with the kitchen ticket (the
 * packer gets the bags, drinks and sauces ready while the kitchen cooks), and a change to the order
 * prints the change only. It goes to the branch's packing printer; with none, to the cashier's own
 * printer only when the branch says so, else nothing.
 * (A branch that doesn't send orders to the kitchen gets it when the order is paid, as before.)
 */
import { printHtml, printReceiptHtml } from "@/composables/usePrintInvoice";
import { getCachedReceiptContext } from "@/services/dbBridge";
import { canPrintToNetwork, printToNetwork } from "@/services/networkPrinter";
import { buildReceiptHtml } from "@/services/receiptTemplate";
import { orderNumber } from "@/services/lanScreens";
import type { ReceiptSnapshot } from "@/types/pos.types";
import { __ } from "@/lib/translate";

export interface PackingProfile {
	name?: string;
	xpos_packing_copy?: string | null;
	xpos_packing_printer_ip?: string | null;
	xpos_packing_printer_port?: number | null;
	xpos_packing_paper_width?: string | null;
	xpos_packing_at_cashier?: number | boolean | null;
}

export interface PackingSlip {
	/** The heading (default: Packing). */
	title?: string;
	ticketNo?: number | null;
	invoice?: string;
	orderType?: string;
	table?: string;
	customer?: string;
	notes?: string;
	/** When the order was made (default: now). */
	at?: Date;
	items: { item_name: string; qty: number; notes?: string | null }[];
}

/** Where the packing paper prints: the packing printer, the cashier's printer, or nowhere. */
function packingTarget(profile: PackingProfile | null | undefined): "network" | "cashier" | "" {
	if (String(profile?.xpos_packing_printer_ip || "").trim()) return "network";
	return profile?.xpos_packing_at_cashier ? "cashier" : "";
}

/** The packing paper of what just went to the kitchen (the whole order, or a change to it). */
export async function printPackingWithKitchen(
	profile: PackingProfile | null | undefined,
	order: { ticketNo?: number | null; invoice?: string; orderType?: string; table?: string; customer?: string; notes?: string; first: boolean },
	rows: { item_name: string; qty: number; notes?: string | null }[],
): Promise<void> {
	if (!packingCopy(profile) || !packingTarget(profile) || !rows.length) return;
	const items = rows.map((r) =>
		Number(r.qty) < 0 ? { item_name: `✖ ${__("Cancelled")}: ${r.item_name}`, qty: -Number(r.qty), notes: r.notes } : { item_name: r.item_name, qty: Number(r.qty), notes: r.notes },
	);
	const slip: PackingSlip = {
		title: order.first ? `📦 ${__("Packing")}` : `📦 ${__("Packing")} — ${__("Change")}`,
		ticketNo: order.ticketNo,
		invoice: order.invoice,
		orderType: order.orderType,
		table: order.table,
		customer: order.customer,
		// The order's notes once (with the whole order); a change carries only its items' notes.
		notes: order.first ? order.notes : "",
		items,
	};
	await sendPacking(profile, buildPackingSlipHtml(slip));
}

async function sendPacking(profile: PackingProfile | null | undefined, html: string): Promise<void> {
	const target = packingTarget(profile);
	if (target === "cashier") {
		await printReceiptHtml(html);
		return;
	}
	if (target !== "network") return;
	const printer = { ip: String(profile?.xpos_packing_printer_ip || "").trim(), port: Number(profile?.xpos_packing_printer_port) || 9100, paper_width: profile?.xpos_packing_paper_width || "80mm" };
	if (canPrintToNetwork() && (await printToNetwork(html, printer))) return;
	printHtml(html);
}

export function packingCopy(profile: PackingProfile | null | undefined): "" | "Invoice" | "Slip" {
	const kind = String(profile?.xpos_packing_copy || "");
	return kind === "Invoice" || kind === "Slip" ? kind : "";
}

function esc(value: unknown): string {
	return String(value ?? "")
		.replace(/&/g, "&amp;")
		.replace(/</g, "&lt;")
		.replace(/>/g, "&gt;")
		.replace(/"/g, "&quot;");
}

function qty(q: number): string {
	const a = Math.abs(q);
	return Number.isInteger(a) ? String(a) : a.toFixed(2).replace(/\.?0+$/, "");
}

export function buildPackingSlipHtml(slip: PackingSlip): string {
	const rows = slip.items
		.filter((r) => r.qty)
		.map(
			(r) => `<tr><td class="qty">${qty(r.qty)}</td><td class="name">${esc(r.item_name)}${
				r.notes ? `<div class="note">» ${esc(r.notes)}</div>` : ""
			}</td></tr>`,
		)
		.join("");
	const meta = [slip.orderType ? esc(__(slip.orderType)) : "", slip.table ? `${esc(__("Table"))}: ${esc(slip.table)}` : ""]
		.filter(Boolean)
		.join(" — ");
	// The receipt's number (the same one the kitchen calls out).
	const no = orderNumber({ order_no: slip.invoice || "", ticket_no: slip.ticketNo || 0 });
	const when = slip.at && !Number.isNaN(slip.at.getTime()) ? slip.at : new Date();
	const time = when.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
	return `<!doctype html><html dir="auto"><head><meta charset="utf-8"><title>Packing</title>
	<style>
		@page { size: 80mm auto; margin: 2mm; }
		* { box-sizing: border-box; }
		body { font-family: Tahoma, "Segoe UI", Arial, sans-serif; margin: 0 auto; color: #000; width: 72mm; max-width: 100%; overflow-wrap: anywhere; }
		.head { text-align: center; font-size: 14px; font-weight: bold; border-bottom: 1px dashed #000; padding-bottom: 2px; }
		.no { text-align: center; font-size: 40px; font-weight: bold; line-height: 1.1; margin: 4px 0 2px; }
		.no .pre { display: block; font-size: 11px; font-weight: normal; }
		.meta { text-align: center; font-size: 16px; font-weight: bold; }
		.small { text-align: center; font-size: 11px; margin-bottom: 4px; border-bottom: 1px dashed #000; padding-bottom: 4px; }
		table { width: 100%; border-collapse: collapse; }
		td { vertical-align: top; padding: 3px 0; font-size: 16px; border-bottom: 1px dotted #999; }
		td.qty { width: 12mm; font-weight: bold; font-size: 18px; text-align: center; }
		td.name { font-weight: bold; unicode-bidi: plaintext; text-align: start; }
		.note { font-weight: normal; font-size: 14px; unicode-bidi: plaintext; }
		.order-note { margin-top: 4px; border: 1px solid #000; padding: 3px; font-size: 14px; unicode-bidi: plaintext; }
	</style></head><body>
	<div class="head">${esc(slip.title || __("Packing"))}</div>
	<div class="no">#${esc(no.big)}${no.small ? `<span class="pre">${esc(no.small)}</span>` : ""}</div>
	${meta ? `<div class="meta">${meta}</div>` : ""}
	${slip.customer ? `<div class="meta">${esc(slip.customer)}</div>` : ""}
	<div class="small">${esc(time)}</div>
	<table>${rows}</table>
	${slip.notes ? `<div class="order-note">${esc(slip.notes)}</div>` : ""}
	</body></html>`;
}

/** The packing copy of a paid order, for a branch that doesn't send orders to the kitchen. */
/**
 * A table moved or merged after its order went to the kitchen: a small paper for the packing
 * station (the packing printer, or the cashier's printer when the branch says so), so the food
 * goes to the new table. Never opens a print window.
 */
export async function printTableMoveSlip(
	profile: PackingProfile | null | undefined,
	move: { kind: "move" | "merge"; from: string; to: string; order?: string; cashier?: string },
): Promise<boolean> {
	const target = packingTarget(profile);
	if (!target) return false;
	const title = move.kind === "move" ? `🔁 ${__("Table moved")}` : `🔁 ${__("Tables merged")}`;
	const line = move.kind === "move" ? __("From {0} to {1}", [move.from, move.to]) : __("{0} merged into {1}", [move.from, move.to]);
	const time = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
	const html = `<!doctype html><html dir="auto"><head><meta charset="utf-8"><style>
		@page { size: 80mm auto; margin: 2mm; } * { box-sizing: border-box; }
		body { font-family: Tahoma, "Segoe UI", Arial, sans-serif; margin: 0 auto; width: 72mm; max-width: 100%; color: #000; text-align: center; }
		.t { font-size: 18px; font-weight: bold; border-bottom: 1px dashed #000; padding-bottom: 3px; }
		.m { font-size: 24px; font-weight: bold; margin: 8px 0; unicode-bidi: plaintext; }
		.s { font-size: 12px; }
	</style></head><body><div class="t">${esc(title)}</div><div class="m">${esc(line)}</div>${
		move.order ? `<div class="s">${esc(__("Order"))}: ${esc(move.order)}</div>` : ""
	}<div class="s">${esc(time)}${move.cashier ? ` · ${esc(move.cashier)}` : ""}</div></body></html>`;
	if (target === "cashier") {
		await printReceiptHtml(html);
		return true;
	}
	const printer = { ip: String(profile?.xpos_packing_printer_ip || "").trim(), port: Number(profile?.xpos_packing_printer_port) || 9100, paper_width: profile?.xpos_packing_paper_width || "80mm" };
	return canPrintToNetwork() ? await printToNetwork(html, printer) : false;
}

export async function printPackingCopy(
	profile: PackingProfile | null | undefined,
	slip: PackingSlip,
	receipt?: ReceiptSnapshot | null,
): Promise<void> {
	const kind = packingCopy(profile);
	if (!kind || !packingTarget(profile)) return;
	let html = "";
	if (kind === "Invoice" && receipt) {
		try {
			const context = await getCachedReceiptContext(profile?.name || "");
			if (context) html = buildReceiptHtml(receipt, context);
		} catch {
			/* no receipt layout here: the slip is printed instead */
		}
	}
	if (!html) html = buildPackingSlipHtml(slip);
	await sendPacking(profile, html);
}

/** The number printed on the receipt: a sale kept on this computer (LOCAL-15) shows as BR01-POS02-15. */
export async function receiptNumber(name: string, profileName: string): Promise<string> {
	// LOCAL-12 (sale kept on this computer) -> BR01-POS02-12; OUT-5 (order out offline) -> BR01-POS02-OUT5.
	if (!/^(LOCAL|OUT)-/.test(name || "")) return name || "";
	// LOCAL-HELD-53 (an order placed on this computer, not paid yet) -> BR01-POS02-O53.
	if (name.startsWith("LOCAL-HELD-")) {
		let c = "";
		try {
			c = (await getCachedReceiptContext(profileName))?.device_code || "";
		} catch {
			c = "";
		}
		return `${c ? `${c}-` : "#"}O${name.slice(11)}`;
	}
	let code = "";
	try {
		code = (await getCachedReceiptContext(profileName))?.device_code || "";
	} catch {
		code = "";
	}
	if (name.startsWith("OUT-")) return `${code ? `${code}-` : "#"}OUT${name.slice(4)}`;
	return name.replace(/^LOCAL-/, code ? `${code}-` : "#");
}
