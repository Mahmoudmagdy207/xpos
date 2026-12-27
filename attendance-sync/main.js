// Attendance Sync (the window and tray). The pulling itself runs as a Windows service that starts
// with the computer, so punches keep going up after a restart even when nobody signs in to
// Windows. The first time (once, with the Windows "allow changes" prompt) this app installs the
// service and moves this computer's pairing and devices to it: no pairing again.
// Without the service (prompt refused, not Windows) the app pulls by itself as before.
"use strict";

const { app, BrowserWindow, Tray, Menu, ipcMain, safeStorage, nativeImage } = require("electron");
const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");
const { execFile } = require("child_process");
const { createCore } = require("./core");

const VERSION = app.getVersion();
const isWin = process.platform === "win32";
const SERVICE_HOME = path.join(process.env.ProgramData || "C:\\ProgramData", "AttendanceSync");
const SERVICE_PORT = 47391;
// Each step of starting written down (to see where a computer gets stuck).
function boot(msg) {
	try {
		const dir = path.join(app.getPath("userData"), "logs");
		fs.mkdirSync(dir, { recursive: true });
		fs.appendFileSync(path.join(dir, "boot.log"), `${new Date().toISOString()} [${process.pid}] ${msg}\n`);
	} catch {}
}
boot(`process start ${VERSION} ${process.argv.slice(1).join(" ")}`);
process.on("uncaughtException", (e) => boot(`ERROR ${e && e.stack ? e.stack : e}`));
process.on("unhandledRejection", (e) => boot(`ERROR (promise) ${e && e.stack ? e.stack : e}`));

let win = null;
let tray = null;
let mode = "local"; // "service" once the service answers
let lastStatus = {};

// ------------------------------------------------------------------ encryption
// Old values: sealed for this Windows user. Moved to the service: sealed for this computer ("m1:").
const dpapi = isWin ? require("./dpapi") : null;
function openAny(v) {
	if (!v) return "";
	if (String(v).startsWith("m1:")) return dpapi ? dpapi.open(v) : "";
	try {
		return safeStorage.isEncryptionAvailable() ? safeStorage.decryptString(Buffer.from(v, "base64")) : Buffer.from(v, "base64").toString();
	} catch {
		return "";
	}
}
const sealUser = (t) => (safeStorage.isEncryptionAvailable() ? safeStorage.encryptString(t) : Buffer.from(t)).toString("base64");

// ------------------------------------------------------------------ working alone (no service)
let local = null;
function localCore() {
	if (!local) local = createCore({ dataDir: app.getPath("userData"), version: VERSION, seal: sealUser, open: openAny, onStatus: show });
	return local;
}

// ------------------------------------------------------------------ the service
function serviceKey() {
	try {
		return fs.readFileSync(path.join(SERVICE_HOME, "key.txt"), "utf8").trim();
	} catch {
		return "";
	}
}
async function serviceCall(method, args) {
	const key = serviceKey();
	if (!key) throw new Error("no service");
	const res = await fetch(`http://127.0.0.1:${SERVICE_PORT}/rpc`, {
		method: "POST",
		headers: { "Content-Type": "application/json", "x-key": key },
		body: JSON.stringify({ method, args }),
		signal: AbortSignal.timeout(method === "pull-range" || method === "sync" ? 10 * 60000 : 120000),
	});
	const body = await res.json().catch(() => null);
	if (!res.ok) throw new Error((body && body.message) || `service ${res.status}`);
	return body;
}
async function serviceStatus() {
	const key = serviceKey();
	if (!key) return null;
	try {
		const res = await fetch(`http://127.0.0.1:${SERVICE_PORT}/status`, { headers: { "x-key": key }, signal: AbortSignal.timeout(4000) });
		return res.ok ? await res.json() : null;
	} catch {
		return null;
	}
}

/** Service answering: it does the work and this app only shows it; else this app works alone. */
async function checkMode() {
	const st = isWin ? await serviceStatus() : null;
	if (st) {
		if (mode !== "service") {
			mode = "service";
			local?.stop();
			boot("using the service");
			log("using the service", st.version);
		}
		show(st);
	} else if (mode === "service") {
		// The service stopped answering: pull here meanwhile (punches never wait).
		mode = "local";
		localCore().start(1000);
		boot("service stopped answering");
		log("service not answering: pulling here");
	}
	return st;
}

const call = (method, args) => (mode === "service" ? serviceCall(method, args) : localCore().actions[method](args));

function log(...parts) {
	try {
		localCore().log(...parts);
	} catch {}
}

// ------------------------------------------------------------------ installing the service (once)
function readLocalConfig() {
	try {
		return JSON.parse(fs.readFileSync(path.join(app.getPath("userData"), "config.json"), "utf8"));
	} catch {
		return null;
	}
}
function writeLocalConfig(c) {
	fs.writeFileSync(path.join(app.getPath("userData"), "config.json"), JSON.stringify(c, null, 1));
}

