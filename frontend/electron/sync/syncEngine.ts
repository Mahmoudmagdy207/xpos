import { app, BrowserWindow, ipcMain, net } from "electron";
import { SYNC_TABLES, SYNC_DEFAULTS, getPrimaryKeyForTable, type SyncTableConfig } from "./syncConfig";
import { query, queryOne, execute, upsertBatch, getMeta, setMeta, tableHasColumn } from "../database/dbService";
import { createLogger } from "../logger";

import { machineId, machineName } from "../machineId";

const log = createLogger("SyncEngine");

interface SyncState {
	isSyncing: boolean;
	lastSyncTime: string | null;
	pendingPushCount: number;
}

interface SyncContext {
	serverUrl: string;
	csrfToken: string;
	sessionCookies: string;
	apiKey?: string;
	apiSecret?: string;
}

let syncState: SyncState = {
	isSyncing: false,
	lastSyncTime: null,
	pendingPushCount: 0,
};

let syncIntervalId: ReturnType<typeof setInterval> | null = null;
let pushIntervalId: ReturnType<typeof setInterval> | null = null;
let syncContext: SyncContext | null = null;
let syncCycleCount = 0;

// Items taken off the menu (disabled / deleted on the server) leave this computer: checked on the
// first cycle after start and every 2 cycles (~10 minutes) after that.
const DELETION_CHECK_EVERY = 2;
const DELETION_MIN_LOCAL_FLOOR = 20;
const DELETION_MAX_RATIO = 0.5;

function getMainWindow(): BrowserWindow | null {
	const windows = BrowserWindow.getAllWindows();
	return windows[0] || null;
}

function emitToRenderer(channel: string, data: unknown): void {
	const win = getMainWindow();
	if (win && !win.isDestroyed()) {
		win.webContents.send(channel, data);
	}
}

// Test mode (owner only, temporary): the till behaves as if the internet were down while the
// computer stays online. Never kept: off at every start, and off by itself after two hours.
let simulatedOffline = false;
let simulatedTimer: ReturnType<typeof setTimeout> | null = null;

export function setSimulatedOffline(on: boolean): void {
	simulatedOffline = !!on;
	if (simulatedTimer) clearTimeout(simulatedTimer);
	simulatedTimer = null;
	if (simulatedOffline) simulatedTimer = setTimeout(() => setSimulatedOffline(false), 2 * 60 * 60 * 1000);
	log.info(`Test mode without internet: ${simulatedOffline ? "ON" : "off"}`);
	emitToRenderer("test-offline-changed", { on: simulatedOffline });
	if (!simulatedOffline) setTimeout(() => void runSyncCycle(), 1000); // the internet "came back"
}

function isOnline(): boolean {
	return !simulatedOffline && net.isOnline();
}

export async function apiCall<T = unknown>(
	method: string,
	args: Record<string, unknown> = {},
	options: { httpMethod?: "GET" | "POST"; actingUser?: string; lang?: string; timeoutMs?: number } = {},
): Promise<T> {
	if (!syncContext) throw new Error("Sync context not initialized");
	if (simulatedOffline) throw new Error("net::ERR_INTERNET_DISCONNECTED (test mode)");

	const httpMethod = options.httpMethod ?? "GET";
	const baseUrl = `${syncContext.serverUrl}/api/method/${method}`;
	let url = baseUrl;
	let body: string | null = null;
	if (httpMethod === "POST") {
		body = JSON.stringify(args, mysqlDateReplacer);
	} else {
		const queryString = Object.entries(args)
			.map(
				([k, v]) =>
					`${encodeURIComponent(k)}=${encodeURIComponent(typeof v === "object" ? JSON.stringify(v, mysqlDateReplacer) : String(v))}`,
			)
			.join("&");
		if (queryString) url = `${baseUrl}?${queryString}`;
	}

	return new Promise<T>((resolve, reject) => {
		const request = net.request({
			method: httpMethod,
			url,
		});
		// A connection with no internet behind it (Wi-Fi up, line down) can leave a request open
		// for minutes: give up and let the caller work as without internet.
		let done = false;
		const timer = setTimeout(() => {
			if (done) return;
			done = true;
			try {
				request.abort();
			} catch {
				/* already closed */
			}
			reject(new Error("net::ERR_TIMED_OUT"));
		}, options.timeoutMs ?? 90000);
		const finish = (fn: () => void) => {
			if (done) return;
			done = true;
			clearTimeout(timer);
			fn();
		};

		request.setHeader("Accept", "application/json");
		if (body !== null) {
			request.setHeader("Content-Type", "application/json");
		}
		if (syncContext!.apiKey && syncContext!.apiSecret) {
			request.setHeader("Authorization", `token ${syncContext!.apiKey}:${syncContext!.apiSecret}`);
			// Run as the signed-in cashier so the server applies their rights, as on the web POS.
			if (options.actingUser) request.setHeader("X-XPOS-Acting-User", options.actingUser);
			if (options.lang) request.setHeader("X-XPOS-Lang", options.lang);
			// Identifies this computer: the owner approves or blocks it on the web (Devices).
			request.setHeader("X-XPOS-Desktop-ID", machineId());
			request.setHeader("X-XPOS-Desktop-Name", machineName());
		} else {
			if (syncContext!.csrfToken) {
				request.setHeader("X-Frappe-CSRF-Token", syncContext!.csrfToken);
			}
			if (syncContext!.sessionCookies) {
				request.setHeader("Cookie", syncContext!.sessionCookies);
			}
		}

		let responseBody = "";

		request.on("response", (response: Electron.IncomingMessage) => {
			response.on("data", (chunk: Uint8Array) => {
				responseBody += chunk.toString();
			});

			response.on("end", () => {
				try {
					const data = JSON.parse(responseBody);
					if (response.statusCode && response.statusCode >= 400) {
						finish(() => reject(new Error(serverErrorText(data) || `HTTP ${response.statusCode}`)));
					} else {
						finish(() => resolve(data.message as T));
					}
				} catch {
					finish(() => reject(new Error(`Invalid JSON response from ${method}`)));
				}
			});
		});

		request.on("error", (err: Error) => {
			finish(() => reject(err));
		});

		if (body !== null) {
			request.write(body);
		}
		request.end();
	});
}

