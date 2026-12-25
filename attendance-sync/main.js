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
	const dev = new Hikvision(d);
	try {
		const info = await dev.info();
		const drift = await dev.clockDrift();
		// From the last pull (10 minutes back, the server keeps each punch once); first time: 45 days.
		const cursor = c.cursors[d.name] ? new Date(c.cursors[d.name]) : new Date(Date.now() - 45 * 86400000);
		const from = new Date(cursor.getTime() - 10 * 60000);
		const to = new Date(Date.now() + 60000);
		const punches = await dev.punches(from, to);
		if (punches.length) {
			const q = queue();
			q.push({ device: d.name, punches });
			saveQueue(q);
		}
		c.cursors[d.name] = to.toISOString();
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
		await api("xpos.api.attendance_sync.report", { device: d.name, ok: 0, error: e.message }, { post: true }).catch(() => undefined);
	}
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
		const cfg = await api("xpos.api.attendance_sync.agent_config", { version: VERSION });
		for (const d of cfg.devices || []) await pullDevice(d, c);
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
	win?.webContents.send("status", { ...status, server: config().server, agentName: config().agentName, version: VERSION });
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
