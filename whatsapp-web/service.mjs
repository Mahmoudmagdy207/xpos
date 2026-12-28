// WhatsApp numbers linked by QR ("Linked devices" on the phone), for the restaurant.
//
// Runs on the server next to the bench (supervisor keeps it up, see scripts/update-server.sh) and
// listens on 127.0.0.1 only. Each site keeps its own key and the numbers' logins under
// sites/<site>/private/xpos-whatsapp/ (config.json is written by the system, xpos/api/wa_web.py).
//
// A customer's message goes to the site (xpos.api.wa_web.incoming), which answers with the reply
// to send (menu / order link / complaints / closed). The site sends receipts and alerts through
// POST /send.
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import makeWASocket, { Browsers, DisconnectReason, fetchLatestBaileysVersion, isJidGroup, useMultiFileAuthState } from "@whiskeysockets/baileys";
import pino from "pino";
import QRCode from "qrcode";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BENCH = process.env.XPOS_BENCH || path.resolve(HERE, "../../..");
const PORT = Number(process.env.XPOS_WA_PORT || 47392);
const logger = pino({ level: process.env.XPOS_WA_LOG || "warn" });
const log = (...a) => console.log(new Date().toISOString(), ...a);

/** site -> { dir, key, callback, host } */
function sites() {
	const out = new Map();
	const root = path.join(BENCH, "sites");
	let names = [];
	try {
		names = fs.readdirSync(root);
	} catch {
		return out;
	}
	for (const site of names) {
		const dir = path.join(root, site, "private", "xpos-whatsapp");
		try {
			const cfg = JSON.parse(fs.readFileSync(path.join(dir, "config.json"), "utf8"));
			if (cfg.key) out.set(site, { dir, ...cfg, host: cfg.host || site });
		} catch {
			/* not set up on this site */
		}
	}
	return out;
}

const sessions = new Map(); // `${site}|${id}` -> session
// Ids of the messages the system sent: a message "from us" that isn't one of them was written by a
// member of staff on the phone.
const ours = new Set();
// A message the system is sending right now may come back as "from us" before its id is known.
const sendingTo = new Map(); // jid -> time
const markSending = (jid) => sendingTo.set(jid, Date.now());
const justSent = (jid) => Date.now() - (sendingTo.get(jid) || 0) < 8000;
function remember(sent) {
	const id = sent?.key?.id;
	if (!id) return;
	ours.add(id);
	if (ours.size > 5000) ours.delete(ours.values().next().value);
}
let waVersion = null;

const safeId = (id) => /^[A-Za-z0-9_-]{4,64}$/.test(String(id || ""));
const digits = (jid) => String(jid || "").split("@")[0].split(":")[0].replace(/\D/g, "");

async function tell(site, method, body) {
	const cfg = sites().get(site);
	if (!cfg) return null;
	try {
		const res = await fetch(`${cfg.callback}/api/method/${method}`, {
			method: "POST",
			headers: { "Content-Type": "application/json", "X-Frappe-Site-Name": cfg.host, "X-XPOS-WA-Key": cfg.key },
			body: JSON.stringify(body),
			signal: AbortSignal.timeout(15000),
		});
		const data = await res.json().catch(() => ({}));
		return data?.message ?? null;
	} catch (e) {
		log("site call failed", site, method, String(e?.message || e));
		return null;
	}
}

/** The customer's phone: their number, or the phone behind a hidden id (lid). */
async function phoneOf(s, key) {
	for (const jid of [key.remoteJid, key.remoteJidAlt]) {
		if (jid && jid.endsWith("@s.whatsapp.net")) return digits(jid);
	}
	try {
		const pn = await s.sock?.signalRepository?.lidMapping?.getPNForLID?.(key.remoteJid);
		if (pn) return digits(pn);
	} catch {
		/* unknown */
	}
	return "";
}

function textOf(m) {
	const msg = m.message || {};
	return (
		msg.conversation ||
		msg.extendedTextMessage?.text ||
		msg.imageMessage?.caption ||
		msg.buttonsResponseMessage?.selectedDisplayText ||
		msg.listResponseMessage?.title ||
		""
	);
}

