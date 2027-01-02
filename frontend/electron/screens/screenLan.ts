/**
 * Kitchen and packing screens on the shop network.
 *
 * A computer the owner made a kitchen (or packing) screen listens on the shop network, like a
 * network printer: the branch's cashiers send it the tickets when an order is paid, whether the
 * internet works or not. The screen keeps its tickets (and the times of Start / Ready / Handed over)
 * in a file, tells the packing screen when a section is ready, and the page uploads the times to
 * the server whenever it can.
 *
 * Every request carries the branch's key (from the server): another device on the Wi-Fi gets nothing.
 */
import http from "http";
import fs from "fs";
import path from "path";
import crypto from "crypto";
import { app, BrowserWindow, ipcMain } from "electron";
import { createLogger } from "../logger";
import { addressesFor, beScreen, findScreens, foundScreens, myAddresses, rememberWorked, sameSig, sign } from "./discovery";

const log = createLogger("Screens");

export interface Target {
	ip: string;
	port: number;
	/** The screen's device (so it can be found when its address changed). */
	device?: string;
	/** Addresses the screen last said it has (from the server). */
	found?: string[];
}

export interface ScreenConfig {
	kind: "" | "Kitchen" | "Packing";
	device?: string;
	station?: string;
	label?: string;
	branch?: string;
	key?: string;
	port?: number;
	sections?: Record<string, Target[]>;
	packing?: Target[];
}

export interface ScreenTicket {
	id: string;
	order_no?: string;
	ticket_no?: number;
	kitchen_station: string;
	station_label?: string;
	order_type?: string;
	table_no?: string;
	customer_name?: string;
	notes?: string;
	cashier?: string;
	is_cancellation?: number;
	items: { item_name: string; qty: number; notes?: string | null }[];
	status: string;
	creation: string;
	started_at?: string | null;
	ready_at?: string | null;
	served_at?: string | null;
}

interface ScreenEvent {
	eid: string;
	ticket: string;
	status: string;
	at: string;
	undo?: boolean;
}

interface State {
	config: ScreenConfig;
	tickets: Record<string, ScreenTicket>;
	events: ScreenEvent[];
}

const FLOW = ["New", "Preparing", "Ready", "Served"];
const STAMP: Record<string, keyof ScreenTicket> = { Preparing: "started_at", Ready: "ready_at", Served: "served_at" };
const KEEP_HOURS = 18;

let state: State = { config: { kind: "" }, tickets: {}, events: [] };
let server: http.Server | null = null;
let serverPort = 0;
let saveTimer: ReturnType<typeof setTimeout> | null = null;

function file(): string {
	return path.join(app.getPath("userData"), "screen-state.json");
}

function load(): void {
	try {
		state = { ...state, ...JSON.parse(fs.readFileSync(file(), "utf8")) };
	} catch {
		/* first start */
	}
}

function save(): void {
	if (saveTimer) return;
	saveTimer = setTimeout(() => {
		saveTimer = null;
		try {
			fs.writeFileSync(file(), JSON.stringify(state));
		} catch (e) {
			log.warn("Could not save the screen state", e);
		}
	}, 300);
}

