/**
 * Drivers without internet (desktop program).
 *
 * - The till keeps the drivers, its payment methods and its own orders out with drivers, so the
 *   cashier can still send an order out and settle the driver when the internet is down.
 * - An order sent out without internet stays on this computer; settled here, it becomes a paid
 *   sale (sent up like any other). If the internet comes back first, it goes to the server as an
 *   order out with the driver.
 * - An order sent out while online and settled without internet: the settlement is kept and sent
 *   when the server answers (the server refuses an order already settled).
 *
 * As online: only the cashier who sent the order out settles it.
 */
import { call } from "@/services/api";
import { localNow, pendingActions, queueAction } from "@/services/offlineActions";

export interface CachedDriver {
	name: string;
	driver_name: string;
	phone?: string;
	driver_type?: string;
	/** Added on this computer without internet (not on the server yet). */
	local?: boolean;
}

export interface OutOrderLite {
	name: string;
	customer_name: string;
	phone?: string;
	address?: string;
	driver: string;
	driver_name: string;
	driver_fee: number;
	grand_total: number;
	/** Sent out on this computer without internet. */
	local?: boolean;
	dispatched_at?: string;
}

interface LocalOut extends OutOrderLite {
	data: Record<string, unknown>;
	shift: string;
	at: string;
	location?: string;
	/** Brought back without internet: sent up, then marked returned with this reason. */
	returned?: string;
}

const K_DRIVERS = "xpos_cached_drivers";
const K_METHODS = "xpos_cached_delivery_methods";
const K_OUT = "xpos_cached_out_orders";
const K_LOCAL = "xpos_local_out_orders";
const K_NEW_DRIVERS = "xpos_local_drivers";
const K_DRIVER_MAP = "xpos_driver_map";

function get<T>(key: string, fallback: T): T {
	try {
		return (JSON.parse(localStorage.getItem(key) || "null") as T) ?? fallback;
	} catch {
		return fallback;
	}
}
function put(key: string, value: unknown) {
	try {
		localStorage.setItem(key, JSON.stringify(value));
	} catch {
		/* full */
	}
}

/** The server's list, plus the drivers added here that are not on the server yet. */
export const keepDrivers = (profile: string, list: CachedDriver[]) => {
	const known = new Set(list.map((d) => d.name));
	const waiting = newDrivers().filter((d) => d.profile === profile && !driverMap()[d.name] && !known.has(d.name));
	put(`${K_DRIVERS}:${profile}`, [...waiting.map(({ profile: _p, ...d }) => d), ...list]);
};
export const cachedDrivers = (profile: string) => get<CachedDriver[]>(`${K_DRIVERS}:${profile}`, []);

interface NewDriver extends CachedDriver {
	profile: string;
}
const newDrivers = () => get<NewDriver[]>(K_NEW_DRIVERS, []);
const driverMap = () => get<Record<string, string>>(K_DRIVER_MAP, {});

/** A driver added without internet: kept here and usable at once; added on the server later. */
export function addDriverOffline(profile: string, name: string, phone: string, type: "Shop" | "External"): CachedDriver {
	const driver: CachedDriver = { name: `NEWDRV-${crypto.randomUUID().slice(0, 8)}`, driver_name: name.trim(), phone: phone.trim(), driver_type: type, local: true };
	put(K_NEW_DRIVERS, [...newDrivers(), { ...driver, profile }]);
	put(`${K_DRIVERS}:${profile}`, [driver, ...cachedDrivers(profile)]);
	return driver;
}

/** The server's name of a driver (a driver added here: once it is on the server). */
export function serverDriver(name: string): string | null {
	if (!name.startsWith("NEWDRV-")) return name;
	return driverMap()[name] || null;
}

/** What the server needs to find (or add) a driver added here, carried on the sale. */
export function driverInfo(name: string): { name: string; phone: string; type: string } | null {
	const d = newDrivers().find((x) => x.name === name);
	return d ? { name: d.driver_name, phone: d.phone || "", type: d.driver_type || "Shop" } : null;
}