/** The readable reason Frappe gives for a failed call (validation messages, exception text). */
function serverErrorText(data: Record<string, unknown>): string {
	if (typeof data.message === "string" && data.message) return data.message;
	try {
		const msgs = JSON.parse(String(data._server_messages || "[]")) as string[];
		const texts = msgs
			.map((m) => {
				try {
					return String((JSON.parse(m) as { message?: string }).message || "");
				} catch {
					return String(m);
				}
			})
			.map((t) => t.replace(/<[^>]+>/g, "").trim())
			.filter(Boolean);
		if (texts.length) return texts.join(" | ");
	} catch {
		/* not JSON */
	}
	if (typeof data.exception === "string") return data.exception.split("\n")[0];
	return typeof data.exc_type === "string" ? data.exc_type : "";
}

// mysql2 reads DATETIME/DATE with timezone "+00:00", so a Date's UTC fields hold
// the wall-clock value stored locally. Send it as Frappe's plain format, never ISO "Z".
function mysqlDateReplacer(this: Record<string, unknown>, key: string, value: unknown): unknown {
	const raw = this[key];
	if (!(raw instanceof Date) || Number.isNaN(raw.getTime())) return value;
	const p = (n: number) => String(n).padStart(2, "0");
	const date = `${raw.getUTCFullYear()}-${p(raw.getUTCMonth() + 1)}-${p(raw.getUTCDate())}`;
	if (raw.getUTCHours() === 0 && raw.getUTCMinutes() === 0 && raw.getUTCSeconds() === 0) return date;
	return `${date} ${p(raw.getUTCHours())}:${p(raw.getUTCMinutes())}:${p(raw.getUTCSeconds())}`;
}

async function pullTable(config: SyncTableConfig): Promise<number> {
	emitToRenderer("sync-status", {
		phase: "pull",
		table: config.label,
		progress: 0,
	});

	let lastModified: string | null = null;
	if (config.incremental) {
		lastModified = await getMeta(`last_sync_${config.idbStore}`);
	}

	let totalPulled = 0;
	let start = 0;
	let hasMore = true;
	let maxServerModified: string | null = null;

	while (hasMore) {
		const filters: Record<string, unknown> = { ...(config.filters || {}) };
		if (lastModified) {
			filters["modified"] = [">", lastModified];
		}

		const batch = await apiCall<Record<string, unknown>[]>(
			config.pullMethod || "frappe.client.get_list",
			{
				doctype: config.doctype,
				fields: config.fields,
				filters,
				order_by: `${config.orderBy} asc`,
				limit_start: start,
				limit_page_length: config.batchSize,
			},
		);

		if (!batch || batch.length === 0) {
			hasMore = false;
			break;
		}

		for (const row of batch) {
			const m = row["modified"] as string | undefined;
			if (m && (!maxServerModified || m > maxServerModified)) {
				maxServerModified = m;
			}
		}

		const primaryKey = getPrimaryKeyForTable(config.idbStore);
		const processedBatch =
			primaryKey === "name"
				? batch
				: batch.map((row) => {
						const r: Record<string, unknown> = { ...row };
						if ("name" in r) {
							if (r[primaryKey] === undefined || r[primaryKey] === null) {
								r[primaryKey] = r["name"];
							}
							delete r["name"];
						}
						return r;
					});
		// The server never sends passwords: insert new users with an empty hash, but
		// never overwrite the hash cached at sign-in.
		await upsertBatch(
			config.idbStore,
			processedBatch,
			primaryKey,
			config.idbStore === "pos_users" ? ["password_hash", "password_salt"] : [],
		);

		totalPulled += batch.length;
		start += config.batchSize;

		emitToRenderer("sync-status", {
			phase: "pull",
			table: config.label,
			progress: totalPulled,
		});

		if (batch.length < config.batchSize) {
			hasMore = false;
		}
	}

	if (totalPulled > 0 || !config.incremental) {
		const newTimestamp = maxServerModified ?? new Date().toISOString();
		await setMeta(`last_sync_${config.idbStore}`, newTimestamp);
	}

	if (totalPulled > 0) log.info(`Pulled ${totalPulled} row(s) for ${config.label}`);
	return totalPulled;
}

