/**
 * Phase 1 of keeping everything in the local database: every value the screens keep in the
 * browser storage is mirrored to the `kv_store` table (sensitive ones encrypted with the Windows
 * user's key). The screens still read the browser storage; on start, values missing there come
 * back from the database. When the database cannot be reached, writes go to an encrypted journal
 * file and are replayed once it is back. Also: an hourly backup of the tables that hold work done
 * on this computer.
 */

import { app, ipcMain } from "electron";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { createLogger } from "../logger";
import { execute, query } from "./dbService";
import { decryptSecret, encryptSecret } from "./secureStore";

const log = createLogger("KvStore");

/** Values kept encrypted at rest (sign-in data for offline use, drawer-count codes). */
const SENSITIVE = [/^xpos_offline_users$/, /^xpos_offline_current$/, /count_code/i];
const isSensitive = (key: string) => SENSITIVE.some((r) => r.test(key));

const journalFile = () => path.join(app.getPath("userData"), "kv-journal.enc");
/** Encrypted copy of every value (phase 3): read when the database cannot be reached at start. */
const cacheFile = () => path.join(app.getPath("userData"), "kv-cache.enc");
const cache = new Map<string, string>();
let cacheLoaded = false;
let cacheTimer: ReturnType<typeof setTimeout> | null = null;

function loadCache(): void {
	if (cacheLoaded) return;
	cacheLoaded = true;
	try {
		const plain = decryptSecret(fs.readFileSync(cacheFile(), "utf8")) || "{}";
		for (const [k, v] of Object.entries(JSON.parse(plain) as Record<string, string>)) cache.set(k, v);
	} catch {
		/* no cache yet */
	}
}

function saveCacheSoon(): void {
	if (cacheTimer) return;
	cacheTimer = setTimeout(() => {
		cacheTimer = null;
		try {
			fs.writeFileSync(cacheFile(), encryptSecret(JSON.stringify(Object.fromEntries(cache))), "utf8");
		} catch (err) {
			log.warn("Writing the storage cache failed", err);
		}
	}, 2000);
}
const backupDir = () => path.join(app.getPath("userData"), "backups");

let tableReady = false;

async function ensureTable(): Promise<void> {
	if (tableReady) return;
	await execute(
		"CREATE TABLE IF NOT EXISTS `kv_store` (`key` VARCHAR(255) NOT NULL PRIMARY KEY, `value` LONGTEXT, `updated_at` BIGINT NOT NULL DEFAULT 0) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci",
	);
	tableReady = true;
}

type Op = { k: string; v: string | null; t: number };

function readJournal(): Op[] {
	try {
		const raw = fs.readFileSync(journalFile(), "utf8");
		const plain = decryptSecret(raw) || "[]";
		return JSON.parse(plain) as Op[];
	} catch {
		return [];
	}
}

function writeJournal(ops: Op[]): void {
	try {
		if (!ops.length) {
			fs.rmSync(journalFile(), { force: true });
			return;
		}
		// Only the last change of each value matters.
		const last = new Map<string, Op>();
		for (const op of ops) last.set(op.k, op);
		fs.writeFileSync(journalFile(), encryptSecret(JSON.stringify([...last.values()])), "utf8");
	} catch (err) {
		log.warn("Writing the storage journal failed", err);
	}
}

async function apply(op: Op): Promise<void> {
	await ensureTable();
	if (op.v === null) {
		await execute("DELETE FROM `kv_store` WHERE `key` = ? AND `updated_at` <= ?", [op.k, op.t]);
		return;
	}
	const value = isSensitive(op.k) ? encryptSecret(op.v) : op.v;
	await execute(
		"INSERT INTO `kv_store` (`key`, `value`, `updated_at`) VALUES (?, ?, ?) ON DUPLICATE KEY UPDATE `value` = IF(VALUES(`updated_at`) >= `updated_at`, VALUES(`value`), `value`), `updated_at` = GREATEST(`updated_at`, VALUES(`updated_at`))",
		[op.k, value, op.t],
	);
}

let replaying = false;