let addingDrivers = false;
/** Internet back: the drivers added here go to the server (their orders follow). */
export async function pushLocalDrivers(): Promise<void> {
	if (addingDrivers || !navigator.onLine) return;
	addingDrivers = true;
	try {
		const map = driverMap();
		for (const d of newDrivers()) {
			if (map[d.name]) continue;
			try {
				const res = await call<{ name: string }>("xpos.api.delivery.add_driver", { driver_name: d.driver_name, phone: d.phone || "", driver_type: d.driver_type || "Shop", pos_profile: d.profile });
				if (res?.name) {
					map[d.name] = res.name;
					put(K_DRIVER_MAP, map);
					put(`${K_DRIVERS}:${d.profile}`, cachedDrivers(d.profile).map((x) => (x.name === d.name ? { ...x, name: res.name, local: false } : x)));
				}
			} catch {
				/* next time */
			}
		}
	} finally {
		addingDrivers = false;
	}
}
export const keepMethods = (profile: string, list: { mode: string; type: string }[]) => put(`${K_METHODS}:${profile}`, list);
export const cachedMethods = (profile: string) => get<{ mode: string; type: string }[]>(`${K_METHODS}:${profile}`, []);
export const keepOutOrders = (profile: string, list: OutOrderLite[]) => put(`${K_OUT}:${profile}`, list);

function localOut(): LocalOut[] {
	return get<LocalOut[]>(K_LOCAL, []);
}

/** The orders out with drivers this cashier can settle now, without internet. */
export function offlineOutOrders(profile: string): OutOrderLite[] {
	const settled = new Set(
		pendingActions("driver_settle").flatMap((a) => ((a.args.invoices as string) ? JSON.parse(String(a.args.invoices)) : []).map((r: { name: string }) => r.name)),
	);
	for (const a of pendingActions("driver_return")) settled.add(String(a.args.invoice));
	const server = get<OutOrderLite[]>(`${K_OUT}:${profile}`, []).filter((o) => !settled.has(o.name));
	const mine = localOut()
		.filter((o) => (o.data.pos_profile === profile || !o.data.pos_profile) && !o.returned)
		.map(({ data, shift: _s, at, location: _l, returned: _r, ...o }) => ({
			...o,
			local: true,
			dispatched_at: String(data.xpos_dispatched_at || at || ""),
		}));
	return [...mine, ...server];
}

/** Send an order out with a (shop) driver without internet: kept on this computer. */
export function sendOutOffline(opts: {
	data: Record<string, unknown>;
	driver: CachedDriver;
	phone: string;
	address: string;
	location?: string;
	customer_name: string;
	grand_total: number;
	shift: string;
}): OutOrderLite {
	const list = localOut();
	// An outside driver takes the delivery fee from the customer: it comes off the bill (as online).
	const external = opts.driver.driver_type === "External";
	const fee = external ? Number(opts.data.pos_delivery_charges_rate) || 0 : 0;
	const extra: Record<string, unknown> = {};
	if (external) {
		// Kept, so an order sent up still out goes with its charge (the server takes it off itself).
		extra.xpos_saved_delivery = { name: opts.data.pos_delivery_charges || null, rate: fee };
		extra.pos_delivery_charges = null;
		extra.pos_delivery_charges_rate = 0;
		extra.xpos_driver_fee = fee;
	}
	const info = driverInfo(opts.driver.name);
	if (info) extra.xpos_driver_new = info;
	const n = (Number(localStorage.getItem("xpos_local_out_seq")) || 0) + 1;
	localStorage.setItem("xpos_local_out_seq", String(n));
	const order: LocalOut = {
		name: `OUT-${n}`,
		customer_name: opts.customer_name,
		phone: opts.phone,
		address: opts.address,
		driver: opts.driver.name,
		driver_name: opts.driver.driver_name,
		driver_fee: fee,
		grand_total: Math.round((opts.grand_total - fee) * 100) / 100,
		data: {
			...opts.data,
			...extra,
			xpos_order_type: "Delivery",
			xpos_contact_phone: opts.phone,
			xpos_delivery_address: opts.address,
			xpos_driver: opts.driver.name,
			xpos_dispatched_at: localNow(),
		},
		shift: opts.shift,
		at: localNow(),
		location: opts.location,
	};
	put(K_LOCAL, [...list, order]);
	return order;
}