async function detectDeletions(config: SyncTableConfig): Promise<number> {
	if (config.direction === "push") return 0;
	// Custom pull methods (e.g. POS Users) have no matching doctype to list names from.
	if (config.pullMethod && config.pullMethod !== "frappe.client.get_list") return 0;

	const primaryKey = getPrimaryKeyForTable(config.idbStore);
	// Tables keyed by their own id (e.g. exchange rates) have no server name to compare.
	if (!(await tableHasColumn(config.idbStore, primaryKey))) return 0;

	const serverNames = await apiCall<{ name: string }[]>("frappe.client.get_list", {
		doctype: config.doctype,
		fields: ["name"],
		filters: config.filters || {},
		limit_page_length: 0,
	});

	if (!serverNames || !Array.isArray(serverNames)) return 0;

	const serverNameSet = new Set(serverNames.map((r) => r.name));

	// Rows made on this computer and not sent yet (a customer added without internet) are not on
	// the server by nature: never taken for deleted ones.
	const localOnly = (await tableHasColumn(config.idbStore, "is_local")) ? " WHERE IFNULL(`is_local`, 0) = 0" : "";
	const localRows = (
		await query<Record<string, string>>(`SELECT \`${primaryKey}\` FROM \`${config.idbStore}\`${localOnly}`)
	).filter((r) => !String(r[primaryKey] || "").startsWith("local_"));

	const toDelete = localRows.filter((row) => !serverNameSet.has(row[primaryKey]));

	if (toDelete.length > 0 && localRows.length >= DELETION_MIN_LOCAL_FLOOR) {
		if (serverNameSet.size === 0) {
			log.warn(
				`Skipping deletion pass for ${config.label}: server returned 0 rows but local has ${localRows.length}`,
			);
			return 0;
		}
		if (toDelete.length > localRows.length * DELETION_MAX_RATIO) {
			log.warn(
				`Skipping deletion pass for ${config.label}: would delete ${toDelete.length}/${localRows.length} ` +
					`(server returned ${serverNameSet.size}), exceeds ${DELETION_MAX_RATIO * 100}% safety threshold`,
			);
			emitToRenderer("sync-error", {
				message: `Deletion check skipped for ${config.label}: server returned an implausibly small list (${serverNameSet.size} rows). Catalog left intact.`,
				table: config.label,
			});
			return 0;
		}
	}

	let deleted = 0;

	for (const row of localRows) {
		const localKey = row[primaryKey];
		if (!serverNameSet.has(localKey)) {
			await execute(`DELETE FROM \`${config.idbStore}\` WHERE \`${primaryKey}\` = ?`, [localKey]);

			await execute(
				`INSERT INTO \`deletion_log\` (\`table_name\`, \`record_key\`, \`doctype\`, \`deleted_at\`)
         VALUES (?, ?, ?, NOW())
         ON DUPLICATE KEY UPDATE \`deleted_at\` = NOW()`,
				[config.idbStore, localKey, config.doctype],
			);

			deleted++;
		}
	}

	if (deleted > 0) {
		emitToRenderer("sync-status", {
			phase: "deletion",
			table: config.label,
			progress: deleted,
		});
		log.info(`Detected ${deleted} deletions in ${config.label}`);
	}

	return deleted;
}

/**
 * Customers added on this computer without internet go up first (so the sales that use them can
 * follow): the server returns the real customer, the waiting sales are pointed at it, and the
 * local row becomes the server's. Sending twice is safe (the server knows the local id).
 */
async function pushLocalCustomers(): Promise<number> {
	let done = 0;
	const rows = await query<Record<string, unknown>>(
		"SELECT * FROM `customers` WHERE `is_local` = 1 ORDER BY `synced_at` ASC LIMIT 50",
	).catch(() => [] as Record<string, unknown>[]);
	// A waiting sale whose customer (added here offline) is no longer on this computer: the customer
	// is made again from the sale (its name), so the sale can still go up.
	const orphans = await query<Record<string, unknown>>(
		"SELECT DISTINCT JSON_UNQUOTE(JSON_EXTRACT(`data`, '$.customer')) AS customer, `customer_name` FROM `pending_invoices` WHERE `status` <> 'synced' AND JSON_UNQUOTE(JSON_EXTRACT(`data`, '$.customer')) LIKE 'local\\_%' LIMIT 50",
	).catch(() => [] as Record<string, unknown>[]);
	for (const o of orphans) {
		const id = String(o.customer || "");
		if (!id || rows.some((r) => String(r.name) === id)) continue;
		const mapped = await getMeta(`customer_map:${id}`);
		if (mapped) {
			await execute(
				"UPDATE `pending_invoices` SET `data` = JSON_SET(`data`, '$.customer', ?) WHERE `status` <> 'synced' AND JSON_VALUE(`data`, '$.customer') = ?",
				[mapped, id],
			);
			continue;
		}
		rows.push({ name: id, local_id: id, customer_name: o.customer_name || id, mobile_no: "", xpos_delivery_address: "" });
	}
	for (const row of rows) {
		if (!isOnline()) break;
		const localName = String(row.name);
		try {
			const res = await apiCall<{ name: string; customer_name?: string }>(
				"xpos.xpos_restaurant.customer_contact.create_from_till",
				{
					local_id: String(row.local_id || localName),
					customer_name: String(row.customer_name || ""),
					mobile_no: String(row.mobile_no || ""),
					address: String(row.xpos_delivery_address || ""),
				},
				{ httpMethod: "POST" },
			);
			if (!res?.name) continue;
			await execute(
				"UPDATE `pending_invoices` SET `data` = JSON_SET(`data`, '$.customer', ?) WHERE `status` <> 'synced' AND JSON_VALUE(`data`, '$.customer') = ?",
				[res.name, localName],
			);
			await setMeta(`customer_map:${localName}`, res.name);
			await execute("DELETE FROM `customers` WHERE `name` = ? AND `is_local` = 1", [localName]);
			await execute(
				"INSERT INTO `customers` (`name`, `customer_name`, `mobile_no`, `xpos_delivery_address`, `is_local`) VALUES (?, ?, ?, ?, 0) ON DUPLICATE KEY UPDATE `mobile_no` = COALESCE(VALUES(`mobile_no`), `mobile_no`), `xpos_delivery_address` = COALESCE(VALUES(`xpos_delivery_address`), `xpos_delivery_address`)",
				[res.name, res.customer_name || row.customer_name || res.name, row.mobile_no || null, row.xpos_delivery_address || null],
			);
			done += 1;
			log.info(`Customer added offline sent: ${localName} -> ${res.name}`);
		} catch (error) {
			log.warn(`Customer added offline not sent yet (${localName}): ${error instanceof Error ? error.message : String(error)}`);
		}
	}
	return done;
}

