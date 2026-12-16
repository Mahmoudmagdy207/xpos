/**
 * A stable fingerprint of this computer, sent with every server call so the owner can approve
 * or block this till from the web (POS Device list). Built from the Windows machine GUID, the
 * network cards and the computer name, hashed so nothing readable leaves the machine.
 */
import { createHash } from "node:crypto";
import { execSync } from "node:child_process";
import os from "node:os";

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

export function machineId(): string {
	if (cached) return cached;
	const parts = [windowsMachineGuid(), os.hostname(), macAddresses()];
	cached = createHash("sha256").update(parts.join("|")).digest("hex");
	return cached;
}

export function machineName(): string {
	return `${os.hostname()} (${os.platform()})`;
}
