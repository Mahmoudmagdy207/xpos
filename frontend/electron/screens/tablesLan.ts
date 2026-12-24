/**
 * Tables shared between a branch's cashier computers over the shop network (an option the owner
 * turns on per branch; off by default).
 *
 * Without internet each cashier only knows the orders it holds itself. With this on, a cashier
 * tells the others when it opens, moves or closes a table (table, busy / free, total), and asks
 * them for the current picture when it starts. Only these few fields travel; the order itself
 * stays on the computer that took it. Every request carries the branch's key.
 */
import http from "http";
import fs from "fs";
import path from "path";
import crypto from "crypto";
import { app, ipcMain } from "electron";
import { createLogger } from "../logger";

const log = createLogger("TablesLan");

interface Peer {
	ip: string;
	port: number;
	device?: string;
}

export interface TablesConfig {
	enabled: number;
	key?: string;
	port?: number;
	device?: string;
	peers?: Peer[];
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
let server: http.Server | null = null;
let serverPort = 0;

const file = () => path.join(app.getPath("userData"), "tables-lan.json");

function load(): void {
	try {
		const raw = JSON.parse(fs.readFileSync(file(), "utf8"));
		config = raw.config || { enabled: 0 };
		states = raw.states || {};
	} catch {
		/* first run */
	}
}

function save(): void {
	try {
		fs.writeFileSync(file(), JSON.stringify({ config, states }));
	} catch (e) {
		log.warn("Could not keep the shared tables", e);
	}
}

function prune(): void {
	const limit = Date.now() - KEEP_HOURS * 3600_000;
	for (const [k, s] of Object.entries(states)) if (Date.parse(s.at) < limit) delete states[k];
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
	if (!config.enabled || !sameKey(String(req.headers["x-xpos-key"] || ""), config.key)) return reply(403, { ok: false });
	const url = (req.url || "/").split("?")[0];
	if (req.method !== "POST") return reply(404, { ok: false });
	let body: { states?: TableState[] } = {};
	try {
		body = JSON.parse((await readBody(req)) || "{}");
	} catch {
		return reply(400, { ok: false });
	}
	if (url === "/tables") {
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

/** Send states to one cashier; its answer (what it knows) is taken too. Never more than 2 s. */
function exchange(peer: Peer, list: TableState[]): Promise<void> {
	return new Promise((resolve) => {
		const data = Buffer.from(JSON.stringify({ states: list }));
		const req = http.request(
			{
				host: peer.ip,
				port: Number(peer.port) || 9311,
				path: "/tables",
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

async function broadcast(list: TableState[]): Promise<void> {
	if (!config.enabled || !config.key) return;
	await Promise.all((config.peers || []).map((p) => exchange(p, list)));
}

function configure(next: TablesConfig): void {
	config = next && next.enabled ? { ...next, enabled: 1 } : { enabled: 0 };
	if (config.enabled) {
		startServer(Number(config.port) || 9311);
		void broadcast([]); // catch up with the others
	} else {
		stopServer();
	}
	save();
}

export function initTablesLan(): void {
	load();
	prune();
	if (config.enabled) {
		startServer(Number(config.port) || 9311);
		void broadcast([]);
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
}

export function stopTablesLan(): void {
	stopServer();
}