/** The driver brought an order back without internet: an order sent out here is kept (it goes up
 *  and is marked returned when the internet is back); a server order is marked returned then. */
export function returnOffline(order: OutOrderLite, reason: string): void {
	if (order.local) {
		put(K_LOCAL, localOut().map((o) => (o.name === order.name ? { ...o, returned: reason } : o)));
		return;
	}
	queueAction({
		kind: "driver_return",
		method: "xpos.api.delivery.return_order",
		args: { invoice: order.name, reason },
		label: order.customer_name,
	});
}

/** The share of the drawer from settlements kept on this computer (by payment method). */
export function pendingSettlementTotals(localShift: string): Record<string, number> {
	const out: Record<string, number> = {};
	for (const a of pendingActions("driver_settle", localShift)) {
		for (const r of JSON.parse(String(a.args.invoices || "[]")) as { name: string; mode: string; amount?: number }[]) {
			out[r.mode] = (out[r.mode] || 0) + (Number(r.amount) || 0);
		}
	}
	return out;
}

/** Orders of the server settled here without internet (not settled on the server yet). */
export function pendingSettledOrders(localShift: string): { name: string; amount: number; driver: string; driver_name: string; customer?: string }[] {
	const out: { name: string; amount: number; driver: string; driver_name: string; customer?: string }[] = [];
	for (const a of pendingActions("driver_settle", localShift)) {
		const meta = JSON.parse(String(a.args.orders || "[]")) as { name: string; amount: number; driver: string; driver_name: string; customer?: string }[];
		const rows = JSON.parse(String(a.args.invoices || "[]")) as { name: string; amount?: number }[];
		for (const r of rows) out.push(meta.find((m) => m.name === r.name) || { name: r.name, amount: Number(r.amount) || 0, driver: "", driver_name: "" });
	}
	return out;
}

/** Settle the driver without internet. */
export async function settleOffline(
	orders: OutOrderLite[],
	modeOf: (name: string) => string,
	shift: string,
	profile: string,
): Promise<{ settled: number; cash: number }> {
	const local = localOut();
	const keep: LocalOut[] = [];
	const serverRows: { name: string; mode: string; amount: number }[] = [];
	let settled = 0;
	const chosen = new Set(orders.map((o) => o.name));
	for (const o of local) {
		if (!chosen.has(o.name)) {
			keep.push(o);
			continue;
		}
		// Becomes a paid sale on this computer, with the driver on it.
		const mode = modeOf(o.name);
		await window.electronAPI!.db.addPendingInvoice(
			JSON.parse(
				JSON.stringify({
					data: {
						...o.data,
						is_draft: false,
						pos_opening_shift_local_id: shift,
						payments: [{ mode_of_payment: mode, amount: o.grand_total }],
						xpos_delivery_status: "Settled",
						xpos_settled_at: localNow(),
					},
					customer_name: o.customer_name,
					grand_total: o.grand_total,
				}),
			),
		);
		settled++;
	}
	put(K_LOCAL, keep);
	for (const o of orders.filter((x) => !x.local)) serverRows.push({ name: o.name, mode: modeOf(o.name), amount: o.grand_total });
	if (serverRows.length) {
		// The orders themselves too (for this shift's report until the server has them settled).
		const meta = orders
			.filter((x) => !x.local)
			.map((o) => ({ name: o.name, amount: o.grand_total, driver: o.driver, driver_name: o.driver_name, customer: o.customer_name }));
		queueAction({
			kind: "driver_settle",
			method: "xpos.api.delivery.settle",
			args: { invoices: JSON.stringify(serverRows), pos_opening_shift: "", orders: JSON.stringify(meta) },
			local_shift: shift,
			amount: serverRows.reduce((s, r) => s + r.amount, 0),
		});
		settled += serverRows.length;
	}
	const cashMode = cachedMethods(profile).find((m) => m.type === "Cash")?.mode || "Cash";
	const cash = orders.filter((o) => modeOf(o.name) === cashMode).reduce((s, o) => s + o.grand_total, 0);
	return { settled, cash };
}

