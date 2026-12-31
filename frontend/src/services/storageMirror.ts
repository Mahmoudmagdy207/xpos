/**
 * Desktop only — phase 1 of keeping everything in the local database. Every value written to the
 * browser storage is also written to the database (`kv_store`), shortly after (grouped every half
 * second). The screens still read the browser storage as before. On start, a value missing there
 * comes back from the database (the browser storage was cleared or damaged). Every 10 minutes
 * the two are compared and any difference is written to the till's log and fixed.
 */

type Op = { k: string; v: string | null; t: number };
type KvApi = { all: () => Promise<Record<string, string>>; write: (ops: Op[]) => Promise<void> };

function kv(): KvApi | null {
	const api = (window as unknown as { electronAPI?: { kv?: Partial<KvApi> } }).electronAPI;
	return api?.kv?.all && api.kv.write ? (api.kv as KvApi) : null;
}

function note(text: string): void {
	try {
		void (window as unknown as { electronAPI?: { db?: { logWarning?: (m: string) => Promise<void> } } }).electronAPI?.db
			?.logWarning?.(`[storage mirror] ${text}`)
			?.catch?.(() => undefined);
	} catch {
		/* no log */
	}
}

const proto = Storage.prototype;
const origSet = proto.setItem;
const origRemove = proto.removeItem;
const origClear = proto.clear;

const waiting = new Map<string, Op>();
let timer: ReturnType<typeof setTimeout> | null = null;

function queue(k: string, v: string | null): void {
	waiting.set(k, { k, v, t: Date.now() });
	if (!timer) timer = setTimeout(flush, 500);
}

async function flush(): Promise<void> {
	timer = null;
	const api = kv();
	if (!api || !waiting.size) return;
	const ops = [...waiting.values()];
	waiting.clear();
	try {
		await api.write(ops);
	} catch {
		// The main process keeps a journal when the database is away; only an IPC failure lands here.
		for (const op of ops) if (!waiting.has(op.k)) waiting.set(op.k, op);
		if (!timer) timer = setTimeout(flush, 5000);
	}
}

let started = false;

/** Before the screens start: restore missing values, then mirror every change from now on. */
export async function startStorageMirror(): Promise<void> {
	const api = kv();
	if (started || !api) return;
	started = true;
	let saved: Record<string, string> = {};
	try {
		saved = (await api.all()) || {};
	} catch {
		saved = {};
	}
	const ls = window.localStorage;
	let restored = 0;
	for (const [k, v] of Object.entries(saved)) {
		if (ls.getItem(k) === null && typeof v === "string") {
			origSet.call(ls, k, v);
			restored++;
		}
	}
	if (restored) note(`restored ${restored} value(s) from the database`);

	proto.setItem = function (this: Storage, key: string, value: string) {
		origSet.call(this, key, value);
		if (this === window.localStorage) queue(String(key), String(value));
	};
	proto.removeItem = function (this: Storage, key: string) {
		origRemove.call(this, key);
		if (this === window.localStorage) queue(String(key), null);
	};
	proto.clear = function (this: Storage) {
		const keys = this === window.localStorage ? Object.keys(this) : [];
		origClear.call(this);
		for (const k of keys) queue(k, null);
	};

	// Everything now in the browser storage goes to the database once (first run after the update).
	compare(saved);
	setInterval(() => void kv()?.all().then(compare).catch(() => undefined), 10 * 60_000);
	window.addEventListener("beforeunload", () => void flush());
}

/** The database copy against the browser storage: what differs is written again (and logged). */
function compare(saved: Record<string, string>): void {
	const ls = window.localStorage;
	let diff = 0;
	for (const k of Object.keys(ls)) {
		const v = ls.getItem(k);
		if (v !== null && saved[k] !== v && !waiting.has(k)) {
			queue(k, v);
			diff++;
		}
	}
	for (const k of Object.keys(saved)) {
		if (ls.getItem(k) === null && !waiting.has(k)) {
			queue(k, null);
			diff++;
		}
	}
	if (diff) note(`${diff} value(s) differed from the database: written again`);
}