async function start(site, id) {
	const k = `${site}|${id}`;
	const cfg = sites().get(site);
	if (!cfg) throw new Error("site not set up");
	let s = sessions.get(k);
	if (s && ["open", "connecting", "qr"].includes(s.status)) return s;
	s = s || { site, id, status: "connecting", qr: "", me: "", tries: 0, qrCount: 0, wanted: true };
	s.wanted = true;
	s.status = "connecting";
	s.qr = "";
	s.qrCount = 0;
	sessions.set(k, s);
	const authDir = path.join(cfg.dir, "sessions", id);
	fs.mkdirSync(authDir, { recursive: true, mode: 0o700 });
	const { state, saveCreds } = await useMultiFileAuthState(authDir);
	if (!waVersion) {
		try {
			waVersion = (await fetchLatestBaileysVersion()).version;
		} catch {
			waVersion = undefined;
		}
	}
	const sock = makeWASocket({
		...(waVersion ? { version: waVersion } : {}),
		auth: state,
		logger,
		browser: Browsers.ubuntu("Chrome"),
		markOnlineOnConnect: false,
		syncFullHistory: false,
		printQRInTerminal: false,
	});
	s.sock = sock;
	sock.ev.on("creds.update", saveCreds);
	sock.ev.on("connection.update", async (u) => {
		if (u.qr) {
			s.qrCount += 1;
			s.status = "qr";
			s.qr = await QRCode.toDataURL(u.qr, { margin: 1, width: 320 }).catch(() => "");
		}
		if (u.connection === "open") {
			s.status = "open";
			s.qr = "";
			s.tries = 0;
			s.me = digits(sock.user?.id);
			log("open", site, id, s.me);
			void tell(site, "xpos.api.wa_web.status_changed", { session: id, status: "open", phone: s.me });
		}
		if (u.connection === "close") {
			const code = u.lastDisconnect?.error?.output?.statusCode;
			s.sock = null;
			if (code === DisconnectReason.loggedOut) {
				// Unlinked from the phone: forget the login, a new QR is needed.
				s.status = "logged_out";
				s.qr = "";
				fs.rmSync(authDir, { recursive: true, force: true });
				log("logged out", site, id);
				void tell(site, "xpos.api.wa_web.status_changed", { session: id, status: "logged_out", phone: s.me });
				return;
			}
			if (!s.wanted) {
				s.status = "stopped";
				return;
			}
			const linked = !!state.creds?.registered;
			if (!linked && s.qrCount >= 5) {
				// Nobody scanned the QR in time: stop until "Link" is pressed again.
				s.status = "qr_expired";
				s.qr = "";
				return;
			}
			s.status = "reconnecting";
			s.tries += 1;
			const wait = code === DisconnectReason.restartRequired ? 500 : Math.min(60000, 1000 * 2 ** Math.min(s.tries, 6));
			if (linked) void tell(site, "xpos.api.wa_web.status_changed", { session: id, status: "connecting", phone: s.me });
			setTimeout(() => s.wanted && start(site, id).catch((e) => log("restart failed", id, e?.message)), wait);
		}
	});
	sock.ev.on("messages.upsert", async ({ messages, type }) => {
		for (const m of messages || []) {
			const jid = m.key?.remoteJid || "";
			if (!jid || isJidGroup(jid) || jid === "status@broadcast" || jid.endsWith("@newsletter") || jid.endsWith("@broadcast")) continue;
			if (m.key.fromMe) {
				// Written by a member of staff on the phone (not by the system): the site may pause
				// the automatic answers to this customer.
				if (!ours.has(m.key.id) && !justSent(jid) && textOf(m) && Date.now() / 1000 - Number(m.messageTimestamp || 0) < 600) {
					const phone = await phoneOf(s, m.key);
					void tell(site, "xpos.api.wa_web.staff_replied", { session: id, phone, jid });
				}
				continue;
			}
			if (type !== "notify") continue;
			const text = textOf(m).trim();
			const phone = await phoneOf(s, m.key);
			const answer = await tell(site, "xpos.api.wa_web.incoming", { session: id, phone, text, name: m.pushName || "", jid });
			if (answer?.reply && s.sock) {
				void paced(s, async () => {
					try {
						markSending(jid);
						remember(await s.sock?.sendMessage(jid, { text: String(answer.reply) }));
					} catch (e) {
						log("reply failed", id, String(e?.message || e));
					}
				});
			}
		}
	});
	return s;
}

async function stop(site, id, logout) {
	const k = `${site}|${id}`;
	const s = sessions.get(k);
	const cfg = sites().get(site);
	if (s) {
		s.wanted = false;
		try {
			if (logout && s.sock) await s.sock.logout();
		} catch {
			/* already gone */
		}
		try {
			s.sock?.end?.(undefined);
		} catch {
			/* closed */
		}
		s.sock = null;
		s.status = logout ? "logged_out" : "stopped";
		s.qr = "";
	}
	if (logout && cfg) fs.rmSync(path.join(cfg.dir, "sessions", id), { recursive: true, force: true });
}

// Messages from one number go out a few seconds apart (never a burst: that is what makes WhatsApp
// suspect a number). Each number has its own line.
const GAP_MIN = 2500;
const GAP_MAX = 5000;
function paced(s, job) {
	const run = async () => {
		const wait = (s.lastSent || 0) + GAP_MIN + Math.random() * (GAP_MAX - GAP_MIN) - Date.now();
		if (wait > 0) await new Promise((r) => setTimeout(r, wait));
		try {
			return await job();
		} finally {
			s.lastSent = Date.now();
		}
	};
	const next = (s.line || Promise.resolve()).then(run, run);
	s.line = next.catch(() => undefined);
	return next;
}

