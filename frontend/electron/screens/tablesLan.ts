/**
 * Tables shared between a branch's cashier computers over the shop network (an option the owner
 * turns on per branch; off by default).
 *
 * Without internet each cashier only knows the orders it holds itself. With this on, a cashier
 * tells the others when it opens, moves or closes a table (table, busy / free, total), and asks
 * them for the current picture when it starts. Only these few fields travel; the order itself
 * stays on the computer that took it. Every request carries the branch's key.
 *
 * The cashiers find each other on the shop network by themselves (./discovery.ts); an address
 * typed in the settings is used too. Whatever the option, a return made without internet is told
 * to the others, so the same order isn't returned (and paid out) again on another cashier.
 */
import http from "http";
import fs from "fs";
import path from "path";
import crypto from "crypto";
import { app, ipcMain } from "electron";
import { createLogger } from "../logger";
import { beCashier, findScreens, foundScreens } from "./discovery";

const log = createLogger("TablesLan");

interface Peer {
	ip: string;
	port: number;
	device?: string;
}

export interface TablesConfig {
	/** Tables shared (the owner's option); the rest works without it. */
	enabled: number;
	key?: string;
	port?: number;
	device?: string;
	branch?: string;
	peers?: Peer[];
}

/** A return made without internet, told to the branch's other cashiers. */
export interface ReturnedOrder {
	ids: string[];
	label?: string;
	device?: string;
	at: string;
}

export interface TableState {
	table: string;
	status: "Occupied" | "Free";
	invoice?: string | null;
	grand_total?: number;
	total_qty?: number;
	customer_name?: string | null;
	since?: string | null;
	device?: string;
	at: string; // when it changed (the newest wins)
}

const KEEP_HOURS = 18;
let config: TablesConfig = { enabled: 0 };
let states: Record<string, TableState> = {};
let returned: ReturnedOrder[] = [];
const RETURNED_KEEP_HOURS = 72;
let server: http.Server | null = null;
let serverPort = 0;

const file = () => path.join(app.getPath("userData"), "tables-lan.json");

function load(): void {
	try {
		const raw = JSON.parse(fs.readFileSync(file(), "utf8"));
		config = raw.config || { enabled: 0 };
		states = raw.states || {};
		returned = Array.isArray(raw.returned) ? raw.returned : [];
	} catch {
		/* first run */
	}
}

function save(): void {
	try {
		fs.writeFileSync(file(), JSON.stringify({ config, states, returned }));
	} catch (e) {
		log.warn("Could not keep the shared tables", e);
	}
}

function prune(): void {
	const limit = Date.now() - KEEP_HOURS * 3600_000;
	for (const [k, s] of Object.entries(states)) if (Date.parse(s.at) < limit) delete states[k];
	const rlimit = Date.now() - RETURNED_KEEP_HOURS * 3600_000;
	returned = returned.filter((r) => Date.parse(r.at) >= rlimit);
}

/** Keep returns told by the others (each once). */
function takeReturned(list: ReturnedOrder[]): number {
	let n = 0;
	for (const r of list || []) {
		const ids = (Array.isArray(r?.ids) ? r.ids : []).map((x) => String(x).slice(0, 140)).filter(Boolean).slice(0, 4);
		if (!ids.length || !r.at || Number.isNaN(Date.parse(r.at))) continue;
		if (returned.some((x) => x.at === r.at && x.ids.some((i) => ids.includes(i)))) continue;
		returned.push({ ids, label: r.label ? String(r.label).slice(0, 140) : "", device: r.device ? String(r.device).slice(0, 60) : "", at: String(r.at) });
		n += 1;
	}
	if (n) save();
	return n;
}

/** Keep a state if it is newer than what we have for that table. */
function take(list: TableState[]): number {
	let n = 0;
	for (const s of list || []) {
		if (!s?.table || (s.status !== "Occupied" && s.status !== "Free") || !s.at) continue;
		const have = states[s.table];
		if (have && Date.parse(have.at) >= Date.parse(s.at)) continue;
		states[s.table] = {
			table: String(s.table).slice(0, 140),
			status: s.status,
			invoice: s.invoice ? String(s.invoice).slice(0, 140) : null,
			grand_total: Number(s.grand_total) || 0,
			total_qty: Number(s.total_qty) || 0,
			customer_name: s.customer_name ? String(s.customer_name).slice(0, 140) : null,
			since: s.since ? String(s.since).slice(0, 40) : null,
			device: s.device ? String(s.device).slice(0, 60) : "",
			at: String(s.at),
		};
		n += 1;
	}
	if (n) save();
	return n;
}

function sameKey(a?: string, b?: string): boolean {
	if (!a || !b) return false;
	const x = Buffer.from(a);
	const y = Buffer.from(b);
	return x.length === y.length && crypto.timingSafeEqual(x, y);
}