export async function customerServerName(localName: string): Promise<string | null> {
	return (await getMeta(`customer_map:${localName}`)) || null;
}

async function pushTable(config: SyncTableConfig): Promise<{ synced: number; failed: number }> {
	if (!config.pushMethod) return { synced: 0, failed: 0 };

	emitToRenderer("sync-status", {
		phase: "push",
		table: config.label,
		progress: 0,
	});

	let pendingTable: string;
	let typeFilter = "";
	let selectFields = "*";
	let statusField = "status";
	let statusPending = "'pending'";
	let statusFailed = "'failed'";
	let statusSyncing = "syncing";
	let statusSynced = "synced";
	let retryField = "retry_count";
	let idField = "id";
	let localIdField = "id";
	const params: unknown[] = [];

	if (config.idbStore === "pending_invoices") {
		pendingTable = "pending_invoices";
		localIdField = "local_id";
	} else if (config.idbStore === "pending_purchases") {
		pendingTable = "pending_purchases";
		localIdField = "local_id";
		const docKey = config.doctype.toLowerCase().replace(/ /g, "_");
		typeFilter = " AND `type` = ?";
		params.push(docKey);
	} else if (config.idbStore === "pos_opening_shifts") {
		pendingTable = "pos_opening_shifts";
		statusField = "sync_status";
		retryField = "COALESCE(retry_count, 0)";
		localIdField = "id";
		statusPending = "'pending'";
		statusFailed = "'failed'";
		statusSyncing = "syncing";
		statusSynced = "synced";
	} else if (config.idbStore === "pos_closing_entries") {
		pendingTable = "pos_closing_entries";
		statusField = "sync_status";
		retryField = "COALESCE(retry_count, 0)";
		localIdField = "id";
		statusPending = "'pending'";
		statusFailed = "'failed'";
		statusSyncing = "syncing";
		statusSynced = "synced";
	} else {
		return { synced: 0, failed: 0 };
	}

	let querySQL: string;
	if (pendingTable === "pending_invoices" || pendingTable === "pending_purchases") {
		querySQL = `SELECT * FROM \`${pendingTable}\`
     WHERE (\`${statusField}\` = ${statusPending} OR \`${statusField}\` = ${statusFailed})
       AND COALESCE(\`retry_count\`, 0) < ?${typeFilter}
     ORDER BY \`created_at\` ASC`;
	} else {
		querySQL = `SELECT * FROM \`${pendingTable}\`
     WHERE (\`${statusField}\` = ${statusPending} OR \`${statusField}\` = ${statusFailed})
     ORDER BY \`created_at\` ASC`;
		params.length = 0;
	}

	const pendingRecords = await query<Record<string, unknown>>(
		querySQL,
		pendingTable.includes("pending") ? [SYNC_DEFAULTS.maxRetries, ...params] : params,
	);

	if (pendingRecords.length === 0) return { synced: 0, failed: 0 };

	let synced = 0;
	let failed = 0;

	for (const record of pendingRecords) {
		if (!isOnline()) break;

		const recordId = record[idField] as number;
		const recordLocalId = String(record[localIdField] || recordId);

		try {
			await execute(
				`UPDATE \`${pendingTable}\` SET \`${statusField}\` = '${statusSyncing}' WHERE \`${idField}\` = ?`,
				[recordId],
			);

			let data: Record<string, unknown>;
			// Sales are recorded on the server under the cashier whose shift they belong to.
			let actingUser: string | undefined;

			if (pendingTable === "pending_invoices" || pendingTable === "pending_purchases") {
				const rawData = record.data;
				let parsed: unknown = typeof rawData === "string" ? JSON.parse(rawData) : rawData || {};
				// Older records were stored encoded twice.
				while (typeof parsed === "string") parsed = JSON.parse(parsed);
				data = (parsed as Record<string, unknown>) || {};

				if (pendingTable === "pending_invoices") {
					// A return made on this computer against a sale of this computer (LOCAL-n): it goes up
					// once that sale is on the server, against the sale's server name.
					const localOriginal = String(data.return_against || "").match(/^LOCAL-(\d+)$/);
					if (localOriginal) {
						const original = await queryOne<{ server_name: string | null }>(
							"SELECT `server_name` FROM `pending_invoices` WHERE `id` = ?",
							[Number(localOriginal[1])],
						).catch(() => null);
						if (!original?.server_name) {
							await execute(
								`UPDATE \`${pendingTable}\` SET \`${statusField}\` = 'pending' WHERE \`${idField}\` = ?`,
								[recordId],
							);
							continue;
						}
						data.return_against = original.server_name;
					}
					delete data.receipt;
					// The receipt number this computer printed (LOCAL-n): the server stores it as POSxx-n.
					data.xpos_local_no = recordId;
					const localShiftId = data.pos_opening_shift || data.pos_opening_shift_local_id;
					if (localShiftId) {
						const serverShiftName = await getServerShiftName(String(localShiftId));
						if (serverShiftName) {
							data.pos_opening_shift = serverShiftName;
							delete data.pos_opening_shift_local_id;
							const shiftUser = await queryOne<{ user: string }>(
								"SELECT `user` FROM `pos_opening_shifts` WHERE `id` = ?",
								[Number(localShiftId) || 0],
							).catch(() => null);
							if (shiftUser?.user) actingUser = String(shiftUser.user);
						} else {
							await execute(
								`UPDATE \`${pendingTable}\` SET \`${statusField}\` = 'pending' WHERE \`${idField}\` = ?`,
								[recordId],
							);
							continue;
						}
					}
				}
			} else if (pendingTable === "pos_opening_shifts") {
				if (record.user) actingUser = String(record.user);
				data = {
					period_start_date: record.period_start_date,
					posting_date: record.posting_date,
					user: record.user,
					pos_profile: record.pos_profile,
					company: record.company,
					balance_details: await getOpeningShiftDetails(recordId),
				};
			} else if (pendingTable === "pos_closing_entries") {
				const openingShiftLocalId = record.pos_opening_entry_id as number;
				const serverOpeningShiftName = await getServerShiftName(String(openingShiftLocalId));

				if (!serverOpeningShiftName) {
					await execute(
						`UPDATE \`${pendingTable}\` SET \`${statusField}\` = 'pending' WHERE \`${idField}\` = ?`,
						[recordId],
					);
					continue;
				}

				// Send the closing only after this shift's sales are up, so they are in its totals.
				// (A sale set aside after repeated errors does not hold the closing back.)
				const waiting = await queryOne<{ n: number }>(
					"SELECT COUNT(*) AS n FROM `pending_invoices` WHERE `status` IN ('pending', 'syncing', 'failed') AND (JSON_VALUE(`data`, '$.pos_opening_shift') = ? OR JSON_VALUE(`data`, '$.pos_opening_shift_local_id') = ?)",
					[String(openingShiftLocalId), String(openingShiftLocalId)],
				).catch(() => null);
				if (waiting && Number(waiting.n) > 0) {
					await execute(
						`UPDATE \`${pendingTable}\` SET \`${statusField}\` = 'pending' WHERE \`${idField}\` = ?`,
						[recordId],
					);
					continue;
				}

				if (record.user) actingUser = String(record.user);
				data = {
					pos_opening_shift: serverOpeningShiftName,
					period_end_date: record.period_end_date,
					posting_date: record.posting_date,
					posting_time: record.posting_time,
					pos_profile: record.pos_profile,
					user: record.user,
					company: record.company,
					payment_reconciliation: await getClosingEntryDetails(recordId),
				};
			} else {
				data = record as Record<string, unknown>;
			}

			const serverResult = await apiCall<{ name?: string }>(
				config.pushMethod,
				{
					data: JSON.stringify(data),
					local_id: recordLocalId,
				},
				{ httpMethod: "POST", actingUser },
			);

			// A sale must come back as an invoice. Anything else (the server asked to price it again,
			// or gave no answer) is NOT sent: it stays to be looked at, never marked as done.
			if ((pendingTable === "pending_invoices" || pendingTable === "pending_purchases") && !serverResult?.name) {
				const status = String((serverResult as { status?: string } | undefined)?.status || "");
				throw new Error(status === "reprice_required" ? "The server priced this sale differently (reprice_required)" : `No invoice came back from the server${status ? ` (${status})` : ""}`);
			}

			if (serverResult?.name) {
				await execute(
					`INSERT INTO \`sync_id_map\` (\`local_id\`, \`server_name\`, \`doctype\`)
           VALUES (?, ?, ?)
           ON DUPLICATE KEY UPDATE \`server_name\` = VALUES(\`server_name\`)`,
					[recordLocalId, serverResult.name, config.doctype],
				);

				if (pendingTable === "pending_invoices" || pendingTable === "pending_purchases") {
					await execute(
						`UPDATE \`${pendingTable}\` SET \`server_name\` = ?, \`${statusField}\` = '${statusSynced}' WHERE \`${idField}\` = ?`,
						[serverResult.name, recordId],
					);
				} else {
					await execute(
						`UPDATE \`${pendingTable}\` SET \`erp_id\` = ?, \`${statusField}\` = '${statusSynced}', \`synced_at\` = NOW() WHERE \`${idField}\` = ?`,
						[serverResult.name, recordId],
					);
				}
			} else {
				await execute(
					`UPDATE \`${pendingTable}\` SET \`${statusField}\` = '${statusSynced}' WHERE \`${idField}\` = ?`,
					[recordId],
				);
			}

			synced++;
		} catch (error) {
			failed++;
			const errMsg = error instanceof Error ? error.message : String(error);
			log.warn(`Push failed: ${pendingTable} id=${recordId}: ${errMsg}`);

			if (pendingTable === "pending_invoices" || pendingTable === "pending_purchases") {
				const newRetryCount = (Number(record.retry_count) || 0) + 1;
				const exhausted = newRetryCount >= SYNC_DEFAULTS.maxRetries;
				const nextStatus = exhausted ? "dead_letter" : "failed";

				await execute(
					`UPDATE \`${pendingTable}\` SET \`status\` = '${nextStatus}', \`error\` = ?, \`retry_count\` = COALESCE(\`retry_count\`, 0) + 1 WHERE \`id\` = ?`,
					[errMsg, recordId],
				);

				if (exhausted) {
					log.error(
						`Dead-letter: ${pendingTable} id=${recordId} (local_id=${recordLocalId}) gave up after ${newRetryCount} attempts: ${errMsg}`,
					);
					emitToRenderer("sync-dead-letter", {
						table: config.label,
						pendingTable,
						id: recordId,
						localId: recordLocalId,
						retryCount: newRetryCount,
						error: errMsg,
					});
				}
			} else {
				await execute(
					`UPDATE \`${pendingTable}\` SET \`${statusField}\` = 'failed' WHERE \`${idField}\` = ?`,
					[recordId],
				);
			}

			emitToRenderer("sync-error", {
				message: errMsg,
				table: config.label,
			});
		}

		emitToRenderer("sync-status", {
			phase: "push",
			table: config.label,
			progress: synced + failed,
		});
	}

	return { synced, failed };
}