/** Database back: what waited in the journal goes in (oldest first). */
async function replayJournal(): Promise<void> {
	if (replaying) return;
	const ops = readJournal();
	if (!ops.length) return;
	replaying = true;
	try {
		const left: Op[] = [];
		for (let i = 0; i < ops.length; i++) {
			try {
				await apply(ops[i]);
			} catch {
				left.push(...ops.slice(i));
				break;
			}
		}
		writeJournal(left);
		if (!left.length) log.info(`Storage journal replayed (${ops.length})`);
	} finally {
		replaying = false;
	}
}

async function write(ops: Op[]): Promise<void> {
	loadCache();
	for (const op of ops) {
		if (op.v === null) cache.delete(op.k);
		else cache.set(op.k, op.v);
	}
	saveCacheSoon();
	await replayJournal().catch(() => undefined);
	const failed: Op[] = [];
	for (const op of ops) {
		try {
			await apply(op);
		} catch {
			failed.push(op);
		}
	}
	if (failed.length) {
		writeJournal([...readJournal(), ...failed]);
		log.warn(`Database not reachable: ${failed.length} storage value(s) kept in the journal`);
	}
}

async function all(): Promise<Record<string, string>> {
	return (await allWithSource()).values;
}

/** Every value: from the database, or (database away) from the encrypted cache file. */
async function allWithSource(): Promise<{ values: Record<string, string>; source: "db" | "cache" }> {
	loadCache();
	let out: Record<string, string> = {};
	let source: "db" | "cache" = "db";
	try {
		await ensureTable();
		const rows = await query<{ key: string; value: string }>("SELECT `key`, `value` FROM `kv_store`");
		for (const r of rows) out[r.key] = isSensitive(r.key) ? decryptSecret(r.value) ?? "" : r.value;
	} catch (err) {
		log.warn("Database not reachable: values read from the encrypted cache", err);
		out = Object.fromEntries(cache);
		source = "cache";
	}
	for (const op of readJournal()) {
		if (op.v === null) delete out[op.k];
		else out[op.k] = op.v;
	}
	if (source === "db") {
		cache.clear();
		for (const [k, v] of Object.entries(out)) cache.set(k, v);
		saveCacheSoon();
	}
	return { values: out, source };
}

// ------------------------------------------------------------------ hourly backup

const BACKUP_TABLES = ["pending_invoices", "pending_purchases", "kv_store", "app_settings"];

async function backupNow(): Promise<string | null> {
	try {
		const data: Record<string, unknown[]> = {};
		for (const t of BACKUP_TABLES) {
			try {
				data[t] = await query(`SELECT * FROM \`${t}\``);
			} catch {
				/* table missing */
			}
		}
		try {
			data.customers_local = await query("SELECT * FROM `customers` WHERE IFNULL(`is_local`, 0) = 1");
		} catch {
			/* column missing */
		}
		fs.mkdirSync(backupDir(), { recursive: true });
		const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
		const file = path.join(backupDir(), `backup-${stamp}.json.gz`);
		const json = JSON.stringify(data);
		fs.writeFileSync(file, encryptSecret(zlib.gzipSync(json).toString("base64")), "utf8");
		// Keep two days of hourly backups.
		const files = fs.readdirSync(backupDir()).filter((f) => f.startsWith("backup-")).sort();
		for (const f of files.slice(0, Math.max(0, files.length - 48))) fs.rmSync(path.join(backupDir(), f), { force: true });
		return file;
	} catch (err) {
		log.warn("Hourly backup failed", err);
		return null;
	}
}

export function initKvStore(): void {
	ipcMain.handle("kv:all", () => all());
	ipcMain.handle("kv:all-source", () => allWithSource());
	ipcMain.handle("kv:write", (_e, ops: Op[]) => write(Array.isArray(ops) ? ops.slice(0, 500) : []));
	ipcMain.handle("kv:backup-now", () => backupNow());
	// Database back after an outage: the journal goes in.
	setInterval(() => void replayJournal().catch(() => undefined), 60_000);
	setTimeout(() => void backupNow(), 5 * 60_000);
	setInterval(() => void backupNow(), 60 * 60_000);
}
