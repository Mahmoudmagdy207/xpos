/**
 * Test mode without printing (owner, temporary — to be removed before launch): nothing reaches a
 * printer or opens the Windows print window; each paper that would have printed is recorded
 * instead (time, kind, printer, text) so the test can count them. Off at every start, and off by
 * itself after two hours.
 */
import { BrowserWindow, ipcMain } from "electron";
import { createLogger } from "./logger";

const log = createLogger("TestPrint");

interface Entry {
	at: string;
	kind: string;
	target: string;
	text: string;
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

/** In a print handler: true = recorded instead of printed (the handler returns success). */
export function skipPrint(kind: string, target: string, html: string): boolean {
	if (!on) return false;
	const entry = { at: new Date().toISOString(), kind, target: target || "", text: text(html) };
	entries.unshift(entry);
	entries = entries.slice(0, 500);
	log.info(`Not printed (test): ${kind} → ${entry.target} — ${entry.text.slice(0, 120)}`);
	emit();
	return true;
}

export function initTestPrint(): void {
	ipcMain.handle("test-print:get", () => ({ on, count: entries.length }));
	ipcMain.handle("test-print:set", (_e, value: boolean) => set(value));
	ipcMain.handle("test-print:log", () => entries);
	ipcMain.handle("test-print:clear", () => {
		entries = [];
		emit();
	});
}