const checkedShifts = new Set<string>();

async function getServerShiftName(localShiftId: string, check = true): Promise<string | null> {
	const mapRow = await queryOne<{ server_name: string }>(
		"SELECT `server_name` FROM `sync_id_map` WHERE `local_id` = ? AND `doctype` = 'POS Opening Shift'",
		[localShiftId],
	);
	const shiftRow = await queryOne<{ erp_id: string; pos_profile: string }>(
		"SELECT `erp_id`, `pos_profile` FROM `pos_opening_shifts` WHERE `id` = ?",
		[localShiftId],
	);
	const name = mapRow?.server_name || shiftRow?.erp_id || null;
	if (!check || !name || !shiftRow?.pos_profile || checkedShifts.has(localShiftId)) return name;

	// Older servers matched shifts only by the local number, so this computer's shift 1 could be
	// linked to another computer's shift 1. Check once; if it is on another till, push it again.
	try {
		const ok = await apiCall<boolean>("xpos.api.shifts.desktop_shift_matches", {
			name,
			pos_profile: shiftRow.pos_profile,
		});
		if (ok === false) {
			log.warn(`Shift ${localShiftId} was linked to ${name} on another till; sending it again`);
			await execute(
				"DELETE FROM `sync_id_map` WHERE `local_id` = ? AND `doctype` = 'POS Opening Shift'",
				[localShiftId],
			);
			await execute(
				"UPDATE `pos_opening_shifts` SET `erp_id` = NULL, `sync_status` = 'pending' WHERE `id` = ?",
				[localShiftId],
			);
			return null;
		}
		checkedShifts.add(localShiftId);
	} catch {
		/* offline or an older server: keep the link */
	}
	return name;
}

