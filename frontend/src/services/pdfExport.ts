/**
 * Save a part of the screen as a PDF file (A4), as it looks on the screen: Arabic, colors and
 * tables stay as they are. What is hidden when printing (print:hidden) is left out, and pages
 * break between table rows, not through them. The libraries load only when a PDF is asked for.
 */

const MARGIN_MM = 8;

function copyValues(from: HTMLElement, to: HTMLElement): void {
	const a = from.querySelectorAll<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>("input, select, textarea");
	const b = to.querySelectorAll<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>("input, select, textarea");
	a.forEach((el, i) => {
		const c = b[i];
		if (!c) return;
		if (el instanceof HTMLSelectElement && c instanceof HTMLSelectElement) {
			// Show the chosen option as plain text (a select draws badly on a picture).
			const span = document.createElement("span");
			span.textContent = el.selectedOptions[0]?.textContent || "";
			span.className = "font-semibold";
			c.replaceWith(span);
		} else if (el instanceof HTMLInputElement && (el.type === "checkbox" || el.type === "radio")) {
			(c as HTMLInputElement).checked = el.checked;
			if (el.checked) c.setAttribute("checked", "");
		} else {
			c.setAttribute("value", el.value);
			if (c instanceof HTMLTextAreaElement) c.textContent = el.value;
		}
	});
}

/** Where a page may end (px from the top of el): under table rows and blocks. */
function breakPoints(el: HTMLElement, selector = "tr, li, p, h1, h2, h3, h4, section > div, .stat"): number[] {
	const top = el.getBoundingClientRect().top;
	const points = new Set<number>();
	el.querySelectorAll(selector).forEach((n) => {
		const r = (n as HTMLElement).getBoundingClientRect();
		if (r.height > 0) points.add(Math.round(r.bottom - top));
	});
	return [...points].sort((x, y) => x - y);
}

export async function downloadPdf(source: HTMLElement, fileName: string): Promise<void> {
	const [{ default: html2canvas }, { jsPDF }] = await Promise.all([import("html2canvas-pro"), import("jspdf")]);

	// A copy off the screen, without what isn't printed, at a fixed page-like width.
	const holder = document.createElement("div");
	holder.style.cssText = "position:fixed;left:-20000px;top:0;background:#fff;padding:0;z-index:-1";
	const width = Math.min(Math.max(source.scrollWidth, 760), 1400);
	const copy = source.cloneNode(true) as HTMLElement;
	copyValues(source, copy);
	copy.querySelectorAll('[class*="print:hidden"], .no-pdf').forEach((n) => n.remove());
	copy.style.width = `${width}px`;
	copy.style.maxWidth = "none";
	copy.style.margin = "0";
	copy.style.background = "#fff";
	copy.dir = source.closest("[dir]")?.getAttribute("dir") || document.documentElement.dir || "rtl";
	holder.appendChild(copy);
	document.body.appendChild(holder);
	try {
		const scale = 2;
		const canvas = await html2canvas(copy, { scale, backgroundColor: "#ffffff", useCORS: true, logging: false, windowWidth: width });
		const landscape = width > 1000;
		const pdf = new jsPDF({ unit: "mm", format: "a4", orientation: landscape ? "landscape" : "portrait" });
		const pageW = pdf.internal.pageSize.getWidth() - MARGIN_MM * 2;
		const pageH = pdf.internal.pageSize.getHeight() - MARGIN_MM * 2;
		const pxPerMm = canvas.width / scale / pageW; // css px per mm
		const pagePx = Math.floor(pageH * pxPerMm); // css px that fit on one page
		const points = breakPoints(copy);
		// Whole blocks first (one employee's month stays on one page when it fits).
		const blocks = breakPoints(copy, "[data-pdf-block]");
		const total = canvas.height / scale;
		let y = 0;
		let first = true;
		while (y < total - 1) {
			let end = Math.min(y + pagePx, total);
			if (end < total) {
				const whole = blocks.filter((p) => p > y + pagePx * 0.3 && p <= y + pagePx);
				const fit = points.filter((p) => p > y + pagePx * 0.5 && p <= y + pagePx);
				if (whole.length) end = whole[whole.length - 1];
				else if (fit.length) end = fit[fit.length - 1];
			}
			const slice = document.createElement("canvas");
			slice.width = canvas.width;
			slice.height = Math.ceil((end - y) * scale);
			const ctx = slice.getContext("2d");
			if (!ctx) break;
			ctx.fillStyle = "#fff";
			ctx.fillRect(0, 0, slice.width, slice.height);
			ctx.drawImage(canvas, 0, y * scale, canvas.width, slice.height, 0, 0, canvas.width, slice.height);
			if (!first) pdf.addPage();
			first = false;
			pdf.addImage(slice.toDataURL("image/jpeg", 0.92), "JPEG", MARGIN_MM, MARGIN_MM, pageW, (end - y) / pxPerMm);
			y = end;
		}
		const safe = fileName.replace(/[\\/:*?"<>|#&']+/g, " ").trim() || "report";
		pdf.save(safe.endsWith(".pdf") ? safe : `${safe}.pdf`);
	} finally {
		holder.remove();
	}
}