async function send(site, id, to, text) {
	const s = sessions.get(`${site}|${id}`);
	if (!s || s.status !== "open" || !s.sock) return { ok: false, error: "not_connected" };
	let jid = String(to || "");
	if (!jid.includes("@")) {
		const n = jid.replace(/\D/g, "");
		if (n.length < 8) return { ok: false, error: "bad_number" };
		const [found] = (await s.sock.onWhatsApp(n).catch(() => [])) || [];
		if (found && found.exists === false) return { ok: false, error: "not_on_whatsapp" };
		jid = found?.jid || `${n}@s.whatsapp.net`;
	}
	return paced(s, async () => {
		if (!s.sock || s.status !== "open") return { ok: false, error: "not_connected" };
		try {
			markSending(jid);
			remember(await s.sock.sendMessage(jid, { text: String(text || "").slice(0, 4000) }));
			return { ok: true };
		} catch (e) {
			return { ok: false, error: String(e?.message || e) };
		}
	});
}

async function groups(site, id) {
	const s = sessions.get(`${site}|${id}`);
	if (!s || s.status !== "open" || !s.sock) return [];
	const all = await s.sock.groupFetchAllParticipating().catch(() => ({}));
	return Object.values(all || {})
		.map((g) => ({ id: g.id, subject: g.subject || g.id }))
		.sort((a, b) => a.subject.localeCompare(b.subject));
}

function view(s) {
	if (!s) return { status: "stopped", qr: "", phone: "" };
	return { status: s.status === "reconnecting" ? "connecting" : s.status, qr: s.qr || "", phone: s.me || "" };
}

// ------------------------------------------------------------------ local HTTP API

function body(req) {
	return new Promise((resolve) => {
		let raw = "";
		req.on("data", (c) => {
			raw += c;
			if (raw.length > 64 * 1024) req.destroy();
		});
		req.on("end", () => {
			try {
				resolve(raw ? JSON.parse(raw) : {});
			} catch {
				resolve({});
			}
		});
	});
}

const server = http.createServer(async (req, res) => {
	const reply = (code, data) => {
		res.writeHead(code, { "Content-Type": "application/json" });
		res.end(JSON.stringify(data));
	};
	try {
		const url = new URL(req.url, "http://127.0.0.1");
		if (url.pathname === "/health") return reply(200, { ok: true, sessions: sessions.size });
		const site = String(req.headers["x-site"] || "");
		const cfg = sites().get(site);
		if (!cfg || req.headers["x-key"] !== cfg.key) return reply(403, { error: "forbidden" });
		const data = req.method === "POST" ? await body(req) : Object.fromEntries(url.searchParams);
		const id = String(data.id || "");
		if (!safeId(id)) return reply(400, { error: "bad id" });
		const k = `${site}|${id}`;
		switch (url.pathname) {
			case "/start":
				return reply(200, view(await start(site, id)));
			case "/status":
				return reply(200, view(sessions.get(k)));
			case "/logout":
				await stop(site, id, true);
				return reply(200, view(sessions.get(k)));
			case "/stop":
				await stop(site, id, false);
				return reply(200, view(sessions.get(k)));
			case "/send":
				return reply(200, await send(site, id, data.to, data.text));
			case "/groups":
				return reply(200, await groups(site, id));
			default:
				return reply(404, { error: "not found" });
		}
	} catch (e) {
		log("request failed", String(e?.message || e));
		return reply(500, { error: String(e?.message || e) });
	}
});

server.listen(PORT, "127.0.0.1", () => {
	log(`xpos-whatsapp listening on 127.0.0.1:${PORT}, bench ${BENCH}`);
	// Numbers linked before keep working after a restart (no new QR).
	for (const [site, cfg] of sites()) {
		const dir = path.join(cfg.dir, "sessions");
		let ids = [];
		try {
			ids = fs.readdirSync(dir);
		} catch {
			continue;
		}
		for (const id of ids) {
			if (!safeId(id) || !fs.existsSync(path.join(dir, id, "creds.json"))) continue;
			start(site, id).catch((e) => log("resume failed", site, id, e?.message));
		}
	}
});

for (const sig of ["SIGINT", "SIGTERM"]) {
	process.on(sig, () => {
		for (const s of sessions.values()) {
			s.wanted = false;
			try {
				s.sock?.end?.(undefined);
			} catch {
				/* closing */
			}
		}
		server.close(() => process.exit(0));
		setTimeout(() => process.exit(0), 3000).unref();
	});
}