async function getOpeningShiftDetails(
	shiftId: number,
): Promise<{ mode_of_payment: string; opening_amount: number }[]> {
	const rows = await query<{ mode_of_payment: string; opening_amount: number }>(
		"SELECT `mode_of_payment`, `opening_amount` FROM `pos_opening_entry_details` WHERE `parent_id` = ?",
		[shiftId],
	);
	return rows.map((r) => ({
		mode_of_payment: r.mode_of_payment,
		opening_amount: r.opening_amount,
	}));
}

async function getClosingEntryDetails(closingId: number): Promise<
	{
		mode_of_payment: string;
		opening_amount: number;
		expected_amount: number;
		closing_amount: number;
		difference: number;
	}[]
> {
	const rows = await query<{
		mode_of_payment: string;
		opening_amount: number;
		expected_amount: number;
		closing_amount: number;
		difference: number;
	}>(
		`SELECT \`mode_of_payment\`, \`opening_amount\`, \`expected_amount\`, \`closing_amount\`, \`difference\`
     FROM \`pos_closing_entry_details\` WHERE \`parent_id\` = ?`,
		[closingId],
	);
	return rows;
}

// "Sync now" from the till pulls these first: what the cashier asked for is ready soonest.
const MANUAL_PRIORITY = ["POS Profile", "Item Price", "Item"];

