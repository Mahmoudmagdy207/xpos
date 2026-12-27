// The sync engine: pulls punches and people from the branch fingerprint devices and sends them to
// the server. Used by the Windows service (runs with the computer, nobody needs to sign in) and,
// on a computer without the service, by the window app itself.
"use strict";

const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");
const { Hikvision } = require("./hikvision");

/**
 * @param {{dataDir: string, version: string, seal: (s: string) => string | Promise<string>, open: (s: string) => string, onStatus?: (s: object) => void}} opts
 */
function createCore(opts) {
	const { dataDir, version: VERSION, seal: sealToken, open: openToken } = opts;
	let timer = null;
	let running = false;
	let stopped = false;
	const status = { state: "idle", message: "", lastRun: "", devices: {} };

	// -------------------------------------------------------------- files
	fs.mkdirSync(dataDir, { recursive: true });
	const file = (n) => path.join(dataDir, n);
	const readJson = (n, d) => {
		try {
			return JSON.parse(fs.readFileSync(file(n), "utf8"));
		} catch {
			return d;
		}
	};
	// Written whole then renamed: a power cut never leaves half a file.
	const writeJson = (n, v) => {
		const tmp = file(`${n}.tmp`);
		fs.writeFileSync(tmp, JSON.stringify(v, null, 1));
		fs.renameSync(tmp, file(n));
	};

	function log(...parts) {
		const line = `${new Date().toISOString()} ${parts.join(" ")}`;
		try {
			fs.mkdirSync(file("logs"), { recursive: true });
			fs.appendFileSync(file(`logs/sync-${new Date().toISOString().slice(0, 10)}.log`), line + "\n");
		} catch {}
		console.log(line);
	}

	const config = () => readJson("config.json", { server: "", token: "", agentName: os.hostname(), cursors: {} });
	const saveConfig = (c) => writeJson("config.json", c);
	const token = (c) => (c.token ? openToken(c.token) : "");

	// Punches not sent yet: [{device, punches:[...]}]
	const queue = () => readJson("queue.json", []);
	const saveQueue = (q) => writeJson("queue.json", q);

	function push() {
		const c = config();
		opts.onStatus?.(snapshot(c));
	}
	function snapshot(c = config()) {
		return { ...status, waiting: queue().reduce((s, i) => s + i.punches.length, 0), server: c.server, agentName: c.agentName, paired: !!(c.server && token(c)), version: VERSION };
	}

	// -------------------------------------------------------------- server
	async function api(method, args = {}, { post = false, cookie = "" } = {}) {
		const c = config();
		const url = `${c.server.replace(/\/$/, "")}/api/method/${method}`;
		const headers = { Accept: "application/json", "X-XPOS-Agent": token(c) };
		if (cookie) headers.Cookie = cookie;
		let res;
		if (post) {
			headers["Content-Type"] = "application/json";
			res = await fetch(url, { method: "POST", headers, body: JSON.stringify(args), signal: AbortSignal.timeout(60000) });
		} else {
			const q = new URLSearchParams(args).toString();
			res = await fetch(q ? `${url}?${q}` : url, { headers, signal: AbortSignal.timeout(30000) });
		}
		const text = await res.text();
		let body = {};
		try {
			body = JSON.parse(text);
		} catch {}
		if (!res.ok) {
			let msg = body._server_messages || body.message || body.exc_type || text.slice(0, 200);
			try {
				msg = JSON.parse(JSON.parse(body._server_messages)[0]).message;
			} catch {}
			const err = new Error(String(msg || `HTTP ${res.status}`));
			err.status = res.status;
			throw err;
		}
		return body.message;
	}

	/** Sign in with the owner's / a manager's user (typed by them) and get this computer's key. */
	async function pair({ server, usr, pwd, agentName }) {
		server = String(server || "").trim().replace(/\/$/, "");
		if (!/^https?:\/\//.test(server)) server = `https://${server}`;
		const login = await fetch(`${server}/api/method/login`, {
			method: "POST",
			headers: { "Content-Type": "application/json", Accept: "application/json" },
			body: JSON.stringify({ usr, pwd }),
			signal: AbortSignal.timeout(30000),
		});
		if (!login.ok) throw new Error("Wrong user or password.");
		const cookie = (login.headers.getSetCookie?.() || [login.headers.get("set-cookie") || ""])
			.map((x) => x.split(";")[0])
			.filter(Boolean)
			.join("; ");
		const c = config();
		c.server = server;
		c.agentName = agentName || os.hostname();
		saveConfig(c);
		const res = await api("xpos.api.attendance_sync.pair", { agent_name: c.agentName }, { post: true, cookie });
		c.token = await sealToken(res.token);
		saveConfig(c);
		await fetch(`${server}/api/method/logout`, { headers: { Cookie: cookie } }).catch(() => undefined);
		log("paired as", c.agentName, "with", server);
		setTimeout(syncNow, 500);
		return { ok: true };
	}

	async function flushQueue() {
		let q = queue();
		while (q.length) {
			const item = q[0];
			const chunk = item.punches.slice(0, 200);
			await api("xpos.api.attendance_sync.push_punches", { device: item.device, punches: JSON.stringify(chunk) }, { post: true });
			item.punches = item.punches.slice(chunk.length);
			if (!item.punches.length) q.shift();
			saveQueue(q);
			q = queue();
		}
	}

	// -------------------------------------------------------------- the right time (the server's)
	let serverOffset = null; // ms to add to this computer's clock to get the server's
	function noteServerTime(cfg, asked) {
		const t = Number(cfg && cfg.server_epoch);
		if (!t) return;
		serverOffset = Math.round(t * 1000 - (asked + Date.now()) / 2);
	}
	const serverNow = () => Date.now() + (serverOffset || 0);

	// -------------------------------------------------------------- one pull
	async function pullDevice(d, c) {
		const st = (status.devices[d.name] = { name: d.device_name, ok: false, message: "", at: new Date().toLocaleString(), count: 0 });
		if (d.brand !== "Hikvision") {
			st.message = `${d.brand}: not supported yet`;
			await api("xpos.api.attendance_sync.report", { device: d.name, ok: 0, error: st.message }, { post: true }).catch(() => undefined);
			return;
		}
		// After a refused sign-in the device is left alone for a while: trying again and again makes
		// it lock this computer out (then even the right password is refused).
		const until = (c.blocked || {})[d.name];
		if (until && Date.now() < until) {
			st.message = `Refused sign-in: trying again at ${new Date(until).toLocaleTimeString()}`;
			return;
		}
		const dev = new Hikvision(d);
		try {
			const info = await dev.info();
			let drift = await dev.clockDrift(serverNow());
			// "Set the clock by itself": once an hour, when the device is off by more than a minute.
			const ck = `clock:${d.name}`;
			if (c.autoClock && serverOffset != null && Math.abs(drift) > 60 && (!c.cursors[ck] || Date.now() - Date.parse(c.cursors[ck]) > 3600000)) {
				c.cursors[ck] = new Date().toISOString();
				saveConfig(c);
				try {
					await dev.setClock(serverNow());
					log(d.device_name, "clock set, was off by", drift, "s");
					drift = await dev.clockDrift(serverNow());
				} catch (e) {
					log(d.device_name, "clock not set:", e.message);
				}
			}
			// Always the last 2 days at least (from the last pull if that is older; first time: 45
			// days). The server keeps each punch once, so asking again costs nothing.
			const cursor = c.cursors[d.name] ? new Date(c.cursors[d.name]) : new Date(Date.now() - 45 * 86400000);
			const from = new Date(Math.min(cursor.getTime() - 10 * 60000, Date.now() - 2 * 86400000));
			// Up to a day ahead: a device clock running ahead still gets its new punches.
			const to = new Date(Date.now() + 86400000);
			const all = await dev.punches(from, to);
			// Only the ones not sent before (kept 4 days on this computer).
			const seen = readJson("seen.json", {});
			const key = (p) => `${d.name}|${p.code}|${p.time}`;
			const punches = all.filter((p) => !seen[key(p)]);
			const now = Date.now();
			for (const p of punches) seen[key(p)] = now;
			for (const k of Object.keys(seen)) if (now - seen[k] > 4 * 86400000) delete seen[k];
			if (punches.length) {
				const q = queue();
				q.push({ device: d.name, punches });
				saveQueue(q);
			}
			writeJson("seen.json", seen);
			c.cursors[d.name] = new Date().toISOString();
			saveConfig(c);
			st.count = punches.length;
			// The people (new ones show up on the web to be linked) — every hour is enough.
			const pk = `people:${d.name}`;
			if (!c.cursors[pk] || Date.now() - Date.parse(c.cursors[pk]) > 3600000) {
				const people = await dev.people();
				await api("xpos.api.attendance_sync.push_people", { device: d.name, people: JSON.stringify(people) }, { post: true });
				c.cursors[pk] = new Date().toISOString();
				saveConfig(c);
				log(d.device_name, "people:", people.length);
			}
			st.ok = true;
			st.message = `${punches.length} punches`;
			log(d.device_name, "punches:", punches.length, "drift:", drift);
			await api("xpos.api.attendance_sync.report", { device: d.name, ok: 1, serial: info.serial, model: info.model, clock_drift: drift }, { post: true }).catch(() => undefined);
		} catch (e) {
			st.message = e.message;
			log(d.device_name, "ERROR", e.message);
			if (e.auth) {
				const wait = Math.max((e.unlockSeconds || 0) * 1000, 30 * 60000);
				const cc = config();
				cc.blocked = { ...(cc.blocked || {}), [d.name]: Date.now() + wait };
				saveConfig(cc);
				st.message = `${e.message} Trying again at ${new Date(Date.now() + wait).toLocaleTimeString()}.`;
			}
			await api("xpos.api.attendance_sync.report", { device: d.name, ok: 0, error: e.message }, { post: true }).catch(() => undefined);
		}
	}

	// -------------------------------------------------------------- devices added here
	// Their password stays on this computer (encrypted); the server only gets name, branch, model.
	const localDevices = () => config().devices || [];
	const unsealed = (d) => ({ ...d, password: d.pass ? openToken(d.pass) : "" });

	async function testDevice(d) {
		if (d.brand !== "Hikvision") throw new Error(`${d.brand}: not supported yet`);
		const dev = new Hikvision(d);
		const info = await dev.info();
		const people = await dev.people().catch(() => []);
		return { ...info, people: people.length };
	}

	async function registerDevice(d, info = {}) {
		const res = await api(
			"xpos.api.attendance_sync.register_device",
			{ key: d.key, device_name: d.device_name, branch: d.branch, brand: d.brand, ip: d.ip, port: d.port, username: d.username, serial: info.serial || "", model: info.model || "" },
			{ post: true },
		);
		const c = config();
		const row = (c.devices || []).find((x) => x.key === d.key);
		if (row) {
			row.server = res.name;
			row.registered = JSON.stringify([d.device_name, d.branch, d.brand, d.ip, d.port, d.username]);
			saveConfig(c);
		}
		return res;
	}

	/** Every device this computer pulls (from the web, and added here), ready to talk to. */
	async function everyDevice() {
		const asked = Date.now();
		const cfg = await api("xpos.api.attendance_sync.agent_config", { version: VERSION });
		noteServerTime(cfg, asked);
		const out = [];
		for (const d of cfg.devices || []) out.push({ id: d.name, label: d.device_name || d.name, name: d.name, dev: d });
		for (const ld of localDevices()) {
			if (!ld.server) continue;
			out.push({ id: ld.server, label: ld.device_name, name: ld.server, dev: { ...unsealed(ld), name: ld.server } });
		}
		return out;
	}

	async function syncNow() {
		if (running || stopped) return snapshot();
		const c = config();
		if (!c.server || !token(c)) {
			status.state = "setup";
			status.message = "Not paired yet";
			push();
			schedule(60000);
			return snapshot();
		}
		running = true;
		status.state = "running";
		push();
		try {
			await flushQueue().catch((e) => log("send later:", e.message));
			const asked = Date.now();
			const cfg = await api("xpos.api.attendance_sync.agent_config", { version: VERSION });
			noteServerTime(cfg, asked);
			for (const d of cfg.devices || []) await pullDevice(d, c);
			for (const ld of localDevices()) {
				const sig = JSON.stringify([ld.device_name, ld.branch, ld.brand, ld.ip, ld.port, ld.username]);
				if (!ld.server || ld.registered !== sig) await registerDevice(ld);
				const fresh = localDevices().find((x) => x.key === ld.key) || ld;
				if (!fresh.server) continue; // not on the server yet (no internet): next time
				if (cfg.mine && cfg.mine[fresh.key] === 0) continue; // stopped from the web
				await pullDevice({ ...unsealed(fresh), name: fresh.server }, config());
			}
			await flushQueue();
			status.state = Object.values(status.devices).every((d) => d.ok) ? "ok" : "warn";
			status.message = "";
			schedule((cfg.interval_minutes || 5) * 60000);
		} catch (e) {
			status.state = "warn";
			status.message = e.status === 401 || e.status === 403 ? "This computer is not allowed anymore: pair it again." : `No connection to the server (${e.message}). Punches are kept here.`;
			log("ERROR", e.message);
			schedule(5 * 60000);
		} finally {
			running = false;
			status.lastRun = new Date().toLocaleString();
			push();
		}
		return snapshot();
	}

	function schedule(ms) {
		clearTimeout(timer);
		if (!stopped) timer = setTimeout(syncNow, ms);
	}

	// -------------------------------------------------------------- what the window asks for
	const actions = {
		status: () => snapshot(),
		sync: () => syncNow(),
		pair: (a) => pair(a),
		branches: async () => {
			try {
				return { ok: true, branches: await api("xpos.api.attendance_sync.agent_branches") };
			} catch (e) {
				return { ok: false, message: e.message, branches: [] };
			}
		},
		devices: () => localDevices().map(({ pass, ...d }) => ({ ...d, hasPassword: !!pass })),
		"test-device": async (d) => {
			try {
				const old = localDevices().find((x) => x.key === d.key);
				const dev = { ...d, password: d.password || (old ? unsealed(old).password : "") };
				const info = await testDevice(dev);
				if (old?.server) {
					const c = config();
					if (c.blocked) delete c.blocked[old.server];
					saveConfig(c);
				}
				return { ok: true, info };
			} catch (e) {
				return { ok: false, message: e.message };
			}
		},
		"save-device": async (d) => {
			try {
				if (!d.ip || !d.branch || !d.device_name) throw new Error("Write the name, the branch and the IP.");
				const c = config();
				c.devices = c.devices || [];
				let row = c.devices.find((x) => x.key === d.key);
				if (!row) {
					row = { key: crypto.randomUUID() };
					c.devices.push(row);
				}
				Object.assign(row, { device_name: d.device_name, branch: d.branch, brand: d.brand || "Hikvision", ip: String(d.ip).trim(), port: Number(d.port) || 80, username: d.username || "admin" });
				if (d.password) row.pass = await sealToken(d.password);
				if (row.server && c.blocked) delete c.blocked[row.server];
				saveConfig(c);
				let info = {};
				try {
					info = await testDevice(unsealed(row));
				} catch (e) {
					log("saved, device not answering:", e.message);
				}
				await registerDevice(row, info).catch((e) => log("register later:", e.message));
				setTimeout(syncNow, 500);
				return { ok: true };
			} catch (e) {
				return { ok: false, message: e.message };
			}
		},
		"remove-device": async (key) => {
			const c = config();
			c.devices = (c.devices || []).filter((x) => x.key !== key);
			saveConfig(c);
			await api("xpos.api.attendance_sync.remove_device", { key }, { post: true }).catch(() => undefined);
			return { ok: true };
		},
		"device-choices": async () => {
			try {
				return { ok: true, devices: (await everyDevice()).map((d) => ({ id: d.id, label: d.label })), autoClock: !!config().autoClock };
			} catch (e) {
				return { ok: false, message: e.message, devices: [], autoClock: !!config().autoClock };
			}
		},
		// Pull a period chosen by hand and send it (the server keeps each punch once).
		"pull-range": async ({ id, from, to }) => {
			try {
				const f = new Date(from);
				const t = new Date(to);
				if (Number.isNaN(f.getTime()) || Number.isNaN(t.getTime()) || f >= t) throw new Error("Choose a start before the end.");
				const list = (await everyDevice()).filter((d) => !id || d.id === id);
				if (!list.length) throw new Error("No device.");
				let total = 0;
				for (const d of list) {
					const punches = await new Hikvision(d.dev).punches(f, t);
					total += punches.length;
					if (punches.length) {
						const q = queue();
						q.push({ device: d.name, punches });
						saveQueue(q);
					}
					log(d.label, "pulled by hand", f.toISOString(), "→", t.toISOString(), ":", punches.length);
				}
				await flushQueue();
				const waiting = queue().reduce((s, i) => s + i.punches.length, 0);
				return { ok: true, count: total, waiting };
			} catch (e) {
				return { ok: false, message: e.message };
			}
		},
		// Set the device clock to the server's time now.
		"set-clock": async ({ id }) => {
			try {
				const list = (await everyDevice()).filter((d) => !id || d.id === id);
				if (serverOffset == null) throw new Error("No time from the server.");
				const out = [];
				for (const d of list) {
					const dev = new Hikvision(d.dev);
					const before = await dev.clockDrift(serverNow());
					await dev.setClock(serverNow());
					const after = await dev.clockDrift(serverNow());
					log(d.label, "clock set by hand, was", before, "s, now", after, "s");
					await api("xpos.api.attendance_sync.report", { device: d.name, ok: 1, clock_drift: after }, { post: true }).catch(() => undefined);
					out.push({ label: d.label, before, after });
				}
				return { ok: true, devices: out };
			} catch (e) {
				return { ok: false, message: e.message };
			}
		},
		"auto-clock": (on) => {
			const c = config();
			c.autoClock = !!on;
			saveConfig(c);
			return c.autoClock;
		},
	};

	return {
		actions,
		log,
		config,
		start: (delay = 3000) => {
			stopped = false;
			log("start", VERSION);
			schedule(delay);
		},
		stop: () => {
			stopped = true;
			clearTimeout(timer);
		},
		snapshot,
	};
}

module.exports = { createCore };
