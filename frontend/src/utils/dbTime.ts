/**
 * Times read from this computer's database. MariaDB keeps them as this computer's clock
 * ("2026-12-31 20:37:00"), but the driver (timezone "+00:00") hands them over as a Date read as
 * UTC: shown as is they were 2 hours late (Cairo). The Date's UTC parts are the clock time kept.
 */
export function dbDate(raw: unknown): Date {
	if (raw instanceof Date) {
		return new Date(raw.getUTCFullYear(), raw.getUTCMonth(), raw.getUTCDate(), raw.getUTCHours(), raw.getUTCMinutes(), raw.getUTCSeconds());
	}
	const s = String(raw || "");
	return /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?$/.test(s) ? new Date(s.replace(" ", "T")) : new Date(s);
}

/** "YYYY-MM-DD HH:MM:SS" of a database time (as the server writes its times). */
export function dbStamp(raw: unknown): string {
	if (!raw) return "";
	const d = dbDate(raw);
	if (Number.isNaN(d.getTime())) return String(raw);
	const p = (n: number) => String(n).padStart(2, "0");
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}
