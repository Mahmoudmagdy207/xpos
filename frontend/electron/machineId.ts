/**
 * A stable fingerprint of this computer, sent with every server call so the owner can approve
 * or block this till from the web (POS Device list). Built from the Windows machine GUID, the
 * network cards and the computer name, hashed so nothing readable leaves the machine.
 */
import { createHash } from "node:crypto";
import { execSync } from "node:child_process";
import os from "node:os";
import fs from "node:fs";
import path from "node:path";
import { app } from "electron";

let cached: string | null = null;

function windowsMachineGuid(): string {
	if (process.platform !== "win32") return "";
	try {
		const out = execSync('reg query "HKLM\\SOFTWARE\\Microsoft\\Cryptography" /v MachineGuid', {
			encoding: "utf8",
			windowsHide: true,
			timeout: 5000,
		});
		return /MachineGuid\s+REG_SZ\s+([\w-]+)/i.exec(out)?.[1] || "";
	} catch {
		return "";
	}
}

function macAddresses(): string {
	return Object.values(os.networkInterfaces())
		.flat()
		.filter((n) => n && !n.internal && n.mac && n.mac !== "00:00:00:00:00:00")
		.map((n) => n!.mac)
		.sort()
		.filter((m, i, a) => a.indexOf(m) === i)
		.join(",");
}

/**
 * Worked out once and then kept in the app's data folder: the network cards in the hash change
 * when Wi-Fi is off at start-up or a USB/VPN adapter appears, and a new id made the server treat
 * the same computer as a new, unapproved one ("XPosDeviceNotApproved").
 */
function idFile(): string {
	try {
		return path.join(app.getPath("userData"), "device-id");
	} catch {
		return "";
	}
}

export function machineId(): string {
	if (cached) return cached;
	const file = idFile();
	try {
		const saved = file && fs.existsSync(file) ? fs.readFileSync(file, "utf8").trim() : "";
		if (/^[a-f0-9]{64}$/.test(saved)) {
			cached = saved;
			return cached;
		}
	} catch {
		/* unreadable: work it out again */
	}
	const parts = [windowsMachineGuid(), os.hostname(), macAddresses()];
	cached = createHash("sha256").update(parts.join("|")).digest("hex");
	try {
		if (file) fs.writeFileSync(file, cached, "utf8");
	} catch {
		/* read-only profile: still works, just not kept */
	}
	return cached;
}

export function machineName(): string {
	return `${os.hostname()} (${os.platform()})`;
}
