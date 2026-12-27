// Encryption tied to this computer (Windows DPAPI, machine scope): the service reads it while
// nobody is signed in, and the secrets never leave this computer. "m1:" marks such a value.
"use strict";

const path = require("path");
const { execFile, execFileSync } = require("child_process");

const PS = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
const HEAD = "Add-Type -AssemblyName System.Security; $t=[Console]::In.ReadToEnd().Trim();";
const PROTECT = `${HEAD} $b=[Convert]::FromBase64String($t); [Console]::Out.Write([Convert]::ToBase64String([Security.Cryptography.ProtectedData]::Protect($b,$null,'LocalMachine')))`;
const UNPROTECT = `${HEAD} $b=[Security.Cryptography.ProtectedData]::Unprotect([Convert]::FromBase64String($t),$null,'LocalMachine'); [Console]::Out.Write([Convert]::ToBase64String($b))`;

// The text goes in on stdin (never on a command line other programs can see).
const run = (script, input) => execFileSync(PS, ["-NoProfile", "-NonInteractive", "-Command", script], { input, encoding: "utf8", windowsHide: true, timeout: 30000 }).trim();

const cache = new Map();

// Sealing never blocks (the window stays responsive while PowerShell starts).
function seal(text) {
	return new Promise((resolve, reject) => {
		const child = execFile(PS, ["-NoProfile", "-NonInteractive", "-Command", PROTECT], { encoding: "utf8", windowsHide: true, timeout: 60000 }, (err, out) =>
			err ? reject(err) : resolve("m1:" + String(out).trim()),
		);
		child.stdin.end(Buffer.from(String(text), "utf8").toString("base64"));
	});
}

function open(value) {
	if (!value || !String(value).startsWith("m1:")) return "";
	if (cache.has(value)) return cache.get(value);
	try {
		const out = Buffer.from(run(UNPROTECT, String(value).slice(3)), "base64").toString("utf8");
		cache.set(value, out);
		return out;
	} catch {
		return "";
	}
}

module.exports = { seal, open };
