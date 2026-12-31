import qrcode from "qrcode-generator";
import { mediaUrl } from "@/services/electronBridge";
import { formatFor, formatWithSymbol } from "@/composables/useCurrency";
import type { IssuedGiftCard, ReceiptContext, ReceiptSnapshot } from "@/types/pos.types";
import { __ } from "@/lib/translate";
import { formatFloat, formatQty } from "@/utils/numberFormat";

function esc(value: unknown): string {
	return String(value ?? "")
		.replace(/&/g, "&amp;")
		.replace(/</g, "&lt;")
		.replace(/>/g, "&gt;")
		.replace(/"/g, "&quot;");
}

function fmtMoney(amount: number, currency: string): string {
	return formatWithSymbol(currency, Number(amount || 0));
}

function fmtNative(amount: number, currency: string): string {
	return `${currency} ${formatFor(currency, amount)}`;
}

function fmtDate(date: string): string {
	const parts = String(date || "").split("-");
	if (parts.length === 3) return `${parts[2]}-${parts[1]}-${parts[0]}`;
	return date || "";
}

function fmtTime(time: string): string {
	const parts = String(time || "").split(":");
	if (parts.length < 2) return time || "";
	let hour = Number(parts[0]);
	const minute = parts[1];
	const period = hour >= 12 ? "PM" : "AM";
	hour = hour % 12 || 12;
	return `${String(hour).padStart(2, "0")}:${minute} ${period}`;
}

/** What the manager can change from the Receipt Design screen. */
/** An address without the "-" placeholders kept for empty parts (old addresses: "street، -، -"). */
export function cleanAddress(text?: string | null): string {
	return String(text || "")
		.split(/[،,]/)
		.map((p) => p.trim())
		.filter((p) => p && !/^[-—]+$/.test(p))
		.join("، ");
}

export interface ReceiptDesign {
	font: string;
	font_size: number;
	show_logo: boolean;
	logo_size: number;
	show_name: boolean;
	name_size: number;
	header_text: string;
	show_address: boolean;
	show_phone: boolean;
	show_tax_id: boolean;
	show_cashier: boolean;
	/** The cashier computer the sale came from (BR04-POS02). */
	show_device: boolean;
	show_customer: boolean;
	show_item_code: boolean;
	show_notes: boolean;
	show_payments: boolean;
	total_size: number;
	thank_you: string;
	footer_text: string;
	show_invoice_code: boolean;
	separator: string;
}

export const DEFAULT_RECEIPT_DESIGN: ReceiptDesign = {
	font: "Tahoma",
	font_size: 12,
	show_logo: true,
	logo_size: 70,
	show_name: true,
	name_size: 20,
	header_text: "",
	show_address: true,
	show_phone: true,
	show_tax_id: false,
	show_cashier: true,
	show_device: false,
	show_customer: true,
	show_item_code: false,
	show_notes: true,
	show_payments: true,
	total_size: 18,
	thank_you: "",
	footer_text: "",
	show_invoice_code: true,
	separator: "dashed",
};

function designCss(d: ReceiptDesign): string {
	const font = `'${d.font.replace(/'/g, "")}', Tahoma, Arial, sans-serif`;
	const line = d.separator === "solid" ? "solid" : d.separator === "dotted" ? "dotted" : "dashed";
	return `
.receipt-container{font-family:${font}!important;font-size:${d.font_size}px!important;direction:rtl;text-align:right;color:#000}
.receipt-container *{font-family:inherit!important}
.receipt-container .item-name,.receipt-container .meta-row,.receipt-container .payment-row,.receipt-container .total-row,.receipt-container .items-header{font-size:${d.font_size}px!important}
.receipt-container .header-top{display:flex;flex-direction:column;align-items:center;gap:4px;text-align:center}
.receipt-container .store-logo-left{width:${d.logo_size}px!important;height:auto!important;max-height:none!important;margin:0 auto}
.receipt-container .store-name-right{font-size:${d.name_size}px!important;font-weight:800;text-align:center}
.receipt-container .store-detail,.receipt-container .store-tax-id,.receipt-container .receipt-header-html{text-align:center}
.receipt-container .total-row.highlight,.receipt-container .total-row.highlight *{font-size:${d.total_size}px!important;font-weight:800}
.receipt-container hr.div-dashed,.receipt-container hr.div-solid{border:0;border-top:1px ${line} #000;margin:6px 0}
.receipt-container hr.div-double{border:0;border-top:3px double #000;margin:6px 0}
.receipt-container .item-detail-line,.receipt-container .items-header,.receipt-container .meta-row,.receipt-container .total-row,.receipt-container .payment-row{display:flex;justify-content:space-between;gap:4px}
.receipt-container .col-desc{flex:1}
.receipt-container .thank-you{text-align:center;font-weight:800;font-size:${d.font_size + 2}px}
.receipt-container .receipt-footer,.receipt-container .barcode-section{text-align:center}
.receipt-container .powered-by{display:none}
.receipt-container .delivery-block{border:1px dashed #000;border-radius:4px;padding:4px 6px;margin:6px 0}
.receipt-container .delivery-address{font-weight:700;margin:2px 0}
.receipt-container .loc-qr{display:flex;flex-direction:column;align-items:center;gap:2px;margin-top:4px;font-size:${d.font_size - 1}px}
.receipt-container .loc-qr svg{width:110px;height:110px}
.receipt-container .collect-box{border:2px solid #000;border-radius:4px;padding:6px;margin:8px 0;text-align:center;font-size:${d.font_size + 2}px}
.receipt-container .collect-note{font-size:${d.font_size - 1}px;font-weight:400}
.receipt-container .invoice-barcode{font-size:${d.font_size}px!important;letter-spacing:1px;word-break:break-all}
`;
}

export function buildReceiptHtml(snapshot: ReceiptSnapshot, ctx: ReceiptContext): string {
	const d: ReceiptDesign = { ...DEFAULT_RECEIPT_DESIGN, ...((ctx as { design?: Partial<ReceiptDesign> }).design || {}) };
	const currency = ctx.currency;
	const money = (amount: number) => fmtMoney(amount, currency);
	const isReturn = snapshot.is_return;

	// Receipts print from their own window: a site-relative logo must carry the server address.
	const logoUrl = ctx.company_logo?.startsWith("/")
		? mediaUrl(ctx.company_logo) || (typeof window !== "undefined" ? window.location.origin + ctx.company_logo : ctx.company_logo)
		: ctx.company_logo;
	const logo = d.show_logo && logoUrl
		? `<img class="store-logo-left" src="${esc(logoUrl)}" alt="${esc(ctx.company_name)}" />`
		: "";

	const contactLine = [
		d.show_phone && ctx.company_phone ? `${esc(__("Tel"))}: ${esc(ctx.company_phone)}` : "",
	]
		.filter(Boolean)
		.join(" &bull; ");

	const itemsHtml = snapshot.items
		.map((item) => {
			const codeLine =
				d.show_item_code && item.item_code && item.item_code !== item.item_name
					? `<span style="font-size:9px;color:#333;font-weight:600;">${esc(item.item_code)}</span>`
					: "";
			const uomLine =
				item.uom && item.uom !== "Nos" && item.uom !== "Unit"
					? `<div class="item-extras">UOM: ${esc(item.uom)}</div>`
					: "";
			const serialLine = item.serial_no
				? `<div class="item-extras">S/N: ${esc(item.serial_no)}</div>`
				: "";
			const batchLine = item.batch_no
				? `<div class="item-extras">Batch: ${esc(item.batch_no)}</div>`
				: "";
			let discountLine = "";
			if (item.discount_percentage && item.discount_percentage > 0) {
				discountLine = ctx.print_discount_amount
					? `<div class="item-discount">${esc(__("Discount"))}: ${money(item.discount_amount || 0)}</div>`
					: `<div class="item-discount">${esc(__("Discount"))}: ${formatFloat(item.discount_percentage)}%</div>`;
			} else if (item.discount_amount && item.discount_amount > 0) {
				discountLine = `<div class="item-discount">${esc(__("Discount"))}: ${money(item.discount_amount)}</div>`;
			}
			const notesLine = d.show_notes && item.pos_notes && (snapshot as { print_notes?: boolean }).print_notes
				? `<div class="item-extras" style="font-style:italic;">&#9998; ${esc(item.pos_notes)}</div>`
				: "";
			return `
    <div class="item-row">
        <div class="item-name">${esc(item.item_name)}</div>
        <div class="item-detail-line">
            <span class="col-desc" style="flex:1;">${codeLine}</span>
            <span class="col-qty">${formatQty(item.qty)}</span>
            <span class="col-rate">${formatFor(currency, item.rate)}</span>
            <span class="col-amt">${formatFor(currency, item.amount)}</span>
        </div>
        ${uomLine}${serialLine}${batchLine}${discountLine}${notesLine}
    </div>`;
		})
		.join("");

	const taxesHtml = snapshot.taxes
		.map(
			(tax) => `
        <div class="total-row tax">
            <span class="total-label">${esc(tax.description || "Tax")}${
				tax.rate ? ` (${tax.rate}%)` : ""
			}${tax.included_in_print_rate ? ' <span style="font-size:7px;">Incl.</span>' : ""}</span>
            <span class="total-value">${money(tax.amount)}</span>
        </div>`,
		)
		.join("");

	const discountRow =
		snapshot.total_discount > 0.001
			? `
        <div class="total-row discount">
            <span class="total-label">${esc(__("Discount"))}</span>
            <span class="total-value">-${money(snapshot.total_discount)}</span>
        </div>`
			: "";

	const netTotalRow =
		Math.abs(snapshot.net_total - snapshot.subtotal) > 0.001
			? `
        <div class="total-row">
            <span class="total-label">${esc(__("Net Total"))}</span>
            <span class="total-value">${money(snapshot.net_total)}</span>
        </div>`
			: "";

	const paymentRowHtml = (p: ReceiptSnapshot["payments"][number]) => {
		const isForeign = !!p.currency && p.currency !== currency && p.native_amount !== undefined;
		const headline = isForeign
			? fmtNative(Math.abs(p.native_amount!), p.currency!)
			: money(Math.abs(p.amount));
		const rateLine = isForeign
			? `
        <div class="payment-rate-line" style="font-size:8px;color:#555;padding-left:6px;">
            @ ${formatFor(currency, p.exchange_rate || 0)}${
				p.rate_date ? ` (${fmtDate(p.rate_date)})` : ""
			} = ${money(Math.abs(p.amount))}
        </div>`
			: "";
		return `
        <div class="payment-row">
            <span>${esc(__(p.mode_of_payment))}</span>
            <span style="font-weight:700;">${headline}</span>
        </div>${rateLine}`;
	};

	const changeLegs = snapshot.change_legs || [];

	const changeHtml =
		snapshot.change > 0.01
			? changeLegs.length
				? `
        <hr class="div-dashed">
        <div class="total-row" style="font-size:9px;font-weight:700;text-transform:uppercase;color:#000;margin-bottom:2px;">
            <span>${esc(__("Change"))}</span>
        </div>
        ${changeLegs
			.map(
				(leg) => `
        <div class="payment-row change-leg-row">
            <span>${esc(__(leg.mode_of_payment))}</span>
            <span>${
				leg.currency && leg.currency !== currency
					? fmtNative(leg.amount, leg.currency)
					: money(leg.amount)
			}</span>
        </div>`,
			)
			.join("")}
        <div class="payment-row change-row" style="font-weight:700;">
            <span>${esc(__("Change"))}</span>
            <span>${money(snapshot.change)}</span>
        </div>`
				: `
        <hr class="div-dashed">
        <div class="payment-row change-row">
            <span>${esc(__("Change"))}</span>
            <span>${money(snapshot.change)}</span>
        </div>`
			: "";

	const paymentsHtml = d.show_payments && snapshot.payments.length
		? `
    <hr class="div-dashed">
    <div class="payments-section">
        <div class="total-row" style="font-size:9px;font-weight:700;text-transform:uppercase;color:#000;margin-bottom:2px;">
            <span>${esc(__("Payment"))}</span>
        </div>
        ${snapshot.payments.map(paymentRowHtml).join("")}
        ${changeHtml}
    </div>`
		: "";

	const totalItems = snapshot.items.length;

	const L = (t: string) => esc(__(t));
	const dl = snapshot.delivery;
	// Location QR: the driver scans it and Google Maps opens on the customer's door.
	let qrHtml = "";
	if (dl?.location && /^-?\d+(\.\d+)?,-?\d+(\.\d+)?$/.test(dl.location)) {
		try {
			const qr = qrcode(0, "M");
			qr.addData(`https://maps.google.com/?q=${dl.location}`);
			qr.make();
			qrHtml = `<div class="loc-qr">${qr.createSvgTag({ cellSize: 3, margin: 0, scalable: true })}<div>${L("Scan for the location")}</div></div>`;
		} catch {
			qrHtml = "";
		}
	}
	const deliveryHtml = dl
		? `<div class="delivery-block">
        ${dl.phone ? `<div class="meta-row"><span class="meta-label">${L("Phone")}:</span><span class="meta-value" dir="ltr">${esc(dl.phone)}</span></div>` : ""}
        ${cleanAddress(dl.address) ? `<div class="delivery-address"><b>${L("Address")}:</b> ${esc(cleanAddress(dl.address))}</div>` : ""}
        ${dl.zone ? `<div class="meta-row"><span class="meta-label">${L("Zone")}:</span><span class="meta-value">${esc(dl.zone)}</span></div>` : ""}
        ${dl.driver ? `<div class="meta-row"><span class="meta-label">${L("Driver")}:</span><span class="meta-value">${esc(dl.driver)}</span></div>` : ""}
        ${qrHtml}
    </div>`
		: "";
	const collect = dl?.unpaid
		? `<div class="collect-box">${L("Unpaid – the driver collects")}: <b>${fmtMoney(snapshot.grand_total + (dl.driver_fee || 0), currency)}</b>${
				dl.driver_fee ? `<div class="collect-note">${L("Includes delivery fee for the driver")}: ${fmtMoney(dl.driver_fee, currency)}</div>` : ""
			}</div>`
		: "";

	const header = d.header_text ? esc(d.header_text).replace(/\n/g, "<br>") : ctx.receipt_header;
	const footer = d.footer_text ? esc(d.footer_text).replace(/\n/g, "<br>") : ctx.receipt_footer;
	const thanks = d.thank_you || __("Thank you for your visit");

	return `<style>${ctx.css}${designCss(d)}</style>
<div class="receipt-container">
    <div class="receipt-header">
        <div class="header-top">
            ${logo}
            ${d.show_name ? `<div class="store-name-right">${esc(ctx.company_name)}</div>` : ""}
            ${ctx.branch && ctx.branch !== ctx.company_name ? `<div style="text-align:center;font-weight:700">${L("Branch")}: ${esc(ctx.branch)}</div>` : ""}
        </div>
        ${header ? `<div class="receipt-header-html">${header}</div>` : ""}
        <div class="store-detail">
            ${d.show_address && ctx.company_address ? `${esc(ctx.company_address)}<br>` : ""}
            ${contactLine}
        </div>
        ${d.show_tax_id && ctx.company_tax_id ? `<div class="store-tax-id">${L("Tax ID")}: ${esc(ctx.company_tax_id)}</div>` : ""}
    </div>

    ${isReturn ? `<div class="return-banner">${esc(__("Return"))}</div>` : ""}
    ${(snapshot as { xpos_copy?: boolean }).xpos_copy ? `<div class="return-banner">${esc(__("Customer copy"))}</div>` : ""}
    ${(snapshot as { xpos_unpaid?: boolean }).xpos_unpaid ? `<div class="return-banner">${esc(__("Pro-forma bill — not paid yet"))}</div>` : ""}

    <hr class="div-dashed">

    <div class="invoice-meta">
        <div class="meta-row">
            <span class="meta-label">${L("Invoice")}:</span>
            <span class="meta-value invoice-number">${esc(String(snapshot.name || "").replace(/^LOCAL-/, ctx.device_code ? `${ctx.device_code}-` : "#"))}</span>
        </div>
        <div class="meta-row">
            <span class="meta-label">${L("Date")}:</span>
            <span class="meta-value">${fmtDate(snapshot.posting_date)} ${fmtTime(snapshot.posting_time)}</span>
        </div>
        ${
			d.show_cashier && snapshot.cashier
				? `<div class="meta-row">
            <span class="meta-label">${L("Cashier")}:</span>
            <span class="meta-value">${esc(snapshot.cashier)}</span>
        </div>`
				: ""
		}
        ${
			d.show_device && ((snapshot as { xpos_device?: string }).xpos_device || ctx.device_code)
				? `<div class="meta-row">
            <span class="meta-label">${L("Device")}:</span>
            <span class="meta-value" dir="ltr">${esc(String((snapshot as { xpos_device?: string }).xpos_device || ctx.device_code))}</span>
        </div>`
				: ""
		}
    </div>

    ${
		d.show_customer && snapshot.customer_name
			? `<div class="customer-section">
        <div class="meta-row">
            <span class="meta-label">${L("Customer")}:</span>
            <span class="customer-name">${esc(snapshot.customer_name)}</span>
        </div>
    </div>`
			: ""
	}
    ${deliveryHtml}${"" /* delivery */
	}

    <hr class="div-solid">

    <div class="items-header">
        <span class="col-desc">${L("Item")}</span>
        <span class="col-qty">${L("Qty")}</span>
        <span class="col-rate">${L("Price")}</span>
        <span class="col-amt">${L("Total")}</span>
    </div>
    ${itemsHtml}

    <hr class="div-double">

    <div class="totals-section">
        <div class="total-row" style="font-size:9px;color:#333;">
            <span class="total-label">${L("Items")}: ${totalItems} &bull; ${L("Qty")}: ${formatQty(snapshot.total_qty)}</span>
        </div>
        <div class="total-row">
            <span class="total-label">${L("Subtotal")}</span>
            <span class="total-value">${money(snapshot.subtotal)}</span>
        </div>
        ${discountRow}
        ${netTotalRow}
        ${taxesHtml}
        <hr class="div-solid">
        <div class="total-row highlight">
            <span class="total-label">${isReturn ? L("Refund") : L("Total")}</span>
            <span class="total-value">${money(Math.abs(snapshot.grand_total))}</span>
        </div>
    </div>

    ${paymentsHtml}
    ${collect}

    ${
		// The order's notes: on the driver's copy, or when the cashier prints "with the notes".
		snapshot.notes && ((snapshot as { print_notes?: boolean }).print_notes || (snapshot as { print_order_notes?: boolean }).print_order_notes)
			? `<hr class="div-dashed">
    <div style="font-size:9px;color:#000;padding:2px 0;"><strong>${esc(__("Notes"))}:</strong> ${esc(snapshot.notes)}</div>`
			: ""
	}

    ${d.show_invoice_code ? `<div class="barcode-section"><span class="invoice-barcode">${esc(snapshot.name)}</span></div>` : ""}

    <div class="receipt-footer">
        ${
			isReturn
				? `<div class="thank-you">${esc(__("Return"))}</div>`
				: `<div class="thank-you">${esc(thanks)}</div>`
		}
        ${footer ? `<div class="receipt-footer-html">${footer}</div>` : ""}
        <div class="powered-by">Powered by XPOS &bull; ${new Date().getFullYear()}</div>
    </div>
</div>`;
}

/** A slip carrying the full code of each card just sold, printed once at the till. */
export function buildGiftCardSlipHtml(cards: IssuedGiftCard[]): string {
	const blocks = cards
		.map(
			(card) => `
		<div class="card">
			<div class="title">${esc(__("Gift Card"))}</div>
			<div class="code">${esc(card.code)}</div>
			<div class="value">${esc(fmtMoney(card.amount, card.currency))}</div>
			${card.valid_upto ? `<div class="small">${esc(__("Valid until {0}", [fmtDate(card.valid_upto)]))}</div>` : ""}
			<div class="small">${esc(__("Anyone holding this code can spend it. Keep it safe."))}</div>
		</div>`,
		)
		.join("");
	return `<!doctype html><html><head><meta charset="utf-8"><style>
		body { font-family: monospace; width: 72mm; margin: 0 auto; }
		.card { text-align: center; padding: 8px 0; border-bottom: 1px dashed #000; }
		.title { font-weight: bold; }
		.code { font-size: 18px; font-weight: bold; letter-spacing: 2px; margin: 6px 0; }
		.value { font-size: 16px; }
		.small { font-size: 11px; margin-top: 4px; }
	</style></head><body>${blocks}</body></html>`;
}