async function runSyncCycle(manual = false): Promise<void> {
	if (syncState.isSyncing || !isOnline()) return;

	syncState.isSyncing = true;
	syncCycleCount++;
	emitToRenderer("sync-status", { phase: "starting" });

	let totalPulled = 0;
	let totalPushed = 0;
	let totalDeleted = 0;

	if (syncCycleCount === 1) {
		// Rows left "syncing" by a crash or a closed app would never be retried.
		for (const [table, col] of [
			["pos_opening_shifts", "sync_status"],
			["pos_closing_entries", "sync_status"],
			["pending_invoices", "status"],
			["pending_purchases", "status"],
		] as const) {
			await execute(`UPDATE \`${table}\` SET \`${col}\` = 'pending' WHERE \`${col}\` = 'syncing'`).catch(() => {});
		}
	}

	try {
		const rank = (doctype: string) => {
			const i = MANUAL_PRIORITY.indexOf(doctype);
			return manual && i >= 0 ? i - 100 : 0;
		};
		const pullTables = SYNC_TABLES.filter((t) => t.direction === "pull" || t.direction === "both").sort(
			(a, b) => rank(a.doctype) - rank(b.doctype) || a.pullOrder - b.pullOrder,
		);
		const pushCount = SYNC_TABLES.filter((t) => t.direction === "push" || t.direction === "both").length;
		const totalJobs = pullTables.length + pushCount;
		let doneJobs = 0;
		const progress = (label: string) =>
			emitToRenderer("sync-status", { phase: "job", table: label, done: ++doneJobs, total: totalJobs });

		for (const table of pullTables) {
			if (!isOnline()) break;
			try {
				const count = await pullTable(table);
				totalPulled += count;
				progress(table.label);
			} catch (error) {
				const errMsg = error instanceof Error ? error.message : String(error);
				emitToRenderer("sync-error", {
					message: `Pull failed for ${table.label}: ${errMsg}`,
					table: table.label,
				});
				progress(table.label);
			}
		}

		if (syncCycleCount === 1 || syncCycleCount % DELETION_CHECK_EVERY === 0) {
			// Customers added offline go up first, so the deletion check finds them on the server.
			totalPushed += await pushLocalCustomers().catch(() => 0);
			for (const table of pullTables) {
				if (!isOnline()) break;
				try {
					const count = await detectDeletions(table);
					totalDeleted += count;
				} catch (error) {
					const errMsg = error instanceof Error ? error.message : String(error);
					emitToRenderer("sync-error", {
						message: `Deletion check failed for ${table.label}: ${errMsg}`,
						table: table.label,
					});
				}
			}
		}

		const pushTables = SYNC_TABLES.filter((t) => t.direction === "push" || t.direction === "both").sort(
			(a, b) => a.pullOrder - b.pullOrder,
		); // push in dependency order too

		totalPushed += await pushLocalCustomers().catch(() => 0);
		for (const table of pushTables) {
			if (!isOnline()) break;
			try {
				const { synced } = await pushTable(table);
				totalPushed += synced;
				progress(table.label);
			} catch (error) {
				const errMsg = error instanceof Error ? error.message : String(error);
				log.warn(`Push failed for ${table.label}: ${errMsg}`);
				emitToRenderer("sync-error", {
					message: `Push failed for ${table.label}: ${errMsg}`,
					table: table.label,
				});
				progress(table.label);
			}
		}

		syncState.lastSyncTime = new Date().toISOString();
		emitToRenderer("sync-complete", {
			pulled: totalPulled,
			pushed: totalPushed,
			deleted: totalDeleted,
		});
	} catch (error) {
		const errMsg = error instanceof Error ? error.message : String(error);
		emitToRenderer("sync-error", { message: `Sync cycle failed: ${errMsg}` });
	} finally {
		syncState.isSyncing = false;
		emitToRenderer("sync-status", { phase: "idle" });
	}
}

async function runPushCycle(): Promise<void> {
	if (syncState.isSyncing || !isOnline()) return;

	const pushTables = SYNC_TABLES.filter((t) => t.direction === "push" || t.direction === "both").sort(
		(a, b) => a.pullOrder - b.pullOrder,
	);

	let totalPushed = await pushLocalCustomers().catch(() => 0);

	for (const table of pushTables) {
		if (!isOnline()) break;
		try {
			const { synced } = await pushTable(table);
			totalPushed += synced;
		} catch (error) {
			log.warn(
				`Push-only cycle failed for ${table.label}: ${error instanceof Error ? error.message : String(error)}`,
			);
		}
	}

	if (totalPushed > 0) {
		log.info(`Push-only cycle completed: ${totalPushed} records pushed`);
	}
}

// Menu changes (prices, items, a till's price list) reach the till within a minute instead of
// waiting for the full sync every few minutes.
// Customers too: one added on another computer of the branch shows here within a minute.
const QUICK_DOCTYPES = ["Price List", "POS Profile", "Item", "Item Price", "Customer"];
let quickPullId: ReturnType<typeof setInterval> | null = null;

async function runQuickMenuPull(): Promise<void> {
	if (syncState.isSyncing || !isOnline()) return;
	syncState.isSyncing = true;
	let pulled = 0;
	try {
		const tables = SYNC_TABLES.filter((t) => QUICK_DOCTYPES.includes(t.doctype) && t.direction !== "push").sort(
			(a, b) => a.pullOrder - b.pullOrder,
		);
		for (const table of tables) {
			if (!isOnline()) break;
			try {
				pulled += await pullTable(table);
			} catch (error) {
				log.warn(`Quick pull failed for ${table.label}: ${error instanceof Error ? error.message : String(error)}`);
			}
		}
	} finally {
		syncState.isSyncing = false;
		emitToRenderer("sync-status", { phase: "idle" });
	}
	if (pulled > 0) emitToRenderer("sync-complete", { pulled, pushed: 0, deleted: 0 });
}

export async function runSyncCyclePublic(): Promise<void> {
	await runSyncCycle();
}

