// Hikvision access-control / attendance terminals over ISAPI (HTTP + digest sign-in), on the LAN.
"use strict";

const crypto = require("crypto");

const md5 = (s) => crypto.createHash("md5").update(s).digest("hex");
const sha256 = (s) => crypto.createHash("sha256").update(s).digest("hex");

class Hikvision {
	constructor({ ip, port, username, password }) {
		this.base = `http://${ip}${port && Number(port) !== 80 ? `:${port}` : ""}`;
		this.user = username || "admin";
		this.pass = password || "";
		this.digest = null; // {realm, nonce, qop, opaque, algorithm}
		this.nc = 0;
	}

	authHeader(method, uri) {
		const d = this.digest;
		this.nc += 1;
		const nc = this.nc.toString(16).padStart(8, "0");
		const cnonce = crypto.randomBytes(8).toString("hex");
		const H = /sha-?256/i.test(d.algorithm || "") ? sha256 : md5;
		let ha1 = H(`${this.user}:${d.realm}:${this.pass}`);
		if (/-sess$/i.test(d.algorithm || "")) ha1 = H(`${ha1}:${d.nonce}:${cnonce}`);
		const ha2 = H(`${method}:${uri}`);
		const qop = d.qop ? d.qop.split(",")[0].trim() : "";
		const response = qop ? H(`${ha1}:${d.nonce}:${nc}:${cnonce}:${qop}:${ha2}`) : H(`${ha1}:${d.nonce}:${ha2}`);
		let h = `Digest username="${this.user}", realm="${d.realm}", nonce="${d.nonce}", uri="${uri}", response="${response}"`;
		if (d.opaque) h += `, opaque="${d.opaque}"`;
		if (qop) h += `, qop=${qop}, nc=${nc}, cnonce="${cnonce}"`;
		if (d.algorithm) h += `, algorithm=${d.algorithm}`;
		return h;
	}

