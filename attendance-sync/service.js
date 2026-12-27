// Attendance Sync as a Windows service: starts with the computer (nobody needs to sign in), pulls
// the punches and sends them. The window app talks to it on this computer only (127.0.0.1).
// Runs from C:\ProgramData\AttendanceSync\runtime (its own copy, so updating the app never finds
// its files busy); a newer copy from the updated app is taken over by itself.
"use strict";

const fs = require("fs");
const http = require("http");
const path = require("path");
const { createCore } = require("./core");
const dpapi = require("./dpapi");

const ROOT = process.env.ATTENDANCE_SYNC_HOME || path.join(process.env.ProgramData || "C:\\ProgramData", "AttendanceSync");
const HERE = __dirname;
const PORT = 47391;
const read = (p, d = "") => {
	try {
		return fs.readFileSync(p, "utf8").trim();
	} catch {
		return d;
	}
};
const VERSION = read(path.join(HERE, "version.txt"), "0");
const KEY = read(path.join(ROOT, "key.txt"));

const core = createCore({ dataDir: path.join(ROOT, "data"), version: VERSION, seal: dpapi.seal, open: dpapi.open });

// ------------------------------------------------------------ the window app's questions
const server = http.createServer((req, res) => {
	const done = (code, body) => {
		res.writeHead(code, { "Content-Type": "application/json" });
		res.end(JSON.stringify(body ?? null));
	};
	if (!KEY || req.headers["x-key"] !== KEY) return done(403, { message: "forbidden" });
	if (req.method === "GET" && req.url === "/status") return done(200, { ...core.snapshot(), mode: "service" });
	if (req.method !== "POST" || req.url !== "/rpc") return done(404, {});
	let raw = "";
	req.on("data", (c) => {
		raw += c;
		if (raw.length > 1e6) req.destroy();
	});
	req.on("end", async () => {
		try {
			const { method, args } = JSON.parse(raw || "{}");
			const fn = core.actions[method];
			if (!fn) return done(404, { message: "unknown" });
			done(200, await fn(args));
		} catch (e) {
			done(500, { message: e.message });
		}
	});
});
server.listen(PORT, "127.0.0.1", () => core.log("service listening", VERSION));
server.on("error", (e) => core.log("service port", e.message));

// ------------------------------------------------------------ taking over a newer copy
// The app (updated by itself) keeps the newest service files in its folder; the service copies
// them here and restarts (Windows starts it again at once).
const FILES = ["service.js", "core.js", "hikvision.js", "dpapi.js", "version.txt"];
function takeNewer() {
	const from = process.env.ATTENDANCE_SYNC_APP || read(path.join(ROOT, "app-dir.txt"));
	if (!from) return;
	const theirs = read(path.join(from, "version.txt"));
	if (!theirs || theirs === VERSION || Number(theirs) < Number(VERSION)) return;
	try {
		for (const f of FILES) fs.copyFileSync(path.join(from, f), path.join(HERE, `${f}.new`));
		for (const f of FILES) fs.renameSync(path.join(HERE, `${f}.new`), path.join(HERE, f));
		core.log("service updated", VERSION, "→", theirs);
		process.exit(3);
	} catch (e) {
		core.log("service update failed:", e.message);
	}
}
setInterval(takeNewer, 10 * 60000);
setTimeout(takeNewer, 60000);

core.start(3000);
process.on("uncaughtException", (e) => core.log("ERROR uncaught", e.stack || e.message));
process.on("unhandledRejection", (e) => core.log("ERROR unhandled", (e && e.stack) || String(e)));