function now(): string {
	// Local wall-clock time as "YYYY-MM-DD HH:MM:SS" (what the server stores).
	const d = new Date();
	const p = (n: number) => String(n).padStart(2, "0");
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

function prune(): void {
	const limit = Date.now() - KEEP_HOURS * 3600_000;
	for (const [id, t] of Object.entries(state.tickets)) {
		const at = new Date(String(t.creation).replace(" ", "T")).getTime();
		if (!Number.isNaN(at) && at < limit) delete state.tickets[id];
	}
	if (state.events.length > 5000) state.events = state.events.slice(-5000);
}

function changed(): void {
	save();
	for (const w of BrowserWindow.getAllWindows()) {
		try {
			w.webContents.send("screen:changed");
		} catch {
			/* window closing */
		}
	}
}

function sameKey(a?: string, b?: string): boolean {
	if (!a || !b) return false;
	const x = Buffer.from(a);
	const y = Buffer.from(b);
	return x.length === y.length && crypto.timingSafeEqual(x, y);
}

function mine(t: ScreenTicket): boolean {
	const c = state.config;
	if (c.kind === "Packing") return true;
	return c.kind === "Kitchen" && (!c.station || t.kitchen_station === c.station);
}

/** Take tickets in; a ticket already here keeps the furthest status either side has. */
function upsert(list: ScreenTicket[]): number {
	let n = 0;
	for (const t of list || []) {
		if (!t?.id || !mine(t)) continue;
		const old = state.tickets[t.id];
		if (!old) {
			state.tickets[t.id] = { ...t, status: t.status && FLOW.includes(t.status) ? t.status : "New" };
		} else {
			const merged = { ...old, ...t };
			merged.status = FLOW.indexOf(t.status) > FLOW.indexOf(old.status) ? t.status : old.status;
			for (const f of ["started_at", "ready_at", "served_at"] as const) merged[f] = old[f] || t[f] || null;
			state.tickets[t.id] = merged;
		}
		n++;
	}
	if (n) changed();
	return n;
}

function readBody(req: http.IncomingMessage, limit = 2_000_000): Promise<string> {
	return new Promise((resolve, reject) => {
		let size = 0;
		const chunks: Buffer[] = [];
		req.on("data", (c: Buffer) => {
			size += c.length;
			if (size > limit) {
				reject(new Error("too large"));
				req.destroy();
			} else chunks.push(c);
		});
		req.on("end", () => resolve(Buffer.concat(chunks).toString("utf8")));
		req.on("error", reject);
	});
}

async function handle(req: http.IncomingMessage, res: http.ServerResponse): Promise<void> {
	const reply = (code: number, body: unknown) => {
		res.writeHead(code, { "Content-Type": "application/json" });
		res.end(JSON.stringify(body));
	};
	const url = (req.url || "/").split("?")[0];
	// "Who are you?" without the key: the answer is signed, so a cashier can check this is the
	// branch's screen before it sends the key.
	if (req.method === "GET" && url === "/whoami") {
		const nonce = new URL(req.url || "/", "http://x").searchParams.get("nonce") || "";
		const c = state.config;
		if (!nonce || nonce.length > 64 || !c.key || !c.device) return reply(404, { ok: false });
		return reply(200, { device: c.device, sig: sign(c.key, "whoami", nonce, c.device) });
	}
	if (!sameKey(String(req.headers["x-xpos-key"] || ""), state.config.key)) return reply(403, { ok: false });
	if (req.method === "GET" && url === "/ping") return reply(200, { ok: true, kind: state.config.kind, station: state.config.station });
	if (req.method !== "POST") return reply(404, { ok: false });
	let body: { tickets?: ScreenTicket[] } = {};
	try {
		body = JSON.parse((await readBody(req)) || "{}");
	} catch {
		return reply(400, { ok: false });
	}
	if (url === "/tickets") return reply(200, { ok: true, taken: upsert(body.tickets || []) });
	return reply(404, { ok: false });
}

function startServer(port: number): void {
	if (server && serverPort === port) return;
	stopServer();
	server = http.createServer((req, res) => {
		handle(req, res).catch((e) => {
			log.warn("Screen request failed", e);
			try {
				res.writeHead(500);
				res.end();
			} catch {
				/* closed */
			}
		});
	});
	server.on("error", (e) => log.error(`Screen listener on port ${port} failed`, e));
	server.listen(port, "0.0.0.0", () => log.info(`Screen listening on port ${port}`));
	serverPort = port;
}

function stopServer(): void {
	if (server) {
		server.close();
		server = null;
		serverPort = 0;
	}
}

/** POST to another device on the shop network (a cashier to a screen, a screen to the packing one). */
export function postTo(target: Target, route: string, body: unknown, key: string, timeoutMs = 4000): Promise<boolean> {
	return new Promise((resolve) => {
		const data = Buffer.from(JSON.stringify(body));
		const req = http.request(
			{
				host: target.ip,
				port: Number(target.port) || 9310,
				path: route,
				method: "POST",
				headers: { "Content-Type": "application/json", "Content-Length": data.length, "X-XPOS-Key": key },
				timeout: timeoutMs,
			},
			(res) => {
				res.resume();
				resolve((res.statusCode || 0) >= 200 && (res.statusCode || 0) < 300);
			},
		);
		req.on("timeout", () => req.destroy());
		req.on("error", () => resolve(false));
		req.end(data);
	});
}

/** Is the branch's screen `device` at this address? (asked without sending the key) */
function isScreen(target: Target, device: string, key: string): Promise<boolean> {
	return new Promise((resolve) => {
		if (!device) return resolve(false);
		const nonce = crypto.randomBytes(12).toString("hex");
		const req = http.request({ host: target.ip, port: Number(target.port) || 9310, path: `/whoami?nonce=${nonce}`, method: "GET", timeout: 2500 }, (res) => {
			let raw = "";
			res.on("data", (c: Buffer) => {
				raw += c.toString("utf8");
				if (raw.length > 2000) req.destroy();
			});
			res.on("end", () => {
				try {
					const a = JSON.parse(raw);
					resolve(a.device === device && sameSig(String(a.sig), sign(key, "whoami", nonce, device)));
				} catch {
					resolve(false);
				}
			});
		});
		req.on("timeout", () => req.destroy());
		req.on("error", () => resolve(false));
		req.end();
	});
}

/** Send to a screen wherever it is: the address that worked last, the typed one, then the one it
 *  was found at; when none answers, ask the network where it is now and try that. */
export async function sendToScreen(target: Target, route: string, body: unknown, key: string, branch?: string): Promise<boolean> {
	const tried = new Set<string>();
	const attempt = async (): Promise<boolean> => {
		for (const a of addressesFor(target)) {
			const k = `${a.ip}:${a.port}`;
			if (tried.has(k)) continue;
			tried.add(k);
			if (a.check && !(await isScreen(a, target.device || "", key))) continue;
			if (await postTo(a, route, body, key, 3000)) {
				rememberWorked(target.device, a.ip);
				return true;
			}
		}
		return false;
	};
	if (await attempt()) return true;
	if (!target.device || !branch) return false;
	await findScreens(branch, key);
	return attempt();
}

/** Tell the other screens what changed here: a kitchen section → the packing screens; the packing
 *  screen (handed over) → the sections' screens. Best effort: they also catch up from the cashier. */
function forward(tickets: ScreenTicket[]): void {
	const c = state.config;
	if (!c.key) return;
	const targets: Target[] = [];
	if (c.kind === "Kitchen") targets.push(...(c.packing || []));
	if (c.kind === "Packing") {
		for (const t of tickets) targets.push(...((c.sections || {})[t.kitchen_station] || []));
	}
	const seen = new Set<string>();
	for (const target of targets) {
		const id = (x: Target) => x.device || `${x.ip}:${x.port}`;
		const k = id(target);
		if (seen.has(k)) continue;
		seen.add(k);
		const list = c.kind === "Packing" ? tickets.filter((t) => ((c.sections || {})[t.kitchen_station] || []).some((x) => id(x) === k)) : tickets;
		void sendToScreen(target, "/tickets", { tickets: list }, c.key, c.branch);
	}
}

function setStatus(ids: string[], status: string): ScreenTicket[] {
	if (!FLOW.includes(status)) return list();
	const at = now();
	const touched: ScreenTicket[] = [];
	for (const id of ids) {
		const t = state.tickets[id];
		if (!t) continue;
		const undo = FLOW.indexOf(status) < FLOW.indexOf(t.status);
		t.status = status;
		const f = STAMP[status];
		if (f && !t[f]) (t as unknown as Record<string, string>)[f] = at;
		if (undo) {
			// Going back clears the later times so the report doesn't count them.
			for (const later of FLOW.slice(FLOW.indexOf(status) + 1)) {
				const lf = STAMP[later];
				if (lf) (t as unknown as Record<string, null>)[lf] = null;
			}
		}
		state.events.push({ eid: crypto.randomUUID(), ticket: id, status, at, undo });
		touched.push(t);
	}
	if (touched.length) {
		changed();
		forward(touched);
	}
	return list();
}

function list(): ScreenTicket[] {
	prune();
	return Object.values(state.tickets).sort((a, b) => String(a.creation).localeCompare(String(b.creation)));
}

function configure(config: ScreenConfig): void {
	const before = state.config;
	state.config = { ...config, kind: config.kind === "Kitchen" || config.kind === "Packing" ? config.kind : "" };
	answerAsScreen();
	if (!state.config.kind) {
		stopServer();
	} else {
		startServer(Number(state.config.port) || 9310);
		if (before.station !== state.config.station || before.kind !== state.config.kind) {
			// Another section now: the old one's tickets are not this screen's.
			for (const [id, t] of Object.entries(state.tickets)) if (!mine(t)) delete state.tickets[id];
		}
	}
	changed();
}

function answerAsScreen(): void {
	const c = state.config;
	beScreen(
		c.kind && c.device && c.branch && c.key
			? { device: c.device, branch: c.branch, kind: c.kind, station: c.station || "", port: Number(c.port) || 9310, key: c.key }
			: null,
	);
}

export function initScreens(): void {
	load();
	if (state.config.kind) startServer(Number(state.config.port) || 9310);
	answerAsScreen();

	ipcMain.handle("screen:get-config", () => state.config);
	ipcMain.handle("screen:configure", (_e, config: ScreenConfig) => configure(config || { kind: "" }));
	ipcMain.handle("screen:list", () => list());
	ipcMain.handle("screen:set-status", (_e, ids: string[], status: string) => setStatus(ids || [], status));
	ipcMain.handle("screen:events", () => state.events.slice(0, 300));
	ipcMain.handle("screen:events-done", (_e, eids: string[]) => {
		const done = new Set(eids || []);
		state.events = state.events.filter((e) => !done.has(e.eid));
		save();
	});
	// A cashier (or screen) sending tickets to a device on the shop network.
	ipcMain.handle("screen:send", (_e, target: Target, tickets: ScreenTicket[], key: string, branch?: string) =>
		sendToScreen(target, "/tickets", { tickets }, key, branch),
	);
	// Where the screens were found, and this computer's own addresses (a screen tells the server).
	ipcMain.handle("screen:found", () => foundScreens());
	ipcMain.handle("screen:my-addresses", () => myAddresses().map((a) => a.ip));
	ipcMain.handle("screen:find", (_e, branch: string, key: string) => findScreens(branch, key, true).then(() => foundScreens()));
}

export function stopScreens(): void {
	stopServer();
	beScreen(null);
	if (saveTimer) {
		clearTimeout(saveTimer);
		saveTimer = null;
		try {
			fs.writeFileSync(file(), JSON.stringify(state));
		} catch {
			/* quitting */
		}
	}
}