	/** The first digest challenge (a device may offer several, e.g. MD5 and SHA-256). */
	parseChallenge(header) {
		if (!header || !/Digest/i.test(header)) return null;
		const first = header.split(/,\s*(?=Digest\s)/i)[0].replace(/^.*?Digest\s+/i, "");
		const out = {};
		for (const m of first.matchAll(/(\w+)=("([^"]*)"|([^,\s]*))/g)) out[m[1].toLowerCase()] = m[3] ?? m[4];
		return out;
	}

	/**
	 * Every request asks the device for a fresh sign-in challenge first, then signs in once. Re-using
	 * an old challenge makes some devices answer "unauthorized" first, and they count those as wrong
	 * passwords: enough of them and the device locks this computer out for a while.
	 */
	async request(method, path, body, type = "application/json") {
		const url = this.base + path;
		const send = (auth) =>
			fetch(url, {
				method,
				headers: { ...(body ? { "Content-Type": type } : {}), ...(auth ? { Authorization: auth } : {}) },
				body: body ? (typeof body === "string" ? body : JSON.stringify(body)) : undefined,
				signal: AbortSignal.timeout(20000),
			});
		let res = await send(null);
		if (res.status === 401) {
			const ch = this.parseChallenge(res.headers.get("www-authenticate"));
			await res.text().catch(() => "");
			if (!ch) throw new Error("The device refused the sign-in (no digest challenge).");
			this.digest = ch;
			this.nc = 0;
			res = await send(this.authHeader(method, path));
			if (res.status === 401) {
				const text = await res.text().catch(() => "");
				const err = new Error("Wrong device user or password.");
				err.auth = true;
				const unlock = Number((text.match(/<unlockTime>(\d+)</) || text.match(/"unlockTime"\s*:\s*(\d+)/) || [])[1] || 0);
				if (/lock/i.test(text) || unlock) {
					err.locked = true;
					err.unlockSeconds = unlock;
					err.message = `The device locked this computer out after wrong sign-ins${unlock ? ` (${Math.ceil(unlock / 60)} min left)` : ""}.`;
				}
				throw err;
			}
		}
		const text = await res.text();
		if (!res.ok) {
			let msg = text.slice(0, 300);
			try {
				const j = JSON.parse(text);
				msg = `${j.statusString || ""} ${j.subStatusCode || ""} ${j.errorMsg || ""}`.trim();
			} catch {
				const m = text.match(/<subStatusCode>([^<]+)</);
				if (m) msg = m[1];
			}
			const err = new Error(`HTTP ${res.status} ${path}: ${msg}`);
			err.status = res.status;
			err.body = text;
			throw err;
		}
		return text;
	}

	async info() {
		const xml = await this.request("GET", "/ISAPI/System/deviceInfo");
		const tag = (t) => (xml.match(new RegExp(`<${t}>([^<]*)</${t}>`)) || [])[1] || "";
		return { serial: tag("serialNumber"), model: tag("model"), name: tag("deviceName") };
	}

	/** Seconds the device clock is ahead (+) or behind (-) the right time (now = ms, the server's). */
	async clockDrift(now = Date.now()) {
		try {
			const xml = await this.request("GET", "/ISAPI/System/time");
			const t = (xml.match(/<localTime>([^<]+)</) || [])[1];
			if (!t) return 0;
			return Math.round((Date.parse(t) - now) / 1000);
		} catch {
			return 0;
		}
	}

	/**
	 * Set the device clock to the given moment (ms), in the device's own time zone. Reads the
	 * device's time settings and sends them back with the new time (manual mode), so the zone and
	 * the rest stay as they were.
	 */
	async setClock(ms) {
		const xml = await this.request("GET", "/ISAPI/System/time");
		const cur = (xml.match(/<localTime>([^<]+)</) || [])[1] || "";
		const m = cur.match(/([+-])(\d{2}):?(\d{2})$/);
		const offMin = m ? (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3])) : -new Date(ms).getTimezoneOffset();
		const local = new Date(ms + offMin * 60000);
		const pad = (n) => String(Math.abs(n)).padStart(2, "0");
		const stamp =
			`${local.getUTCFullYear()}-${pad(local.getUTCMonth() + 1)}-${pad(local.getUTCDate())}T${pad(local.getUTCHours())}:${pad(local.getUTCMinutes())}:${pad(local.getUTCSeconds())}` +
			`${offMin >= 0 ? "+" : "-"}${pad(Math.floor(Math.abs(offMin) / 60))}:${pad(Math.abs(offMin) % 60)}`;
		let body = xml;
		body = /<timeMode>[^<]*<\/timeMode>/.test(body) ? body.replace(/<timeMode>[^<]*<\/timeMode>/, "<timeMode>manual</timeMode>") : body.replace(/<Time([^>]*)>/, "<Time$1><timeMode>manual</timeMode>");
		body = /<localTime>[^<]*<\/localTime>/.test(body) ? body.replace(/<localTime>[^<]*<\/localTime>/, `<localTime>${stamp}</localTime>`) : body.replace(/<\/Time>/, `<localTime>${stamp}</localTime></Time>`);
		await this.request("PUT", "/ISAPI/System/time", body, "application/xml");
		return stamp;
	}

	/** Everyone on the device: [{code, name}]. */
	async people() {
		const out = [];
		let pos = 0;
		for (let guard = 0; guard < 500; guard++) {
			const text = await this.request("POST", "/ISAPI/AccessControl/UserInfo/Search?format=json", {
				UserInfoSearchCond: { searchID: "xpos-people", searchResultPosition: pos, maxResults: 30 },
			});
			const r = JSON.parse(text).UserInfoSearch || {};
			for (const u of r.UserInfo || []) out.push({ code: String(u.employeeNo), name: u.name || "" });
			const got = Number(r.numOfMatches || (r.UserInfo || []).length || 0);
			pos += got;
			if (r.responseStatusStrg !== "MORE" || !got) break;
		}
		return out;
	}

	/** Punches between two times (Date): [{code, name, time, status, serial}]. */
	async punches(from, to) {
		const out = [];
		const search = async (cond) => {
			let pos = 0;
			for (let guard = 0; guard < 5000; guard++) {
				const text = await this.request("POST", "/ISAPI/AccessControl/AcsEvent?format=json", {
					AcsEventCond: { searchID: "xpos-punches", searchResultPosition: pos, maxResults: 30, ...cond, startTime: iso(from), endTime: iso(to) },
				});
				await new Promise((r) => setTimeout(r, 150)); // gentle on the device
				const r = JSON.parse(text).AcsEvent || {};
				const list = r.InfoList || [];
				for (const e of list) {
					const code = e.employeeNoString || (e.employeeNo != null ? String(e.employeeNo) : "");
					if (code) out.push({ code, name: e.name || "", time: e.time, status: e.attendanceStatus || "", serial: e.serialNo });
				}
				pos += Number(r.numOfMatches || list.length || 0);
				if (r.responseStatusStrg !== "MORE" || !list.length) break;
			}
		};
		try {
			await search({ major: 5, minor: 0 });
		} catch (e) {
			if (e.status !== 400) throw e;
			await search({ major: 0, minor: 0 }); // some firmware wants it this way
		}
		return out;
	}
}

/** 2026-12-25T17:00:00+02:00 (this computer's zone, as the devices expect). */
function iso(d) {
	const pad = (n) => String(Math.abs(n)).padStart(2, "0");
	const off = -d.getTimezoneOffset();
	return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}${off >= 0 ? "+" : "-"}${pad(Math.floor(Math.abs(off) / 60))}:${pad(Math.abs(off) % 60)}`;
}

module.exports = { Hikvision, iso };
