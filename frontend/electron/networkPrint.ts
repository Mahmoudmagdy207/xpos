/**
 * Network (IP) thermal printing for the desktop app: render the ticket HTML off screen at the
 * printer's width, turn it into a 1-bit ESC/POS raster image (Arabic prints as drawn) and send it
 * to ip:port (usually 9100). Same behaviour as the Android app.
 */
import { BrowserWindow } from "electron";
import { inlineMedia, loadWithin } from "./media/mediaCache";
import net from "net";
import { escPosRaster } from "./escpos";

const FIT_CSS =
	"<style>@page{margin:0}html,body{width:100% !important;max-width:100% !important;" +
	"margin:0 !important;padding:0 !important;background:#fff !important}</style>";

function sendRaw(ip: string, port: number, payload: Buffer): Promise<void> {
	return new Promise((resolve, reject) => {
		const socket = net.createConnection({ host: ip, port, timeout: 5000 });
		socket.on("timeout", () => socket.destroy(new Error(`printer ${ip}:${port} did not answer`)));
		socket.on("error", reject);
		socket.on("connect", () => {
			socket.setTimeout(15000);
			socket.end(payload, () => resolve());
		});
	});
}

export async function printHtmlToNetwork(
	html: string,
	ip: string,
	port: number,
	widthDots: number,
): Promise<{ success: boolean; error?: string }> {
	const cssWidth = widthDots <= 384 ? 210 : 300;
	const zoom = widthDots / cssWidth;
	const win = new BrowserWindow({
		show: false,
		width: widthDots,
		height: 800,
		useContentSize: true,
		webPreferences: { offscreen: true, zoomFactor: zoom, nodeIntegration: false, contextIsolation: true },
	});
	try {
		const page = /<\/head>/i.test(html) ? html.replace(/<\/head>/i, `${FIT_CSS}</head>`) : FIT_CSS + html;
		await loadWithin(win, `data:text/html;charset=utf-8,${encodeURIComponent(await inlineMedia(page))}`);
		await new Promise((r) => setTimeout(r, 400));
		const cssHeight: number = await win.webContents.executeJavaScript(
			"Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)",
		);
		const height = Math.min(16000, Math.max(50, Math.ceil(cssHeight * zoom)));
		win.setContentSize(widthDots, height);
		await new Promise((r) => setTimeout(r, 400));
		let image = await win.webContents.capturePage({ x: 0, y: 0, width: widthDots, height });
		// On high-DPI screens the capture is larger than asked: bring it back to the printer's dots.
		if (image.getSize().width !== widthDots) image = image.resize({ width: widthDots, quality: "best" });
		const size = image.getSize();
		const bitmap = image.toBitmap();
		await sendRaw(ip, port || 9100, escPosRaster(bitmap, size.width, size.height));
		return { success: true };
	} catch (err) {
		return { success: false, error: err instanceof Error ? err.message : String(err) };
	} finally {
		win.destroy();
	}
}
