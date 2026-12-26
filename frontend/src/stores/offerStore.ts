import { defineStore } from "pinia";
import { ref, type Ref } from "vue";
import { call, isNetworkError } from "@/services/api";
import { cacheOffers, getCachedOffers } from "@/services/dbBridge";
import type { POSOffer, POSCoupon, GiftCoupon, DeliveryCharge } from "@/types/pos.types";
import { usePosStore } from "@/stores/posStore";
import __ from "@/lib/translate";

function couponErrorMessage(error: unknown): string {
	if (isNetworkError(error)) return __("Could not reach the server to validate the coupon");
	if (error instanceof Error && error.name === "Error" && error.message) return error.message;
	return __("Failed to validate coupon");
}

export const useOfferStore = defineStore("offers", () => {
	const offers = ref<POSOffer[]>([]);
	const isLoading = ref(false);

	const coupon = ref<POSCoupon | null>(null);
	const isLoadingCoupon = ref(false);

	const giftCoupons = ref<GiftCoupon[]>([]);

	const deliveryCharges = ref<DeliveryCharge[]>([]);

	async function fetchOffers(
		posProfile: string,
		itemCodes?: string[],
		customer?: string,
	): Promise<POSOffer[]> {
		isLoading.value = true;
		try {
			const result = await call<POSOffer[]>("xpos.api.offers.get_offers", {
				pos_profile: posProfile,
				item_codes: JSON.stringify(itemCodes || []),
				customer: customer || "",
			});
			offers.value = result || [];
			// Cached even when empty, so an offer that ended doesn't come back without internet.
			cacheOffers(posProfile, offers.value).catch(() => {});
			return offers.value;
		} catch (error) {
			if (isNetworkError(error)) {
				try {
					const cached = await getCachedOffers(posProfile);
					if (cached && cached.length > 0) {
						offers.value = cached as POSOffer[];
						return offers.value;
					}
				} catch {
					/* ignore */
				}
			}
			console.error("Error fetching offers:", error);
			return [];
		} finally {
			isLoading.value = false;
		}
	}

	async function fetchCoupon(
		couponCode: string,
		customer?: string,
		company?: string,
	): Promise<{ coupon: POSCoupon | null; offer?: Record<string, unknown> | null; msg?: string }> {
		isLoadingCoupon.value = true;
		try {
			const result = await call<{
				coupon: POSCoupon | null;
				offer?: Record<string, unknown> | null;
				msg?: string;
			}>("xpos.api.offers.get_pos_coupon", {
				coupon: couponCode,
				customer: customer || "",
				company: company || "",
			});
			coupon.value = result?.coupon ?? null;
			return result || { coupon: null };
		} catch (error) {
			console.error("Error fetching coupon:", error);
			coupon.value = null;
			return { coupon: null, msg: couponErrorMessage(error) };
		} finally {
			isLoadingCoupon.value = false;
		}
	}

	async function fetchGiftCoupons(customer?: string): Promise<GiftCoupon[]> {
		try {
			const result = await call<GiftCoupon[]>("xpos.api.offers.get_active_gift_coupons", {
				customer: customer || "",
			});
			giftCoupons.value = result || [];
			return giftCoupons.value;
		} catch (error) {
			console.error("Error fetching gift coupons:", error);
			return [];
		}
	}

	async function fetchDeliveryCharges(
		posProfile: string,
		company: string,
		customer?: string,
	): Promise<DeliveryCharge[]> {
		// The till's zones are kept on this computer, so a delivery fee can still be added offline.
		const key = `xpos_delivery_charges:${posProfile}`;
		const kept = (): DeliveryCharge[] => {
			try {
				const rows = JSON.parse(localStorage.getItem(key) || "[]") as (DeliveryCharge & { xpos_branch?: string; xpos_till_branch?: string; xpos_archived?: number })[];
				// Only this till's branch zones: the branch comes with each fee kept (or the till's own,
				// for a copy kept before that).
				const own = String((usePosStore().posProfile as Record<string, unknown> | null)?.xpos_branch || "");
				return rows.filter((c) => {
					const branch = c.xpos_till_branch || own;
					return !!branch && c.xpos_branch === branch && !c.xpos_archived;
				});
			} catch {
				return [];
			}
		};
		if (!navigator.onLine) {
			deliveryCharges.value = kept();
			return deliveryCharges.value;
		}
		try {
			const result = await call<DeliveryCharge[]>("xpos.api.offers.get_applicable_delivery_charges", {
				pos_profile: posProfile,
				company: company,
				customer: customer || "",
			});
			deliveryCharges.value = result || [];
			// The copy for offline follows every list the server gives (an emptied list too).
			{
				try {
					localStorage.setItem(key, JSON.stringify(deliveryCharges.value));
				} catch {
					/* storage full: online only */
				}
			}
			return deliveryCharges.value;
		} catch (error) {
			console.error("Error fetching delivery charges:", error);
			deliveryCharges.value = kept();
			return deliveryCharges.value;
		}
	}

	function clearOffers(): void {
		offers.value = [];
		coupon.value = null;
		giftCoupons.value = [];
		deliveryCharges.value = [];
	}

	return {
		offers,
		isLoading,
		coupon,
		isLoadingCoupon,
		giftCoupons,
		deliveryCharges,
		fetchOffers,
		fetchCoupon,
		fetchGiftCoupons,
		fetchDeliveryCharges,
		clearOffers,
	};
});