export function initSyncEngine(context: SyncContext): void {
	syncContext = context;

	ipcMain.handle("sync:customer-server-name", async (_e, localName: string) => customerServerName(String(localName)));

	// Screens only read the link kept here (no call to the server: it must answer at once, also
	// with a connection that hangs); the upload checks it against the server.
	ipcMain.handle("sync:server-shift-name", async (_e, localShiftId: string) =>
		getServerShiftName(String(localShiftId), false),
	);

	// Renderer server calls go through here so they always carry the API key.
	ipcMain.handle("api:call", async (_e, method: string, args: Record<string, unknown>, actingUser?: string, lang?: string) => {
		try {
			// Screens pass the till's local shift id; the server knows the shift by its own name.
			args = { ...(args || {}) };
			for (const key of ["pos_opening_shift", "opening_shift", "pos_opening_entry"]) {
				const v = args[key];
				if ((typeof v === "number" || (typeof v === "string" && /^\d+$/.test(v))) && String(v) !== "0") {
					const serverName = await getServerShiftName(String(v));
					if (serverName) args[key] = serverName;
				}
			}
			return {
				ok: true,
				message: await apiCall(method, args || {}, { httpMethod: "POST", actingUser: actingUser || undefined, lang }),
			};
		} catch (err) {
			return { ok: false, error: err instanceof Error ? err.message : String(err) };
		}
	});

	ipcMain.handle("trigger-sync", async (_e, withStuck?: boolean) => {
		// A background cycle may be running: let it finish, then run the cashier's own (prioritised) one.
		for (let i = 0; syncState.isSyncing && i < 600; i++) await new Promise((r) => setTimeout(r, 500));
		if (syncState.isSyncing) return false;
		// The cashier's "Sync now" also sends the sales that were set aside (tried again now).
		if (withStuck) await requeueStuckInvoices();
		await runSyncCycle(true);
		return true;
	});

	ipcMain.handle("get-sync-state", () => ({ ...syncState }));
	ipcMain.handle("test-offline:get", () => simulatedOffline);
	ipcMain.handle("test-offline:set", (_e, on: boolean) => {
		setSimulatedOffline(!!on);
		return simulatedOffline;
	});

	void retrySetAsideAfterUpdate();
	startPeriodicSync();

	// A full sync only when the internet comes BACK (it used to run every 30 seconds while online,
	// pulling every list again and keeping the till busy).
	let wasOnline = isOnline();
	const checkOnline = () => {
		const online = isOnline();
		const cameBack = online && !wasOnline;
		wasOnline = online;
		if (cameBack && !syncState.isSyncing) {
			setTimeout(() => {
				if (isOnline()) runSyncCycle();
			}, SYNC_DEFAULTS.onlineGracePeriodMs);
		}
	};

	setInterval(checkOnline, 30_000);

	log.info(`Initialized with interval: ${SYNC_DEFAULTS.intervalMs} ms`);
}

/**
 * Sales set aside after repeated errors get one more try after each app update: the update is
 * usually what fixes the cause (e.g. a stock rule on the server), and the cashier should not have
 * to find and retry them by hand.
 */
async function retrySetAsideAfterUpdate(): Promise<void> {
	try {
		const version = app.getVersion();
		if ((await getMeta("dead_letter_retry_version")) === version) return;
		// A sale marked as sent although the server gave no invoice back (it asked to price it again):
		// it was never recorded there. Sent again; the server answers with the invoice if it has one.
		const lost = await execute(
			"UPDATE `pending_invoices` SET `status` = 'pending', `retry_count` = 0 WHERE `status` = 'synced' AND (`server_name` IS NULL OR `server_name` = '') AND COALESCE(JSON_VALUE(`data`, '$.is_draft'), 'false') IN ('false', '0', 'null') AND `created_at` >= NOW() - INTERVAL 2 DAY",
			[],
		).catch(() => null);
		if (lost) log.warn("[SyncEngine] Sales marked sent without a server invoice: sent again");
		for (const table of ["pending_invoices", "pending_purchases"]) {
			const res = await execute(
				`UPDATE \`${table}\` SET \`status\` = 'pending', \`retry_count\` = 0 WHERE \`status\` = 'dead_letter'`,
				[],
			).catch(() => null);
			if (res) log.info(`Retrying set-aside ${table} after update to ${version}`);
		}
		await setMeta("dead_letter_retry_version", version);
	} catch (error) {
		log.warn(`Could not retry set-aside records: ${error instanceof Error ? error.message : String(error)}`);
	}
}

export function updateSyncContext(context: Partial<SyncContext>): void {
	if (syncContext) {
		syncContext = { ...syncContext, ...context };
	}
}

/**
 * Sales set aside after repeated errors are tried again: every few minutes by themselves, and at
 * once from "Sync now". The cause is often fixed on the server meanwhile; a sale is never doubled
 * (the server knows it by its local id). Price / fiscal reviews wait for a person.
 */
export async function requeueStuckInvoices(): Promise<number> {
	try {
		const res = await execute(
			"UPDATE `pending_invoices` SET `status` = 'pending', `retry_count` = 0 WHERE `status` IN ('dead_letter', 'failed')",
			[],
		);
		return Number((res as { affectedRows?: number } | null)?.affectedRows || 0);
	} catch (error) {
		log.warn(`Could not requeue stuck sales: ${error instanceof Error ? error.message : String(error)}`);
		return 0;
	}
}
let requeueId: ReturnType<typeof setInterval> | null = null;

function startPeriodicSync(): void {
	if (requeueId) clearInterval(requeueId);
	requeueId = setInterval(() => {
		if (isOnline()) void requeueStuckInvoices();
	}, 5 * 60_000);

	if (syncIntervalId) clearInterval(syncIntervalId);
	syncIntervalId = setInterval(() => {
		if (isOnline() && !syncState.isSyncing) {
			runSyncCycle();
		}
	}, SYNC_DEFAULTS.intervalMs);

	if (pushIntervalId) clearInterval(pushIntervalId);
	pushIntervalId = setInterval(() => {
		if (isOnline() && !syncState.isSyncing) {
			runPushCycle();
		}
	}, SYNC_DEFAULTS.pushIntervalMs);

	if (quickPullId) clearInterval(quickPullId);
	quickPullId = setInterval(() => void runQuickMenuPull(), 60_000);
}

export function stopSyncEngine(): void {
	if (syncIntervalId) {
		clearInterval(syncIntervalId);
		syncIntervalId = null;
	}
	if (quickPullId) {
		clearInterval(quickPullId);
		quickPullId = null;
	}
	if (pushIntervalId) {
		clearInterval(pushIntervalId);
		pushIntervalId = null;
	}
	syncContext = null;
	log.info("Stopped");
}
