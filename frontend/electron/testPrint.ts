/**
 * Test mode without printing (owner, temporary — to be removed before launch): nothing reaches a
 * printer or opens the Windows print window; each paper that would have printed is recorded
 * instead (time, kind, printer, text) so the test can count them. Off at every start, and off by
 * itself after two hours.
 */
import { app, BrowserWindow, ipcMain, shell } from "electron";
import { promises as fs } from "fs";
import path from "path";
import { createLogger } from "./logger";

const log = createLogger("TestPrint");

interface Entry {
	at: string;
	kind: string;
	target: string;
	text: string;
	/** The paper saved as a PDF (how it would have looked), when it was a whole page. */
	file?: string;
}

let on = false;
let timer: ReturnType<typeof setTimeout> | null = null;
let entries: Entry[] = [];

function text(html: string): string {
	return String(html || "")
		.replace(/<style[\s\S]*?<\/style>/gi, " ")
		.replace(/<script[\s\S]*?<\/script>/gi, " ")
		.replace(/<[^>]+>/g, " ")
		.replace(/&nbsp;/g, " ")
		.replace(/&bull;/g, "•")
		.replace(/&#(\d+);/g, (_m, n) => String.fromCodePoint(Number(n)))
		.replace(/&lt;/g, "<")
		.replace(/&gt;/g, ">")
		.replace(/&quot;/g, '"')
		.replace(/&#39;/g, "'")
		.replace(/&amp;/g, "&")
		.replace(/\s+/g, " ")
		.trim()
		.slice(0, 600);
}

function emit(): void {
	for (const w of BrowserWindow.getAllWindows()) {
		if (!w.isDestroyed()) w.webContents.send("test-print-changed", { on, count: entries.length });
	}
}

function set(value: boolean): boolean {
	on = !!value;
	if (timer) clearTimeout(timer);
	timer = null;
	if (on) timer = setTimeout(() => set(false), 2 * 60 * 60 * 1000);
	log.info(`Test mode without printing: ${on ? "ON" : "off"}`);
	emit();
	return on;
}

/** Where the papers of the test are kept as PDFs: Documents\\X POS test papers\\<day>. */
function folder(day?: string): string {
	const root = path.join(app.getPath("documents"), "X POS test papers");
	return day ? path.join(root, day) : root;
}

const pad = (n: number) => String(n).padStart(2, "0");
let seq = 0;

/** The paper drawn the way the printer would get it (80 mm wide, as long as it is), saved as a
 * PDF. Never stops the cashier: any failure is only logged. */
async function savePdf(entry: Entry, html: string, widthDots?: number): Promise<void> {
	let win: BrowserWindow | null = null;
	try {
		const now = new Date(entry.at);
		const day = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
		const dir = folder(day);
		await fs.mkdir(dir, { recursive: true });
		const kind = entry.kind.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "").toLowerCase() || "paper";
		seq += 1;
		const file = path.join(dir, `${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}-${seq}-${kind}.pdf`);
		const widthMm = widthDots && widthDots < 500 ? 58 : 80;
		const widthPx = Math.round((widthMm / 25.4) * 96);
		win = new BrowserWindow({ show: false, width: widthPx, height: 1200, webPreferences: { javascript: true, sandbox: true } });
		await win.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(html)}`);
		await new Promise((r) => setTimeout(r, 300)); // fonts and pictures
		const heightPx = Number(
			await win.webContents.executeJavaScript("Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)", true).catch(() => 1200),
		) || 1200;
		const pdf = await win.webContents.printToPDF({
			printBackground: true,
			margins: { marginType: "none" },
			pageSize: { width: widthMm / 25.4, height: Math.max(2, (heightPx + 24) / 96) },
		});
		await fs.writeFile(file, pdf);
		entry.file = file;
		emit();
	} catch (error) {
		log.warn(`Test paper not saved as PDF: ${String(error)}`);
	} finally {
		if (win && !win.isDestroyed()) win.destroy();
	}
}

/** In a print handler: true = recorded instead of printed (the handler returns success). */
export function skipPrint(kind: string, target: string, html: string, widthDots?: number): boolean {
	if (!on) return false;
	const entry: Entry = { at: new Date().toISOString(), kind, target: target || "", text: text(html) };
	entries.unshift(entry);
	entries = entries.slice(0, 500);
	log.info(`Not printed (test): ${kind} → ${entry.target} — ${entry.text.slice(0, 120)}`);
	emit();
	// A whole page (not a one-line note of a print format): kept as a PDF too.
	if (/<(html|body|div|table)\b/i.test(html || "")) void savePdf(entry, html, widthDots);
	return true;
}

export function initTestPrint(): void {
	ipcMain.handle("test-print:get", () => ({ on, count: entries.length }));
	ipcMain.handle("test-print:set", (_e, value: boolean) => set(value));
	ipcMain.handle("test-print:log", () => entries);
	ipcMain.handle("test-print:folder", async () => {
		const dir = folder();
		await fs.mkdir(dir, { recursive: true }).catch(() => undefined);
		return shell.openPath(dir);
	});
	ipcMain.handle("test-print:open", (_e, file: string) => {
		// Only a paper of this test (never another file).
		const dir = folder();
		const p = path.resolve(String(file || ""));
		return p.startsWith(dir + path.sep) && p.endsWith(".pdf") ? shell.openPath(p) : "";
	});
	ipcMain.handle("test-print:clear", () => {
		entries = [];
		emit();
	});
}
