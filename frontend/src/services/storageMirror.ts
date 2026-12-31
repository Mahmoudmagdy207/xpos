/**
 * Desktop only — phase 2 of keeping everything in the local database: the database is the
 * reference. On start its values replace the browser storage's (except a value changed here and
 * not yet confirmed in the database: that one goes to the database). Phase 1 description: Every value written to the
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
let dbOnly = false;

/** Keys changed here and not yet confirmed written to the database (kept across restarts). */
const DIRTY = "__xpos_mirror_dirty";
let dirtyCache: Set<string> | null = null;
function dirty(): Set<string> {
	if (dirtyCache) return dirtyCache;
	try {
		dirtyCache = new Set(JSON.parse(window.localStorage.getItem(DIRTY) || "[]") as string[]);
	} catch {
		dirtyCache = new Set();
	}
	return dirtyCache;
}
function saveDirty(set: Set<string>): void {
	dirtyCache = set;
	try {
		origSet.call(window.localStorage, DIRTY, JSON.stringify([...set]));
	} catch {
		/* full */
	}
}
let timer: ReturnType<typeof setTimeout> | null = null;

function queue(k: string, v: string | null): void {
	if (k === DIRTY) return;
	waiting.set(k, { k, v, t: Date.now() });
	if (!timer) timer = setTimeout(flush, 500);
	if (dbOnly) return; // phase 3: the main process journal keeps unsent changes
	const d = dirty();
	if (!d.has(k)) {
		d.add(k);
		saveDirty(d);
	}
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
		if (!dbOnly) {
			const d = dirty();
			for (const op of ops) if (!waiting.has(op.k)) d.delete(op.k);
			saveDirty(d);
		}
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
	const pending = dirty();
	let restored = 0;
	// The database is the reference: its values replace the browser storage's, except values
	// changed here that the database has not confirmed yet (those go to the database below).
	for (const [k, v] of Object.entries(saved)) {
		if (k === DIRTY || pending.has(k) || typeof v !== "string") continue;
		if (ls.getItem(k) !== v) {
			origSet.call(ls, k, v);
			restored++;
		}
	}
	if (restored) note(`${restored} value(s) taken from the database`);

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
		if (k === DIRTY) continue;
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


// ------------------------------------------------------------------ phase 3: the database only

/** True once the browser storage is replaced by the database-backed one. */
export function storageIsDatabaseOnly(): boolean {
	return dbOnly;
}

/**
 * Phase 3: `localStorage` itself becomes a store held in memory and kept in the local database
 * (an encrypted copy file is used when the database is away). Nothing is written to the browser
 * storage any more; what it still held is moved to the database once, then it is emptied. If this
 * cannot start, phase 2 (mirror) runs instead, so the cashier is never stopped.
 */
export async function startDatabaseStorage(): Promise<boolean> {
	const api = (window as unknown as { electronAPI?: { kv?: Partial<KvApi> & { allSource?: () => Promise<{ values: Record<string, string>; source: "db" | "cache" }> } } }).electronAPI?.kv;
	if (started || !api?.allSource || !api.write) return false;
	const res = await api.allSource().catch(() => null);
	if (!res) return false;
	const legacy = window.localStorage;
	const map = new Map<string, string>(Object.entries(res.values || {}).filter(([, v]) => typeof v === "string"));
	// What only the browser storage has (or changed there and not confirmed) moves to the database.
	const pending = dirty();
	const moving: Op[] = [];
	for (const k of Object.keys(legacy)) {
		if (k === DIRTY) continue;
		const v = legacy.getItem(k);
		if (v === null) continue;
		if (pending.has(k) || !map.has(k)) {
			map.set(k, v);
			moving.push({ k, v, t: Date.now() });
		}
	}
	if (moving.length) await api.write(moving);

	const store = {
		getItem(k: string): string | null {
			const v = map.get(String(k));
			return v === undefined ? null : v;
		},
		setItem(k: string, v: string): void {
			const key = String(k);
			const value = String(v);
			map.set(key, value);
			queue(key, value);
		},
		removeItem(k: string): void {
			const key = String(k);
			if (map.delete(key)) queue(key, null);
		},
		clear(): void {
			for (const k of map.keys()) queue(k, null);
			map.clear();
		},
		key(i: number): string | null {
			return [...map.keys()][i] ?? null;
		},
		get length(): number {
			return map.size;
		},
	};
	const proxy = new Proxy(store, {
		get(t, p) {
			if (typeof p === "string" && !(p in t)) return map.get(p);
			return Reflect.get(t, p);
		},
		set(t, p, v) {
			if (typeof p === "string" && !(p in t)) {
				store.setItem(p, v);
				return true;
			}
			return Reflect.set(t, p, v);
		},
		has(t, p) {
			return p in t || (typeof p === "string" && map.has(p));
		},
		deleteProperty(_t, p) {
			store.removeItem(String(p));
			return true;
		},
		ownKeys() {
			return [...map.keys()];
		},
		getOwnPropertyDescriptor(_t, p) {
			if (typeof p === "string" && map.has(p)) return { value: map.get(p), enumerable: true, configurable: true, writable: true };
			return undefined;
		},
	}) as unknown as Storage;
	try {
		Object.defineProperty(window, "localStorage", { configurable: true, get: () => proxy });
	} catch {
		return false;
	}
	if (window.localStorage !== proxy) return false;
	started = true;
	dbOnly = true;
	// The browser storage is emptied once its values are safely in the database (or the journal).
	if (res.source === "db") {
		try {
			Storage.prototype.clear.call(legacy);
		} catch {
			/* nothing */
		}
	}
	note(`database only (${map.size} values, from ${res.source}${moving.length ? `, ${moving.length} moved` : ""})`);
	window.addEventListener("beforeunload", () => void flush());
	return true;
}
