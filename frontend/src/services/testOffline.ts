/**
 * Test mode without internet (owner only, temporary — to be removed before launch).
 *
 * The cashier behaves exactly as if the internet were down (sales kept on the computer, no sync,
 * everything read from the computer) while the computer itself stays online, so the shop network
 * printers / screens and remote help keep working. Off at every start of the program.
 */
import { ref } from "vue";

export const testOffline = ref(false);

let installed = false;
const realOnline = (() => {
	const desc = typeof Navigator !== "undefined" ? Object.getOwnPropertyDescriptor(Navigator.prototype, "onLine") : undefined;
	return () => (desc?.get ? Boolean(desc.get.call(navigator)) : true);
})();

function install(): void {
	if (installed || typeof navigator === "undefined") return;
	installed = true;
	try {
		Object.defineProperty(navigator, "onLine", { configurable: true, get: () => !testOffline.value && realOnline() });
	} catch {
		/* the browser refused: the test mode only stops the sync */
	}
	// While testing, the real network coming and going must not switch the till back online.
	window.addEventListener(
		"online",
		(e) => {
			if (testOffline.value && !(e as Event & { xposTest?: boolean }).xposTest) e.stopImmediatePropagation();
		},
		true,
	);
}

function announce(on: boolean): void {
	const ev = new Event(on ? "offline" : "online") as Event & { xposTest?: boolean };
	ev.xposTest = true;
	window.dispatchEvent(ev);
}

type Api = { get: () => Promise<boolean>; set: (on: boolean) => Promise<boolean>; onChange: (cb: (on: boolean) => void) => () => void };
const api = (): Api | undefined => (window as unknown as { electronAPI?: { testOffline?: Api } }).electronAPI?.testOffline;

export async function initTestOffline(): Promise<void> {
	const a = api();
	if (!a) return;
	install();
	testOffline.value = !!(await a.get().catch(() => false));
	// Still on after a sign-in / reload: the till starts offline too (not only after a switch).
	if (testOffline.value) announce(true);
	a.onChange((on) => {
		if (on === testOffline.value) return;
		testOffline.value = on;
		announce(on);
	});
}

export async function setTestOffline(on: boolean): Promise<void> {
	const a = api();
	if (!a) return;
	install();
	testOffline.value = await a.set(on);
	announce(testOffline.value);
}

// ---- Test mode without printing (owner, temporary): papers are recorded instead of printed.
export const testNoPrint = ref(false);
export const testPrintCount = ref(0);
type PrintApi = {
	get: () => Promise<{ on: boolean; count: number }>;
	set: (on: boolean) => Promise<boolean>;
	log: () => Promise<{ at: string; kind: string; target: string; text: string; file?: string }[]>;
	folder?: () => Promise<string>;
	open?: (file: string) => Promise<string>;
	clear: () => Promise<void>;
	onChange: (cb: (s: { on: boolean; count: number }) => void) => () => void;
};
const printApi = (): PrintApi | undefined => (window as unknown as { electronAPI?: { testPrint?: PrintApi } }).electronAPI?.testPrint;

export async function initTestPrint(): Promise<void> {
	const a = printApi();
	if (!a) return;
	const s = await a.get().catch(() => ({ on: false, count: 0 }));
	testNoPrint.value = !!s.on;
	testPrintCount.value = s.count || 0;
	a.onChange((x) => {
		testNoPrint.value = !!x?.on;
		testPrintCount.value = x?.count || 0;
	});
}

export async function setTestNoPrint(on: boolean): Promise<void> {
	const a = printApi();
	if (a) testNoPrint.value = await a.set(on);
}

export async function testPrintLog() {
	return (await printApi()?.log().catch(() => [])) || [];
}

/** The folder of the test papers (PDFs), or one of them. */
export async function openTestPapers(file?: string): Promise<void> {
	const a = printApi();
	if (file) await a?.open?.(file).catch(() => undefined);
	else await a?.folder?.().catch(() => undefined);
}

export async function clearTestPrintLog(): Promise<void> {
	await printApi()?.clear().catch(() => undefined);
}
