// Attendance Sync: pulls punches and people from the branch fingerprint devices (on this
// computer's network) every few minutes and sends them to the server. Runs in the tray, starts with
// Windows, keeps what it could not send yet and sends it when the internet is back.
"use strict";

const { app, BrowserWindow, Tray, Menu, ipcMain, safeStorage, nativeImage } = require("electron");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { Hikvision } = require("./hikvision");

const VERSION = app.getVersion();
let win = null;
let tray = null;
let timer = null;
let running = false;
const status = { state: "idle", message: "", lastRun: "", devices: {} };

// ------------------------------------------------------------------ files

const dir = () => app.getPath("userData");
const file = (n) => path.join(dir(), n);
const readJson = (n, d) => {
	try {
		return JSON.parse(fs.readFileSync(file(n), "utf8"));
	} catch {
		return d;
	}
};
const writeJson = (n, v) => fs.writeFileSync(file(n), JSON.stringify(v, null, 1));

function log(...parts) {
	const line = `${new Date().toISOString()} ${parts.join(" ")}`;
	try {
		fs.mkdirSync(file("logs"), { recursive: true });
		fs.appendFileSync(file(`logs/sync-${new Date().toISOString().slice(0, 10)}.log`), line + "\n");
	} catch {}
	console.log(line);
}

function config() {
	return readJson("config.json", { server: "", token: "", agentName: os.hostname(), cursors: {} });
}
function saveConfig(c) {
	writeJson("config.json", c);
}
function token(c) {
	if (!c.token) return "";
	try {
		return safeStorage.isEncryptionAvailable() ? safeStorage.decryptString(Buffer.from(c.token, "base64")) : Buffer.from(c.token, "base64").toString();
	} catch {
		return "";
	}
}
function sealToken(t) {
	return (safeStorage.isEncryptionAvailable() ? safeStorage.encryptString(t) : Buffer.from(t)).toString("base64");
}

// Punches not sent yet: [{device, punches:[...]}]
const queue = () => readJson("queue.json", []);
const saveQueue = (q) => writeJson("queue.json", q);

// ------------------------------------------------------------------ server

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