let installing = false;
/** Moves the pairing and devices to the service (sealed for this computer) and installs it. */
async function installService({ asked = false } = {}) {
	if (!isWin || installing) return { ok: false, message: "Windows only." };
	const c = readLocalConfig();
	if (!c || !c.server || !openAny(c.token)) return { ok: false, message: "Pair this computer first." };
	if (!asked && c.serviceDeclined) return { ok: false, message: "declined" };
	installing = true;
	const tmp = path.join(os.tmpdir(), `attendance-move-${crypto.randomBytes(6).toString("hex")}.json`);
	try {
		boot("service: sealing the pairing for this computer");
		const moved = { ...c, token: await dpapi.seal(openAny(c.token)) };
		moved.devices = [];
		for (const d of c.devices || []) moved.devices.push(d.pass ? { ...d, pass: await dpapi.seal(openAny(d.pass)) } : d);
		boot("service: asking Windows to install it");
		delete moved.serviceDeclined;
		delete moved.movedToService;
		fs.writeFileSync(tmp, JSON.stringify(moved, null, 1));
		const source = path.join(process.resourcesPath, "service");
		const q = (s) => `'"${String(s).replace(/'/g, "''")}"'`;
		const inner = `@('-NoProfile','-ExecutionPolicy','Bypass','-File',${q(path.join(source, "install-service.ps1"))},'-Source',${q(source)},'-Migrate',${q(tmp)},'-UserData',${q(app.getPath("userData"))})`;
		const cmd = `$p = Start-Process -FilePath powershell.exe -Verb RunAs -Wait -PassThru -WindowStyle Hidden -ArgumentList ${inner}; exit $p.ExitCode`;
		await new Promise((resolve, reject) =>
			execFile("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command", cmd], { windowsHide: true, timeout: 5 * 60000 }, (err) => (err ? reject(err) : resolve())),
		);
		// Up to half a minute for it to start answering.
		for (let i = 0; i < 15; i++) {
			if (await checkMode()) break;
			await new Promise((r) => setTimeout(r, 2000));
		}
		if (mode !== "service") throw new Error("The service did not start.");
		const fresh = readLocalConfig() || c;
		fresh.movedToService = VERSION;
		delete fresh.serviceDeclined;
		writeLocalConfig(fresh);
		log("service installed; pairing moved");
		return { ok: true };
	} catch (e) {
		const cc = readLocalConfig() || c;
		// Not asked again by itself (the button in the window does it).
		cc.serviceDeclined = true;
		writeLocalConfig(cc);
		log("service not installed:", e.message);
		return { ok: false, message: "Not installed (the Windows prompt was refused or failed). Punches are still pulled while Windows is signed in." };
	} finally {
		try {
			fs.unlinkSync(tmp);
		} catch {}
		installing = false;
		show(lastStatus);
	}
}

// ------------------------------------------------------------------ window / tray
function show(s) {
	if (s) lastStatus = { ...s, mode, serviceInstalled: mode === "service", canService: isWin };
	if (tray) tray.setToolTip(`Attendance Sync — ${lastStatus.state || ""}${lastStatus.message ? `: ${lastStatus.message}` : ""}`);
	win?.webContents.send("status", lastStatus);
}

function openWindow() {
	if (win) {
		win.show();
		win.focus();
		return;
	}
	win = new BrowserWindow({
		width: 560,
		height: 680,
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
	win.webContents.on("did-finish-load", () => show(lastStatus.state ? lastStatus : localCore().snapshot()));
}

const wrap = (method) => async (_e, args) => {
	try {
		return await call(method, args);
	} catch (e) {
		return { ok: false, message: e.message };
	}
};
ipcMain.handle("pair", async (_e, args) => {
	try {
		await call("pair", args);
		// Paired here (no service yet): move it to the service now.
		if (mode !== "service" && isWin) setTimeout(() => installService({ asked: true }), 1500);
		return { ok: true };
	} catch (e) {
		return { ok: false, message: e.message };
	}
});
for (const m of ["branches", "devices", "test-device", "save-device", "remove-device", "device-choices", "pull-range", "set-clock", "auto-clock"]) ipcMain.handle(m, wrap(m));
ipcMain.handle("sync", async () => {
	const s = await call("sync").catch(() => null);
	if (s) show(s);
	return s;
});
ipcMain.handle("install-service", () => installService({ asked: true }));

if (!app.requestSingleInstanceLock()) {
	boot("another copy is running: leaving");
	app.exit(0);
} else {
	app.on("second-instance", openWindow);
	app.whenReady().then(async () => {
		boot("ready");
		// Pulling starts first, whatever happens next (the service, if there, takes over).
		try {
			localCore().start(3000);
			boot("pulling here started");
		} catch (e) {
			boot(`pulling not started: ${e.stack || e}`);
		}
		app.setLoginItemSettings({ openAtLogin: true, args: ["--hidden"] });
		const icon = nativeImage.createFromPath(path.join(__dirname, "icon.ico"));
		tray = new Tray(icon);
		tray.setContextMenu(
			Menu.buildFromTemplate([
				{ label: "Open", click: openWindow },
				{ label: "Pull now", click: () => call("sync").then(show).catch(() => undefined) },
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
		const c = readLocalConfig();
		if (!process.argv.includes("--hidden") || !(c && c.token)) openWindow();
		boot("tray and window done");
		try {
			const { autoUpdater } = require("electron-updater");
			autoUpdater.autoDownload = true;
			autoUpdater.autoInstallOnAppQuit = true;
			autoUpdater.on("update-downloaded", () => autoUpdater.quitAndInstall(true, true));
			autoUpdater.checkForUpdates().catch(() => undefined);
			setInterval(() => autoUpdater.checkForUpdates().catch(() => undefined), 6 * 3600000);
		} catch {}
		const st = await Promise.race([checkMode(), new Promise((r) => setTimeout(() => r(null), 6000))]);
		boot(`service ${st ? "answering" : "not there"}`);
		// Paired before (an older version): install the service and move the pairing, once.
		if (!st && isWin && c && c.token) setTimeout(() => installService(), 8000);
		// The service shown live; and back to pulling here if it ever stops answering.
		setInterval(checkMode, 15000);
	});
	app.on("window-all-closed", (e) => e.preventDefault?.());
}
