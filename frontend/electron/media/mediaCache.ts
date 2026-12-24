/**
 * Pictures kept on this computer: item and category pictures and the receipt logo.
 *
 * The page asks for xposmedia://m/files/burger.jpg instead of the server's address. The first time,
 * the picture is fetched from the server and saved; after that it comes from the disk, so the
 * menu keeps its pictures (and the receipt its logo) when the internet is down.
 */
import fs from "fs";
import path from "path";
import crypto from "crypto";
import { app, ipcMain, net, protocol } from "electron";
import { getMeta } from "../database/dbService";
import { createLogger } from "../logger";

const log = createLogger("Media");
export const MEDIA_SCHEME = "xposmedia";

const TYPES: Record<string, string> = {
	".jpg": "image/jpeg",
	".jpeg": "image/jpeg",
	".png": "image/png",
	".webp": "image/webp",
	".gif": "image/gif",
	".svg": "image/svg+xml",
	".avif": "image/avif",
	".ico": "image/x-icon",
};

/** Must run before the app is ready. */
export function registerMediaScheme(): void {
	protocol.registerSchemesAsPrivileged([
		{ scheme: MEDIA_SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true } },
	]);
}

function dir(): string {
	const d = path.join(app.getPath("userData"), "media");
	fs.mkdirSync(d, { recursive: true });
	return d;
}

function fileFor(sitePath: string): string {
	const ext = path.extname(sitePath.split("?")[0]).toLowerCase().slice(0, 6);
	return path.join(dir(), crypto.createHash("sha1").update(sitePath).digest("hex") + (TYPES[ext] ? ext : ""));
}

function typeOf(file: string): string {
	return TYPES[path.extname(file).toLowerCase()] || "application/octet-stream";
}

async function serverUrl(): Promise<string> {
	return ((await getMeta("server_url")) || process.env.XPOS_SERVER_URL || "").replace(/\/$/, "");
}

const inFlight = new Map<string, Promise<boolean>>();

/** Fetch a picture from the server into the cache (once at a time per picture). */
function download(sitePath: string): Promise<boolean> {
	const running = inFlight.get(sitePath);
	if (running) return running;
	const job = (async () => {
		const base = await serverUrl();
		if (!base || !sitePath.startsWith("/")) return false;
		const abort = new AbortController();
		const timer = setTimeout(() => abort.abort(), 6000);
		try {
			const res = await net.fetch(base + encodeURI(decodeURI(sitePath)), { signal: abort.signal });
			if (!res.ok) return false;
			const type = res.headers.get("content-type") || "";
			if (!type.startsWith("image/")) return false;
			const data = Buffer.from(await res.arrayBuffer());
			const file = fileFor(sitePath);
			fs.writeFileSync(file + ".part", data);
			fs.renameSync(file + ".part", file);
			return true;
		} catch {
			return false; // offline or no answer: next time
		} finally {
			clearTimeout(timer);
			inFlight.delete(sitePath);
		}
	})();
	inFlight.set(sitePath, job);
	return job;
}

/**
 * For printing: pictures of this computer's cache put inside the page itself (data: URLs), so a
 * receipt never waits on the picture store; a picture not kept yet (and not fetched in a few
 * seconds) is just left out.
 */
export async function inlineMedia(html: string): Promise<string> {
	if (!html || !html.includes(`${MEDIA_SCHEME}://`)) return html;
	const urls = [...new Set(html.match(new RegExp(`${MEDIA_SCHEME}://m(/[^"')\\s<>]+)`, "g")) || [])];
	for (const url of urls) {
		const sitePath = decodeURIComponent(url.slice(`${MEDIA_SCHEME}://m`.length));
		const file = fileFor(sitePath);
		if (!fs.existsSync(file)) await download(sitePath);
		const data = fs.existsSync(file) ? `data:${typeOf(file)};base64,${fs.readFileSync(file).toString("base64")}` : "";
		html = html.split(url).join(data);
	}
	return html;
}

/** Load a page, but never wait more than a few seconds for it (printing must not hang). */
export async function loadWithin(win: Electron.BrowserWindow, url: string, ms = 10000): Promise<void> {
	await Promise.race([win.loadURL(url).catch(() => undefined), new Promise((r) => setTimeout(r, ms))]);
}

export function initMediaCache(): void {
	protocol.handle(MEDIA_SCHEME, async (request) => {
		const url = new URL(request.url);
		const sitePath = decodeURIComponent(url.pathname) + (url.search || "");
		const file = fileFor(sitePath);
		if (!fs.existsSync(file)) await download(sitePath);
		if (!fs.existsSync(file)) return new Response("", { status: 404 });
		return new Response(fs.readFileSync(file), {
			headers: { "Content-Type": typeOf(file), "Cache-Control": "max-age=86400" },
		});
	});

	// Keep every picture of the menu on the disk ahead of time (in the background, a few at a time).
	ipcMain.handle("media:prefetch", async (_e, paths: string[]) => {
		const missing = [...new Set((paths || []).filter((p) => typeof p === "string" && p.startsWith("/")))].filter(
			(p) => !fs.existsSync(fileFor(p)),
		);
		let done = 0;
		const workers = Array.from({ length: 3 }, async () => {
			while (missing.length) {
				const p = missing.shift()!;
				if (await download(p)) done++;
			}
		});
		await Promise.all(workers);
		if (done) log.info(`Saved ${done} pictures on this computer`);
		return done;
	});
}