function readBody(req: http.IncomingMessage, limit = 500_000): Promise<string> {
	return new Promise((resolve, reject) => {
		let size = 0;
		const chunks: Buffer[] = [];
		req.on("data", (c: Buffer) => {
			size += c.length;
			if (size > limit) {
				reject(new Error("too large"));
				req.destroy();
				return;
			}
			chunks.push(c);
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
	if (!sameKey(String(req.headers["x-xpos-key"] || ""), config.key)) return reply(403, { ok: false });
	const url = (req.url || "/").split("?")[0];
	if (req.method !== "POST") return reply(404, { ok: false });
	let body: { states?: TableState[]; returned?: ReturnedOrder[] } = {};
	try {
		body = JSON.parse((await readBody(req)) || "{}");
	} catch {
		return reply(400, { ok: false });
	}
	if (url === "/returned") {
		takeReturned(body.returned || []);
		prune();
		return reply(200, { ok: true, returned });
	}
	if (url === "/tables") {
		if (!config.enabled) return reply(403, { ok: false });
		take(body.states || []);
		prune();
		// The answer carries what this computer knows, so one call also catches the caller up.
		return reply(200, { ok: true, states: Object.values(states) });
	}
	return reply(404, { ok: false });
}

function startServer(port: number): void {
	if (server && serverPort === port) return;
	stopServer();
	server = http.createServer((req, res) => {
		handle(req, res).catch(() => {
			try {
				res.writeHead(500);
				res.end();
			} catch {
				/* closed */
			}
		});
	});
	server.on("error", (e) => log.error(`Tables listener on port ${port} failed`, e));
	server.listen(port, "0.0.0.0", () => log.info(`Tables shared on port ${port}`));
	serverPort = port;
}

function stopServer(): void {
	if (server) {
		server.close();
		server = null;
		serverPort = 0;
	}
}

/** Send to one cashier; its answer (what it knows) is taken too. Never more than 2 s. */
function exchange(peer: Peer, list: TableState[], route = "/tables", extra: Record<string, unknown> = {}): Promise<void> {
	return new Promise((resolve) => {
		const data = Buffer.from(JSON.stringify({ states: list, ...extra }));
		const req = http.request(
			{
				host: peer.ip,
				port: Number(peer.port) || 9311,
				path: route,
				method: "POST",
				headers: { "Content-Type": "application/json", "Content-Length": data.length, "X-XPOS-Key": config.key || "" },
				timeout: 2000,
			},
			(res) => {
				const chunks: Buffer[] = [];
				res.on("data", (c: Buffer) => chunks.push(c));
				res.on("end", () => {
					try {
						const answer = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
						if (Array.isArray(answer.states)) take(answer.states);
					} catch {
						/* not ours */
					}
					resolve();
				});
			},
		);
		req.on("timeout", () => req.destroy());
		req.on("error", () => resolve());
		req.end(data);
	});
}

/** The branch's other cashiers: the typed addresses and the ones found on the shop network. */
async function peers(): Promise<Peer[]> {
	if (config.branch && config.key) await findScreens(config.branch, config.key);
	const out: Peer[] = [...(config.peers || [])];
	for (const f of foundScreens()) {
		if (f.kind !== "Cashier" || f.device === config.device) continue;
		if (!out.some((p) => p.ip === f.ip)) out.push({ ip: f.ip, port: f.port, device: f.device });
	}
	return out;
}

async function broadcast(list: TableState[]): Promise<void> {
	if (!config.enabled || !config.key) return;
	await Promise.all((await peers()).map((p) => exchange(p, list)));
}

/** Tell the others about returns (and catch up with theirs). */
async function shareReturned(list: ReturnedOrder[]): Promise<void> {
	if (!config.key) return;
	await Promise.all((await peers()).map((p) => exchange(p, [], "/returned", { returned: list })));
}

function listen(): void {
	if (config.key) {
		startServer(Number(config.port) || 9311);
		beCashier(config.device && config.branch ? { device: config.device, branch: config.branch, kind: "Cashier", port: Number(config.port) || 9311, key: config.key } : null);
	} else {
		stopServer();
		beCashier(null);
	}
}

function configure(next: TablesConfig): void {
	config = next && next.key ? { ...next, enabled: next.enabled ? 1 : 0 } : { enabled: 0 };
	listen();
	if (config.key) {
		void broadcast([]); // catch up with the others
		void shareReturned([]);
	}
	save();
}

export function initTablesLan(): void {
	load();
	prune();
	listen();
	if (config.key) {
		void broadcast([]);
		void shareReturned([]);
	}
	ipcMain.handle("tables:configure", (_e, c: TablesConfig) => configure(c));
	ipcMain.handle("tables:announce", async (_e, s: Omit<TableState, "at" | "device">) => {
		if (!config.enabled) return false;
		const state = { ...s, device: config.device || "", at: new Date().toISOString() } as TableState;
		take([state]);
		void broadcast([state]);
		return true;
	});
	ipcMain.handle("tables:states", async () => {
		if (!config.enabled) return { enabled: 0, device: "", states: [] };
		prune();
		return { enabled: 1, device: config.device || "", states: Object.values(states) };
	});
	ipcMain.handle("tables:refresh", async () => {
		await broadcast([]);
		return true;
	});
	// Returns made without internet: tell the others; ask whether another cashier already did one.
	ipcMain.handle("tables:returned", async (_e, r: { ids: string[]; label?: string }) => {
		const item: ReturnedOrder = { ids: (r?.ids || []).filter(Boolean).map(String), label: r?.label || "", device: config.device || "", at: new Date().toISOString() };
		if (!item.ids.length) return false;
		takeReturned([item]);
		void shareReturned([item]);
		return true;
	});
	ipcMain.handle("tables:returned-elsewhere", async (_e, ids: string[]) => {
		prune();
		const want = new Set((ids || []).filter(Boolean).map(String));
		const hit = returned.find((r) => r.device !== (config.device || "") && r.ids.some((i) => want.has(i)));
		return hit ? { device: hit.device || "", at: hit.at, label: hit.label || "" } : null;
	});
}

export function stopTablesLan(): void {
	stopServer();
	beCashier(null);
}
