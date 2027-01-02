/**
 * Finding the kitchen / packing screens on the shop network by themselves.
 *
 * A cashier (or a screen) that needs a screen asks the whole network "who is there?" (a UDP
 * broadcast); each screen of the branch answers with its name, section and port, signed with the
 * branch's key. The answer comes back to the asking computer, so only the screens listen: a
 * cashier computer needs no firewall permission and nobody has to press anything on it.
 *
 * The address typed in the settings stays first; a found address is tried when it doesn't answer
 * (the router gave the screen another address), and the one that worked is tried first next time.
 * Android (later) can ask and answer the same way.
 */
import dgram from "dgram";
import os from "os";
import crypto from "crypto";
import { createLogger } from "../logger";

const log = createLogger("ScreenFind");

export const FIND_PORT = 9311;
const ASK_EVERY_MS = 10_000; // at most one question every 10 seconds
const WAIT_MS = 1500; // how long answers are waited for
const KEEP_MS = 24 * 3600_000;

export interface Found {
	device: string;
	ip: string;
	port: number;
	kind: string;
	station: string;
	at: number;
}

export interface Me {
	device: string;
	branch: string;
	kind: string;
	station?: string;
	port: number;
	key: string;
}

const found = new Map<string, Found>(); // device -> where it answered from
const worked = new Map<string, string>(); // device -> the address that took tickets last
let screenMe: Me | null = null;
let cashierMe: Me | null = null;
let me: Me | null = null; // who this computer answers as: a screen first, else a cashier
let answerer: dgram.Socket | null = null;
let lastAsk = 0;
let asking: Promise<void> | null = null;

function sign(key: string, ...parts: (string | number)[]): string {
	return crypto.createHmac("sha256", key).update(parts.join("|")).digest("hex");
}

function sameSig(a: string, b: string): boolean {
	const x = Buffer.from(String(a || ""));
	const y = Buffer.from(String(b || ""));
	return x.length === y.length && crypto.timingSafeEqual(x, y);
}

/** This computer's addresses on the shop network, and where a broadcast reaches each of them. */
export function myAddresses(): { ip: string; broadcast: string }[] {
	const out: { ip: string; broadcast: string }[] = [];
	for (const list of Object.values(os.networkInterfaces())) {
		for (const a of list || []) {
			if (a.family !== "IPv4" || a.internal || a.address.startsWith("169.254.")) continue;
			const ip = a.address.split(".").map(Number);
			const mask = a.netmask.split(".").map(Number);
			out.push({ ip: a.address, broadcast: ip.map((p, i) => (p | (~mask[i] & 255)) & 255).join(".") });
		}
	}
	return out;
}

// ---------------------------------------------------------------- a screen answers

/** A screen answers the branch's questions; a normal till (kind "") stops answering as a screen. */
export function beScreen(next: Me | null): void {
	screenMe = next && next.kind && next.key && next.device ? next : null;
	answer();
}

/** A cashier answers too (kind "Cashier"), so the branch's cashiers find each other: shared
 *  tables, and returns made without internet. */
export function beCashier(next: Me | null): void {
	cashierMe = next && next.key && next.device ? { ...next, kind: "Cashier", station: "" } : null;
	answer();
}

function answer(): void {
	me = screenMe || cashierMe;
	if (!me) {
		if (answerer) {
			try {
				answerer.close();
			} catch {
				/* closed */
			}
			answerer = null;
		}
		return;
	}
	if (answerer) return;
	const sock = dgram.createSocket({ type: "udp4", reuseAddr: true });
	sock.on("error", (e) => {
		log.warn("Screen finder listener failed", e);
		try {
			sock.close();
		} catch {
			/* closed */
		}
		if (answerer === sock) answerer = null;
	});
	sock.on("message", (buf, rinfo) => {
		const m = me;
		if (!m) return;
		let q: { t?: string; branch?: string; nonce?: string };
		try {
			q = JSON.parse(buf.toString("utf8"));
		} catch {
			return;
		}
		if (q?.t !== "xpos-who" || q.branch !== m.branch || !q.nonce || String(q.nonce).length > 64) return;
		const reply = {
			t: "xpos-here",
			v: 1,
			device: m.device,
			branch: m.branch,
			kind: m.kind,
			station: m.station || "",
			port: m.port,
			nonce: q.nonce,
			sig: sign(m.key, "here", q.nonce, m.device, m.branch, m.kind, m.station || "", m.port),
		};
		sock.send(Buffer.from(JSON.stringify(reply)), rinfo.port, rinfo.address);
	});
	sock.bind(FIND_PORT, () => {
		log.info(`Screen answers on port ${FIND_PORT}`);
	});
	answerer = sock;
}