/** Sign in with the owner's / a manager's user (typed by them here) and get this computer's key. */
async function pairWith(server, usr, pwd, agentName) {
	server = server.trim().replace(/\/$/, "");
	if (!/^https?:\/\//.test(server)) server = `https://${server}`;
	const login = await fetch(`${server}/api/method/login`, {
		method: "POST",
		headers: { "Content-Type": "application/json", Accept: "application/json" },
		body: JSON.stringify({ usr, pwd }),
		signal: AbortSignal.timeout(30000),
	});
	if (!login.ok) throw new Error("Wrong user or password.");
	const cookie = (login.headers.getSetCookie?.() || [login.headers.get("set-cookie") || ""])
		.map((c) => c.split(";")[0])
		.filter(Boolean)
		.join("; ");
	const c = config();
	c.server = server;
	c.agentName = agentName || os.hostname();
	saveConfig(c);
	const res = await api("xpos.api.attendance_sync.pair", { agent_name: c.agentName }, { post: true, cookie });
	c.token = sealToken(res.token);
	saveConfig(c);
	await fetch(`${server}/api/method/logout`, { headers: { Cookie: cookie } }).catch(() => undefined);
	log("paired as", c.agentName, "with", server);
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

// ------------------------------------------------------------------ one pull

async function pullDevice(d, c) {
	const st = (status.devices[d.name] = { name: d.device_name, ok: false, message: "", at: new Date().toLocaleString(), count: 0 });
	if (d.brand !== "Hikvision") {
		st.message = `${d.brand}: not supported yet`;
		await api("xpos.api.attendance_sync.report", { device: d.name, ok: 0, error: st.message }, { post: true }).catch(() => undefined);
		return;
	}
	// After a refused sign-in the device is left alone for a while: trying again and again makes it
	// lock this computer out (then even the right password is refused).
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
		// Always the last 2 days at least (from the last pull if that is older; first time: 45 days).
		// The server keeps each punch once, so asking again costs nothing — while a narrow window
		// loses punches whenever this computer's clock and the device's differ or the clock was
		// changed by hand (a cursor saved with a wrong clock skipped real punches).
		const cursor = c.cursors[d.name] ? new Date(c.cursors[d.name]) : new Date(Date.now() - 45 * 86400000);
		const from = new Date(Math.min(cursor.getTime() - 10 * 60000, Date.now() - 2 * 86400000));
		// Up to a day ahead: a device clock running ahead of this computer still gets its new punches.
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

// ------------------------------------------------------------------ devices added here
// Their password stays on this computer (encrypted); the server only gets name, branch, model.

const crypto = require("crypto");

function localDevices() {
	return config().devices || [];
}

function unsealed(d) {
	return { ...d, password: d.pass ? openToken(d.pass) : "" };
}

function openToken(v) {
	try {
		return safeStorage.isEncryptionAvailable() ? safeStorage.decryptString(Buffer.from(v, "base64")) : Buffer.from(v, "base64").toString();
	} catch {
		return "";
	}
}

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

// ------------------------------------------------------------------ the right time (the server's)

let serverOffset = null; // ms to add to this computer's clock to get the server's
function noteServerTime(cfg, asked) {
	const t = Number(cfg && cfg.server_epoch);
	if (!t) return;
	const back = Date.now();
	serverOffset = Math.round(t * 1000 - (asked + back) / 2);
}
const serverNow = () => Date.now() + (serverOffset || 0);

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
	if (running) return;
	const c = config();
	if (!c.server || !token(c)) {
		status.state = "setup";
		status.message = "Not paired yet";
		push();
		return;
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
		status.waiting = queue().reduce((s, i) => s + i.punches.length, 0);
		push();
	}
}

function schedule(ms) {
	clearTimeout(timer);
	timer = setTimeout(syncNow, ms);
}

// ------------------------------------------------------------------ window / tray

function push() {
	if (tray) tray.setToolTip(`Attendance Sync — ${status.state}${status.message ? `: ${status.message}` : ""}`);
	const c = config();
	win?.webContents.send("status", { ...status, server: c.server, agentName: c.agentName, paired: !!(c.server && token(c)), version: VERSION });
}

function openWindow() {
	if (win) {
		win.show();
		win.focus();
		return;
	}
	win = new BrowserWindow({
		width: 560,
		height: 640,
		title: "Attendance Sync",
		autoHideMenuBar: true,
		webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, nodeIntegration: false },
	});
	win.loadFile(path.join(__dirname, "index.html"));
	win.on("close", (e) => {
		if (!app.isQuitting) {
			e.preventDefault();
			win.hide();
		}
	});
	win.webContents.on("did-finish-load", push);
}

ipcMain.handle("pair", async (_e, { server, usr, pwd, agentName }) => {
	try {
		await pairWith(server, usr, pwd, agentName);
		setTimeout(syncNow, 500);
		return { ok: true };
	} catch (e) {
		return { ok: false, message: e.message };
	}
});
ipcMain.handle("branches", async () => {
	try {
		return { ok: true, branches: await api("xpos.api.attendance_sync.agent_branches") };
	} catch (e) {
		return { ok: false, message: e.message, branches: [] };
	}
});
ipcMain.handle("devices", () => localDevices().map(({ pass, ...d }) => ({ ...d, hasPassword: !!pass })));
ipcMain.handle("test-device", async (_e, d) => {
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
});
ipcMain.handle("save-device", async (_e, d) => {
	try {
		if (!d.ip || !d.branch || !d.device_name) throw new Error("Write the name, the branch and the IP.");
		const c = config();
		c.devices = c.devices || [];
		let row = c.devices.find((x) => x.key === d.key);
		if (!row) {
			row = { key: crypto.randomUUID() };
			c.devices.push(row);
		}
		Object.assign(row, { device_name: d.device_name, branch: d.branch, brand: d.brand || "Hikvision", ip: d.ip.trim(), port: Number(d.port) || 80, username: d.username || "admin" });
		if (d.password) row.pass = sealToken(d.password);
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
});
ipcMain.handle("remove-device", async (_e, key) => {
	const c = config();
	c.devices = (c.devices || []).filter((x) => x.key !== key);
	saveConfig(c);
	await api("xpos.api.attendance_sync.remove_device", { key }, { post: true }).catch(() => undefined);
	return { ok: true };
});
ipcMain.handle("device-choices", async () => {
	try {
		return { ok: true, devices: (await everyDevice()).map((d) => ({ id: d.id, label: d.label })), autoClock: !!config().autoClock };
	} catch (e) {
		return { ok: false, message: e.message, devices: [], autoClock: !!config().autoClock };
	}
});
// Pull a period chosen by hand and send it (the server keeps each punch once).
ipcMain.handle("pull-range", async (_e, { id, from, to }) => {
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
});
// Set the device clock to the server's time now.
ipcMain.handle("set-clock", async (_e, { id }) => {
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
});
ipcMain.handle("auto-clock", (_e, on) => {
	const c = config();
	c.autoClock = !!on;
	saveConfig(c);
	return c.autoClock;
});
ipcMain.handle("sync", async () => {
	await syncNow();
	return status;
});

if (!app.requestSingleInstanceLock()) {
	app.quit();
} else {
	app.on("second-instance", openWindow);
	app.whenReady().then(() => {
		app.setLoginItemSettings({ openAtLogin: true, args: ["--hidden"] });
		const icon = nativeImage.createFromPath(path.join(__dirname, "icon.ico"));
		tray = new Tray(icon);
		tray.setContextMenu(
			Menu.buildFromTemplate([
				{ label: "Open", click: openWindow },
				{ label: "Pull now", click: () => syncNow() },
				{ type: "separator" },
				{
					label: "Quit",
					click: () => {
						app.isQuitting = true;
						app.quit();
					},
				},
			]),
		);
		tray.on("click", openWindow);
		if (!process.argv.includes("--hidden") || !config().token) openWindow();
		try {
			const { autoUpdater } = require("electron-updater");
			autoUpdater.autoDownload = true;
			autoUpdater.autoInstallOnAppQuit = true;
			autoUpdater.on("update-downloaded", () => autoUpdater.quitAndInstall(true, true));
			autoUpdater.checkForUpdates().catch(() => undefined);
			setInterval(() => autoUpdater.checkForUpdates().catch(() => undefined), 6 * 3600000);
		} catch {}
		log("start", VERSION);
		setTimeout(syncNow, 3000);
	});
	app.on("window-all-closed", (e) => e.preventDefault?.());
}