let pushing = false;
/** Internet back: orders still out (not settled) go to the server as orders out with the driver. */
export async function pushLocalOutOrders(): Promise<void> {
	if (pushing || !navigator.onLine) return;
	pushing = true;
	try {
		await pushLocalDrivers();
		const sent = new Set<string>();
		for (const o of localOut()) {
			const server = await window.electronAPI?.serverShiftName?.(o.shift).catch(() => null);
			if (!server) continue;
			const data = { ...o.data, pos_opening_shift: server } as Record<string, unknown>;
			// A customer added offline: wait until it is on the server, then use its real name.
			if (typeof data.customer === "string" && data.customer.startsWith("local_")) {
				const real = await window.electronAPI?.customerServerName?.(data.customer).catch(() => null);
				if (!real) continue;
				data.customer = real;
			}
			// A driver added here: once it is on the server.
			const driver = serverDriver(o.driver);
			if (!driver) continue;
			delete data.xpos_driver;
			delete data.xpos_dispatched_at;
			delete data.xpos_driver_new;
			const saved = data.xpos_saved_delivery as { name?: string | null; rate?: number } | undefined;
			if (saved?.name) {
				data.pos_delivery_charges = saved.name;
				data.pos_delivery_charges_rate = saved.rate || 0;
				delete data.xpos_driver_fee;
			}
			delete data.xpos_saved_delivery;
			try {
				const out = await call<{ name: string }>("xpos.api.delivery.send_with_driver", {
					data: JSON.stringify(data),
					driver,
					phone: o.phone,
					address: o.address,
					location: o.location || "",
				});
				sent.add(o.name);
				// Brought back while offline: now marked returned on the server (or later).
				if (o.returned && out?.name) {
					await call("xpos.api.delivery.return_order", { invoice: out.name, reason: o.returned }).catch(() =>
						queueAction({ kind: "driver_return", method: "xpos.api.delivery.return_order", args: { invoice: out.name, reason: o.returned }, label: o.customer_name }),
					);
				}
			} catch {
				/* next time */
			}
		}
		// Settled or sent out meanwhile stays as it is now.
		if (sent.size) put(K_LOCAL, localOut().filter((o) => !sent.has(o.name)));
	} finally {
		pushing = false;
	}
}

/** Keep this till's drivers, payment methods and orders out ready for when the internet drops. */
export async function primeDriverCache(profile: string | null | undefined): Promise<void> {
	if (!profile || !navigator.onLine) return;
	try {
		const [drivers, methods, out] = await Promise.all([
			call<CachedDriver[]>("xpos.api.delivery.get_drivers", { pos_profile: profile }),
			call<{ mode: string; type: string }[]>("xpos.api.delivery.get_payment_methods", { pos_profile: profile }),
			call<OutOrderLite[]>("xpos.api.delivery.get_out_orders", { pos_profile: profile }),
		]);
		keepDrivers(profile, drivers || []);
		keepMethods(profile, methods || []);
		keepOutOrders(profile, out || []);
		// The till's delivery zones (with no customer: the whole list) for offline delivery fees.
		const zones = await call<unknown[]>("xpos.api.offers.get_applicable_delivery_charges", {
			pos_profile: profile,
			company: "",
			customer: "",
		}).catch(() => null);
		if (zones && zones.length) localStorage.setItem(`xpos_delivery_charges:${profile}`, JSON.stringify(zones));
	} catch {
		/* delivery off, or offline: the last copy stays */
	}
}
