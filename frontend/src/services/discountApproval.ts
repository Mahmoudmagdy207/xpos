/**
 * Every discount on the cashier (on the whole order or on a line) needs someone the owner gave the
 * power in Jobs ("discount"). If the signed-in user has it, the discount goes on with their name;
 * otherwise the approver types their own user and password (checked on this computer without
 * internet). The approval covers this order only and travels with the sale, which records it.
 */
import { reactive } from "vue";
import { call } from "@/services/api";
import { isOnline } from "@/utils";
import { localNow } from "@/services/offlineActions";
import { fetchApprovers, type Approval } from "@/services/activeApproval";
import { useCartStore } from "@/stores/cartStore";
import { usePosStore } from "@/stores/posStore";
import { useAuthStore } from "@/stores/authStore";

/** The one approval box (mounted once, in the app). */
export const discountGate = reactive<{ open: boolean; resolve: ((a: Approval | null) => void) | null }>({
	open: false,
	resolve: null,
});

let asking: Promise<boolean> | null = null;

/** The signed-in user may give a discount without asking (kept on this computer for offline). */
export async function mayGiveDiscount(): Promise<boolean> {
	const profile = usePosStore().profileName || "";
	const user = useAuthStore().userName;
	if (!profile || !user || user === "Guest") return false;
	const res = await call<{ discount?: boolean }>("xpos.api.active_orders.get_my_powers", { pos_profile: profile, for_user: user }).catch(() => null);
	return !!res?.discount;
}

/** Keep the answers on this computer while online, so they work without internet. */
export function primeDiscountPowers(): void {
	const profile = usePosStore().profileName || "";
	if (!profile) return;
	void mayGiveDiscount();
	// Every approval list kept on this computer, so approving works the same without internet.
	for (const action of ["discount", "staff_cash", "edit", "service_remove"] as const) void fetchApprovers(profile, action).catch(() => undefined);
	void import("@/services/charges").then(({ loadCharges }) => loadCharges(profile));
	// Who may count the drawer / open all the invoices (checked here without internet).
	void call("xpos.api.restaurant.get_drawer_counters", { pos_profile: profile }).catch(() => undefined);
	void call("xpos.api.cashier_invoices.get_invoice_unlockers", { pos_profile: profile }).catch(() => undefined);
	// Who may return an order / make it free (from Jobs).
	void import("@/services/orderReturns").then(({ myReturnPowers, allRecipes }) => Promise.all([myReturnPowers(), allRecipes()])).catch(() => undefined);
}

/** True when this order may get a discount now (asks for approval when needed). */
export function ensureDiscountApproval(): Promise<boolean> {
	const cart = useCartStore();
	if (cart.discountApproval) return Promise.resolve(true);
	if (asking) return asking;
	asking = (async () => {
		try {
			if (await mayGiveDiscount()) {
				const auth = useAuthStore();
				cart.discountApproval = {
					approver: auth.userName,
					approver_name: auth.userFullName || auth.userName,
					reason: "",
					offline: !isOnline(),
					self: true,
					at: localNow(),
				};
				return true;
			}
			const a = await new Promise<Approval | null>((resolve) => {
				discountGate.resolve = resolve;
				discountGate.open = true;
			});
			if (a) cart.discountApproval = a;
			return !!a;
		} finally {
			asking = null;
		}
	})();
	return asking;
}

/** The approval box answered (or was closed). */
export function answerDiscountGate(a: Approval | null): void {
	const r = discountGate.resolve;
	discountGate.open = false;
	discountGate.resolve = null;
	r?.(a);
}

// ---------------------------------------------------------------- the dine-in service charge

/** The approval box for taking the service off an order (mounted once, in the app). */
export const serviceGate = reactive<{ open: boolean; resolve: ((a: Approval | null) => void) | null }>({ open: false, resolve: null });

async function mayRemoveService(): Promise<boolean> {
	const profile = usePosStore().profileName || "";
	const user = useAuthStore().userName;
	if (!profile || !user || user === "Guest") return false;
	const res = await call<{ service_remove?: boolean }>("xpos.api.active_orders.get_my_powers", { pos_profile: profile, for_user: user }).catch(() => null);
	return !!res?.service_remove;
}

/** Take the service off this order: by someone with the power (Jobs), or the signed-in user. */
export async function removeService(): Promise<boolean> {
	const cart = useCartStore();
	let a: Approval | null = null;
	if (await mayRemoveService()) {
		const auth = useAuthStore();
		a = { approver: auth.userName, approver_name: auth.userFullName || auth.userName, reason: "", offline: !isOnline(), self: true, at: localNow() };
	} else {
		a = await new Promise<Approval | null>((resolve) => {
			serviceGate.resolve = resolve;
			serviceGate.open = true;
		});
	}
	if (!a) return false;
	cart.serviceApproval = a;
	cart.serviceRemoved = true;
	return true;
}

export function answerServiceGate(a: Approval | null): void {
	const r = serviceGate.resolve;
	serviceGate.open = false;
	serviceGate.resolve = null;
	r?.(a);
}
