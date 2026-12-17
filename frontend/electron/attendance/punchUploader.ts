/**
 * Fingerprint punches from iVMS-4200: the till watches the folder the manager picked, reads the
 * exported attendance files (Excel or CSV) and uploads every punch. The server matches the
 * employee by their "Fingerprint ID" and skips punches it already has, so files can be re-read.
 */
import { app, dialog, ipcMain, BrowserWindow } from "electron";
import fs from "node:fs";
import path from "node:path";
import * as XLSX from "xlsx";
import { apiCall } from "../sync/syncEngine";
import { createLogger } from "../logger";

const log = createLogger("punches");
const stateFile = () => path.join(app.getPath("userData"), "punches.json");
const EVERY_MS = 5 * 60 * 1000;

interface State {
	folder: string | null;
	seen: Record<string, string>; // file -> "mtime:size" already uploaded
	last?: { at: string; added: number; skipped: number; unknown: number; files: number; error?: string };
}

function load(): State {
	try {
		return { seen: {}, folder: null, ...JSON.parse(fs.readFileSync(stateFile(), "utf8")) };
	} catch {
		return { folder: null, seen: {} };
	}
}
function save(s: State) {
	fs.writeFileSync(stateFile(), JSON.stringify(s));
}

const pad = (n: number) => String(n).padStart(2, "0");
function fmt(d: Date): string {
	return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

/** "2026/12/17 11:55:03", "17-12-2026 11:55", Excel dates, or separate date + time cells. */
export function toTime(date: unknown, time?: unknown): string | null {
	if (date instanceof Date && !Number.isNaN(date.getTime())) {
		if (time instanceof Date) date = new Date(date.getFullYear(), date.getMonth(), date.getDate(), time.getHours(), time.getMinutes(), time.getSeconds());
		else if (time) return toTime(`${fmt(date as Date).slice(0, 10)} ${String(time).trim()}`);
		return fmt(date as Date);
	}
	let s = String(date ?? "").trim();
	if (time !== undefined && time !== null && String(time).trim()) s = `${s.split(" ")[0]} ${time instanceof Date ? fmt(time).slice(11) : String(time).trim()}`;
	const m = s.match(/(\d{1,4})[-/.](\d{1,2})[-/.](\d{1,4})[ T]+(\d{1,2}):(\d{2})(?::(\d{2}))?/);
	if (!m) return null;
	let [y, mo, d] = [m[1], m[2], m[3]];
	if (y.length !== 4) [y, d] = [m[3], m[1]]; // day first
	return `${y}-${pad(+mo)}-${pad(+d)} ${pad(+m[4])}:${m[5]}:${m[6] || "00"}`;
}

const ID_COL = /(employee|person|user|staff|emp)\s*(id|no|number|code)|^id$|رقم/i;
const DATE_COL = /date|تاريخ/i;
const TIME_COL = /time|وقت/i;

/** Rows of one exported sheet -> [{id, time}]. Finds the header row by its column names. */
export function readRows(rows: unknown[][]): { id: string; time: string }[] {
	const out: { id: string; time: string }[] = [];
	const h = rows.findIndex((r) => r.some((c) => ID_COL.test(String(c ?? ""))) && r.some((c) => TIME_COL.test(String(c ?? "")) || DATE_COL.test(String(c ?? ""))));
	if (h < 0) return out;
	const head = rows[h].map((c) => String(c ?? "").trim());
	const idCol = head.findIndex((c) => ID_COL.test(c));
	const both = head.findIndex((c) => DATE_COL.test(c) && TIME_COL.test(c));
	const dateCol = head.findIndex((c) => DATE_COL.test(c) && !TIME_COL.test(c));
	const timeCol = head.findIndex((c) => TIME_COL.test(c) && !DATE_COL.test(c));
	const pair = both < 0 && dateCol >= 0 && timeCol >= 0;
	const single = both >= 0 ? both : timeCol >= 0 ? timeCol : dateCol;
	for (const r of rows.slice(h + 1)) {
		const id = String(r[idCol] ?? "").trim();
		if (!id) continue;
		const time = pair ? toTime(r[dateCol], r[timeCol]) : toTime(r[single]);
		if (time) out.push({ id, time });
	}
	return out;
}

function readFile(file: string): { id: string; time: string }[] {
	const wb = XLSX.read(fs.readFileSync(file), { type: "buffer", cellDates: true, raw: false, codepage: 65001 });
	return wb.SheetNames.flatMap((n) => readRows(XLSX.utils.sheet_to_json<unknown[]>(wb.Sheets[n], { header: 1, raw: true, defval: "" })));
}

let running = false;
export async function uploadNow(force = false): Promise<State["last"]> {
	const state = load();
	if (!state.folder || running) return state.last;
	running = true;
	try {
		const files = fs
			.readdirSync(state.folder)
			.filter((f) => /\.(xlsx|xls|csv|txt)$/i.test(f) && !f.startsWith("~$"))
			.map((f) => path.join(state.folder!, f));
		let rows: { id: string; time: string }[] = [];
		const changed: [string, string][] = [];
		for (const f of files) {
			const st = fs.statSync(f);
			const sig = `${st.mtimeMs}:${st.size}`;
			if (!force && state.seen[f] === sig) continue;
			try {
				rows = rows.concat(readFile(f));
				changed.push([f, sig]);
			} catch (e) {
				log.warn(`Could not read ${f}: ${e}`);
			}
		}
		const total = { added: 0, skipped: 0, unknown: 0 };
		for (let i = 0; i < rows.length; i += 2000) {
			const r = await apiCall<{ added: number; skipped: number; unknown: number }>(
				"xpos.api.attendance.import_punches",
				{ rows: JSON.stringify(rows.slice(i, i + 2000)) },
				{ httpMethod: "POST" },
			);
			total.added += r.added;
			total.skipped += r.skipped;
			total.unknown += r.unknown;
		}
		for (const [f, sig] of changed) state.seen[f] = sig;
		state.last = { at: new Date().toISOString(), files: changed.length, ...total };
		if (changed.length) log.info(`Punches: ${JSON.stringify(state.last)}`);
	} catch (e) {
		state.last = { at: new Date().toISOString(), files: 0, added: 0, skipped: 0, unknown: 0, error: e instanceof Error ? e.message : String(e) };
	} finally {
		running = false;
		save(state);
	}
	return state.last;
}

export function initPunchUploader(): void {
	ipcMain.handle("punches:get", () => {
		const s = load();
		return { folder: s.folder, last: s.last };
	});
	ipcMain.handle("punches:choose-folder", async () => {
		const win = BrowserWindow.getFocusedWindow();
		const res = win
			? await dialog.showOpenDialog(win, { properties: ["openDirectory"] })
			: await dialog.showOpenDialog({ properties: ["openDirectory"] });
		if (res.canceled || !res.filePaths[0]) return load().folder;
		save({ ...load(), folder: res.filePaths[0], seen: {} });
		return res.filePaths[0];
	});
	ipcMain.handle("punches:upload-now", () => uploadNow(true));
	setInterval(() => uploadNow().catch(() => undefined), EVERY_MS);
}