// ---------------------------------------------------------------- a cashier asks

/** Ask the network where the branch's screens are (at most once every 10 seconds). */
export function findScreens(branch: string, key: string, force = false): Promise<void> {
	if (!branch || !key) return Promise.resolve();
	if (asking) return asking;
	if (!force && Date.now() - lastAsk < ASK_EVERY_MS) return Promise.resolve();
	lastAsk = Date.now();
	asking = new Promise<void>((resolve) => {
		const nonce = crypto.randomBytes(12).toString("hex");
		const sock = dgram.createSocket("udp4");
		const done = () => {
			try {
				sock.close();
			} catch {
				/* closed */
			}
			asking = null;
			resolve();
		};
		sock.on("error", (e) => {
			log.warn("Asking for the screens failed", e);
			done();
		});
		sock.on("message", (buf, rinfo) => {
			let a: Record<string, unknown>;
			try {
				a = JSON.parse(buf.toString("utf8"));
			} catch {
				return;
			}
			if (a?.t !== "xpos-here" || a.nonce !== nonce || a.branch !== branch) return;
			const expect = sign(key, "here", nonce, String(a.device), branch, String(a.kind), String(a.station || ""), Number(a.port));
			if (!sameSig(String(a.sig), expect)) return; // not one of ours
			const f: Found = { device: String(a.device), ip: rinfo.address, port: Number(a.port) || 9310, kind: String(a.kind), station: String(a.station || ""), at: Date.now() };
			const before = found.get(f.device);
			if (!before || before.ip !== f.ip) log.info(`Found screen ${f.device} (${f.kind} ${f.station}) at ${f.ip}:${f.port}`);
			found.set(f.device, f);
		});
		sock.bind(0, () => {
			try {
				sock.setBroadcast(true);
			} catch {
				/* no broadcast here */
			}
			const msg = Buffer.from(JSON.stringify({ t: "xpos-who", v: 1, branch, nonce }));
			const where = new Set<string>(["255.255.255.255", ...myAddresses().map((a) => a.broadcast)]);
			for (const addr of where) sock.send(msg, FIND_PORT, addr, () => undefined);
			setTimeout(done, WAIT_MS);
		});
	});
	return asking;
}

/** The addresses to try for a screen, best first: the one that worked, the typed one, the one it
 *  answered from, then the ones it told the server (those are checked before the key is sent). */
export function addressesFor(target: { ip?: string; port?: number; device?: string; found?: string[] }): { ip: string; port: number; check: boolean }[] {
	const port = Number(target.port) || 9310;
	const out: { ip: string; port: number; check: boolean }[] = [];
	const add = (ip: string | undefined, p: number, check: boolean) => {
		if (ip && !out.some((x) => x.ip === ip && x.port === p)) out.push({ ip, port: p, check });
	};
	const dev = target.device || "";
	if (dev && worked.get(dev)) add(worked.get(dev), port, false);
	add(target.ip, port, false);
	const f = dev ? found.get(dev) : undefined;
	if (f && Date.now() - f.at < KEEP_MS) add(f.ip, f.port, false);
	for (const ip of target.found || []) add(ip, port, true);
	return out;
}

export { sign, sameSig };

export function rememberWorked(device: string | undefined, ip: string): void {
	if (device) worked.set(device, ip);
}

export function foundScreens(): Found[] {
	return [...found.values()];
}
