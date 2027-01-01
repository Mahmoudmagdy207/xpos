<template>
	<div ref="summaryRoot" class="shrink-0 border-t border-border bg-background px-4 py-4 space-y-3 dark:border-border">
		<div
			v-if="cartStore.pricingSource === 'offline'"
			class="flex items-center gap-1.5 text-[11px] text-amber-700 dark:text-amber-400"
		>
			<WifiOff class="w-3 h-3 shrink-0" />
			{{ __("Prices calculated offline, will be confirmed when the invoice syncs") }}
		</div>

		<div
			v-if="cartStore.repriceReview"
			role="alert"
			class="rounded-md border border-sky-300 bg-sky-50 px-3 py-2 text-[11px] text-sky-900 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-200 space-y-1.5"
		>
			<p class="font-semibold">{{ __("Prices changed - nothing was charged or saved") }}</p>
			<p>
				{{
					__(
						"The server priced this sale at {0}. Check the marked lines, then take payment again.",
						[money(cartStore.repriceReview.rounded_total || cartStore.repriceReview.grand_total)],
					)
				}}
			</p>
			<Button
				size="sm"
				variant="outline"
				class="h-7 text-[11px]"
				@click="cartStore.acknowledgeRepricing()"
			>
				{{ __("I have reviewed the new prices") }}
			</Button>
		</div>

		<div class="space-y-1.5">
			<div class="flex items-center justify-between text-sm">
				<span class="text-muted-foreground">{{ __("Subtotal") }}</span>
				<span class="font-medium text-foreground">
					{{ money(cartStore.subtotal) }}
				</span>
			</div>

			<div v-if="itemDiscountTotal > 0" class="flex items-center justify-between text-sm">
				<span class="text-muted-foreground flex items-center gap-1">
					<Percent class="w-3 h-3" /> {{ __("Item Discounts") }}
				</span>
				<span class="font-medium text-emerald-600 dark:text-emerald-400">
					-{{ money(itemDiscountTotal) }}
				</span>
			</div>

			<div v-if="cartStore.roundedOff > 0" class="flex items-center justify-between text-sm" data-testid="rounded-off">
				<span class="text-muted-foreground">{{ __("Rounded down for the customer") }}</span>
				<span class="font-medium text-emerald-600 dark:text-emerald-400">-{{ money(cartStore.roundedOff) }}</span>
			</div>

			<div v-if="cartStore.serviceRemoved && cartStore.effectiveOrderType === 'Dine In'" class="flex items-center justify-between text-xs text-muted-foreground">
				<span>🚫 {{ __("Service removed") }}<template v-if="cartStore.serviceApproval?.approver_name"> · {{ cartStore.serviceApproval.approver_name }}</template></span>
				<button class="underline" @click="cartStore.serviceRemoved = false; cartStore.serviceApproval = null">{{ __("Put it back") }}</button>
			</div>
			<template v-if="cartStore.calculatedTaxes.length > 0">
				<div
					v-for="(tax, idx) in cartStore.calculatedTaxes"
					:key="idx"
					class="flex items-center justify-between text-sm"
				>
					<span class="text-muted-foreground flex items-center gap-1">
						{{ tax.description }}
						<span v-if="tax.rate" class="text-xs text-muted-foreground/70"
							>({{ percent(tax.rate) }})</span
						>
						<span v-if="tax.included_in_print_rate" class="text-[10px] text-blue-500">{{
							__("incl.")
						}}</span>
						<button v-if="tax.service" class="ms-1 rounded px-1 text-xs text-red-600 hover:bg-red-50" :title="__('Remove the service charge')" data-testid="remove-service" @click="removeService()">✕</button>
					</span>
					<span
						class="font-medium"
						:class="
							tax.included_in_print_rate
								? 'text-blue-600 dark:text-blue-400'
								: 'text-foreground'
						"
					>
						{{ formatTaxAmount(tax.amount, tax.included_in_print_rate, money) }}
					</span>
				</div>
			</template>

			<div
				v-if="cartStore.offerItemDiscountTotal > 0"
				class="flex items-center justify-between text-sm"
			>
				<span class="text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
					<Ticket class="w-3 h-3" /> {{ __("Offer Discount") }}
				</span>
				<span class="font-medium text-emerald-600 dark:text-emerald-400">
					-{{ money(cartStore.offerItemDiscountTotal) }}
				</span>
			</div>

			<div
				v-if="cartStore.offerGrandTotalDiscountPct > 0"
				class="flex items-center justify-between text-sm"
			>
				<span class="text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
					<Ticket class="w-3 h-3" /> {{ __("Offer") }}
					<span class="text-xs">({{ percent(cartStore.offerGrandTotalDiscountPct) }})</span>
				</span>
				<span class="font-medium text-emerald-600 dark:text-emerald-400">
					-{{ money(grandTotalOfferDiscount) }}
				</span>
			</div>

			<div
				v-if="cartStore.discountPercentage > 0 || cartStore.discountAmount > 0"
				class="flex items-center justify-between text-sm"
			>
				<span class="text-muted-foreground flex items-center gap-1">
					<Tag class="w-3 h-3" />
					{{ __("Additional Discount") }}
					<span
						v-if="cartStore.discountPercentage > 0"
						class="text-xs text-emerald-600 dark:text-emerald-400"
					>
						({{ percent(cartStore.discountPercentage) }})
					</span>
				</span>
				<span class="font-medium text-emerald-600 dark:text-emerald-400">
					-{{ money(discountValue) }}
				</span>
			</div>

			<div
				v-if="cartStore.redeemLoyaltyPoints && cartStore.loyaltyAmount > 0"
				class="flex items-center justify-between text-sm"
			>
				<span class="text-violet-600 dark:text-violet-400 flex items-center gap-1">
					<Gift class="w-3.5 h-3.5" /> {{ __("Loyalty") }}
				</span>
				<span class="font-medium text-violet-600 dark:text-violet-400">
					-{{ money(cartStore.loyaltyAmount) }}
				</span>
			</div>

			<div v-if="cartStore.writeOffAmount > 0" class="flex items-center justify-between text-sm">
				<span class="text-muted-foreground">{{ __("Write Off") }}</span>
				<span class="font-medium text-amber-600 dark:text-amber-400">
					-{{ money(cartStore.writeOffAmount) }}
				</span>
			</div>

			<div v-if="cartStore.selectedDeliveryCharge" class="flex items-center justify-between text-sm">
				<span class="text-muted-foreground flex items-center gap-1">
					<Truck class="w-3 h-3" /> {{ cartStore.selectedDeliveryCharge.label }}
				</span>
				<span class="font-medium text-foreground">
					+{{ money(cartStore.selectedDeliveryCharge.rate) }}
				</span>
			</div>

			<Separator class="my-2!" />

			<div class="flex items-center justify-between">
				<span class="text-base font-bold text-foreground">{{ __("Total") }}</span>
				<span
					class="text-xl font-extrabold"
					:class="
						cartStore.isReturnMode
							? 'text-amber-600 dark:text-amber-400'
							: 'text-primary dark:text-primary'
					"
				>
					{{ cartStore.isReturnMode ? "-" : "" }}{{ money(Math.abs(cartStore.grandTotal)) }}
				</span>
			</div>
		</div>

		<div class="flex gap-2">
			<TooltipWrapper :content="__('Additional Discount')">
				<Button
					v-if="!cartStore.isReturnMode"
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2"
					:class="{
						'border-emerald-300 text-emerald-600 bg-emerald-50 dark:border-emerald-700 dark:text-emerald-400 dark:bg-emerald-900/20':
							hasDiscount,
					}"
					:disabled="cartStore.isEmpty"
					@click="showDiscount = !showDiscount"
				>
					<Tag class="w-4 h-4" />
				</Button>
			</TooltipWrapper>

			<TooltipWrapper :content="__('Coupon')">
				<Button
					v-if="posStore.allowCouponEntry"
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2"
					:class="{
						'border-violet-300 text-violet-600 bg-violet-50 dark:border-violet-700 dark:text-violet-400 dark:bg-violet-900/20':
							!!cartStore.appliedCoupon,
					}"
					:disabled="cartStore.isEmpty"
					@click="showCoupon = !showCoupon"
				>
					<Ticket class="w-4 h-4" />
				</Button>
			</TooltipWrapper>

			<TooltipWrapper v-if="canSellGiftCards" :content="__('Sell gift card')">
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2"
					data-testid="sell-gift-card"
					:disabled="!offlineStore.isOnline || (!cartStore.isEmpty && !cartStore.isGiftCardSale)"
					@click="showGiftCard = !showGiftCard"
				>
					<Gift class="w-4 h-4" />
				</Button>
			</TooltipWrapper>

			<TooltipWrapper v-if="Object.keys(cartStore.lockedQty).length && !cartStore.editApproval" :content="__('Edit the order (needs approval)')">
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2 border-amber-300 text-amber-700"
					data-testid="edit-active-order"
					@click="showEditApproval = true"
				>
					<Unlock class="w-4 h-4" />
				</Button>
			</TooltipWrapper>

			<TooltipWrapper :content="__('Active orders')">
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2"
					data-testid="active-orders"
					@click="cartStore.showActiveOrders = true"
				>
					<ListOrdered class="w-4 h-4" />
				</Button>
			</TooltipWrapper>

			<!-- No "send to kitchen" button: the kitchen prints when a dine-in / delivery order is placed
			     (Pay) and when a takeaway is paid. -->

			<TooltipWrapper v-if="isDeliveryOrder" :content="__('Out with a driver')">
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2 border-primary text-primary"
					:disabled="cartStore.isEmpty || dispatching"
					data-testid="dispatch-driver"
					@click="openDriverDialog"
				>
					<Loader2 v-if="dispatching" class="w-4 h-4 animate-spin" />
					<Bike v-else class="w-4 h-4" />
				</Button>
			</TooltipWrapper>
			<TooltipWrapper v-if="!isElectronApp" :content="__('Settle drivers')">
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2 dark:border-border dark:text-foreground"
					@click="showDriverSettle = true"
				>
					<HandCoins class="w-4 h-4" />
				</Button>
			</TooltipWrapper>
			<TooltipWrapper :content="__('Save as draft')">
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2 dark:border-border dark:text-foreground"
					:disabled="cartStore.isEmpty"
					data-testid="hold-order"
					@click="holdOrder"
				>
					<Clock class="w-4 h-4" />
				</Button>
			</TooltipWrapper>
			<TooltipWrapper :content="__('Restore draft')">
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2 dark:border-border dark:text-foreground"
					@click="cartStore.openDraftDialog()"
				>
					<FileText class="w-4 h-4" />
				</Button>
			</TooltipWrapper>
			<TooltipWrapper :content="__('Clear cart')">
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2 text-destructive hover:text-destructive dark:border-border"
					:disabled="cartStore.isEmpty"
					data-testid="clear-cart"
					@click="handleClearCart"
				>
					<Trash2 class="w-4 h-4" />
				</Button>
			</TooltipWrapper>
			<TooltipWrapper
				v-if="!cartStore.isReturnMode && posStore.useDeliveryCharges"
				:content="__('Delivery charge')"
			>
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2"
					:disabled="cartStore.isEmpty"
					:class="{
						'border-blue-300 text-blue-600 bg-blue-50 dark:border-blue-700 dark:text-blue-400 dark:bg-blue-900/20':
							!!cartStore.selectedDeliveryCharge,
					}"
					@click="toggleDelivery"
				>
					<Truck class="w-4 h-4" />
				</Button>
			</TooltipWrapper>
			<TooltipWrapper :content="__('Clear all discounts')">
				<Button
					variant="outline"
					size="lg"
					class="flex-1 min-w-0 px-2"
					:disabled="!hasAnyDiscount"
					:class="{
						'border-blue-300 text-blue-600 bg-blue-50 dark:border-blue-700 dark:text-blue-400 dark:bg-blue-900/20':
							!!cartStore.selectedDeliveryCharge,
					}"
					@click="clearAllDiscounts"
				>
					<X class="w-4 h-4" />
				</Button>
			</TooltipWrapper>
		</div>

		<transition name="slide-up">
			<div v-if="showDelivery" class="bg-muted rounded-lg p-3 space-y-2">
				<div class="flex items-center justify-between mb-1">
					<span class="text-xs font-semibold text-muted-foreground uppercase tracking-wide">{{
						__("Delivery Charges")
					}}</span>
					<button
						v-if="cartStore.selectedDeliveryCharge"
						class="text-xs text-destructive hover:underline"
						@click="cartStore.setDeliveryCharge(null)"
					>
						{{ __("Remove") }}
					</button>
				</div>
				<!-- The customer's saved addresses (or a new one): on the ticket for the driver. -->
				<button
					v-if="!isWalkInCustomer()"
					class="flex w-full items-start gap-2 rounded-md border px-2.5 py-1.5 text-start text-xs font-semibold"
					:class="cartStore.deliveryContact?.address ? 'border-emerald-300 bg-emerald-50 text-emerald-800' : 'border-border bg-background hover:border-blue-400'"
					data-testid="customer-address-btn"
					@click="showAddress = true"
				>
					🏠
					<span class="flex-1" dir="auto">{{ cartStore.deliveryContact?.address || (cartStore.customer as { xpos_delivery_address?: string } | null)?.xpos_delivery_address || __("Choose the delivery address") }}</span>
					<span class="text-primary">{{ __("Change") }}</span>
				</button>
				<!-- The customer's door on the map: picks the zone fee and prints the QR for the driver. -->
				<button
					class="flex w-full items-center gap-2 rounded-md border px-2.5 py-1.5 text-xs font-semibold"
					:class="cartStore.deliveryContact?.location ? 'border-emerald-300 bg-emerald-50 text-emerald-800' : 'border-border bg-background hover:border-blue-400'"
					data-testid="customer-location-btn"
					@click="showLocation = true"
				>
					📍 {{ cartStore.deliveryContact?.location ? __("Location set — change") : __("Customer's location on the map") }}
				</button>
				<div v-if="isLoadingDelivery" class="text-xs text-muted-foreground">
					{{ __("Loading...") }}
				</div>
				<div v-else-if="!availableDeliveryCharges.length" class="text-xs text-muted-foreground">
					{{ __("No delivery charges available for this profile") }}
				</div>
				<div v-else class="flex flex-wrap gap-2">
					<button
						v-for="charge in availableDeliveryCharges"
						:key="charge.name"
						@click="selectDeliveryCharge(charge)"
						class="px-2.5 py-1.5 rounded-md text-xs font-medium border transition-all"
						:class="
							cartStore.selectedDeliveryCharge?.name === charge.name
								? 'bg-blue-600 text-white border-blue-600'
								: 'bg-background border-border hover:border-blue-400 hover:text-blue-600'
						"
					>
						{{ charge.label }} &mdash; {{ money(charge.rate) }}
					</button>
				</div>
			</div>
		</transition>
		<transition name="slide-up">
			<div v-if="showDiscount" class="bg-muted rounded-lg p-3 space-y-2">
				<div class="flex items-center gap-2">
					<Button
						:variant="discountType === 'percentage' ? 'default' : 'outline'"
						size="sm"
						class="px-3"
						@click="discountType = 'percentage'"
					>
						%
					</Button>
					<Button
						:variant="discountType === 'amount' ? 'default' : 'outline'"
						size="sm"
						class="px-3"
						@click="discountType = 'amount'"
					>
						{{ posStore.currencySymbol }}
					</Button>
					<NumberInput
						v-model="discountInput"
						:min="0"
						:max="discountType === 'percentage' ? 100 : undefined"
						:precision="moneyPrecision"
						class="flex-1"
						:placeholder="
							discountType === 'percentage' ? __('Discount %') : __('Discount amount')
						"
						@change="applyDiscount"
					/>
				</div>
			</div>
		</transition>

		<transition name="slide-up">
			<div v-if="showGiftCard" class="bg-muted rounded-lg p-3 space-y-2">
				<div class="flex items-center gap-2">
					<NumberInput
						v-model="giftCardValue"
						:min="0"
						:precision="moneyPrecision"
						class="flex-1"
						data-testid="gift-card-value"
						:placeholder="__('Gift card value')"
						@keydown.enter="addGiftCard"
					/>
					<Button size="sm" :disabled="!(giftCardValue > 0)" @click="addGiftCard">
						{{ __("Add gift card") }}
					</Button>
				</div>
				<p class="text-xs text-muted-foreground">
					{{
						__(
							"A new code is printed when the sale is paid. Gift cards are sold on their own sale.",
						)
					}}
				</p>
			</div>
		</transition>

		<transition name="slide-up">
			<div v-if="showCoupon" class="bg-muted rounded-lg p-3 space-y-2">
				<div class="flex items-center gap-2">
					<Input
						v-model="couponInput"
						type="text"
						:placeholder="__('Enter coupon code...')"
						class="flex-1"
						@keydown.enter="applyCouponCode"
					/>
					<Button size="sm" :disabled="!couponInput || isApplyingCoupon" @click="applyCouponCode">
						<template v-if="isApplyingCoupon">
							<Loader2 class="w-4 h-4 animate-spin" />
						</template>
						<template v-else>{{ __("Apply") }}</template>
					</Button>
				</div>
				<p v-if="couponError" class="text-xs text-destructive">{{ couponError }}</p>
			</div>
		</transition>

		<Button
			size="xl"
			class="w-full font-bold tracking-wide shadow-lg"
			:class="
				cartStore.isReturnMode
					? 'bg-linear-to-r from-amber-500 to-amber-600 hover:from-amber-600 hover:to-amber-700 shadow-amber-500/25 text-white'
					: 'bg-linear-to-r from-primary to-primary/90 hover:from-primary/90 hover:to-primary/80 shadow-primary/25'
			"
			:disabled="cartStore.isEmpty || !cartStore.customer"
			@click="handleCheckout()"
		>
			<Wallet class="w-5 h-5" />
			{{ payButtonLabel }}
		</Button>
	</div>
	<DriverDialog
		:open="showDriverDialog"
		:busy="dispatching"
		:customer="cartStore.customer?.name"
		:customer-name="cartStore.customerName"
		:pos-profile="posStore.profileName"
		:initial="cartStore.deliveryContact"
		:has-notes="!!(cartStore.orderNotes || '').trim() || cartStore.items.some((i) => !!String(i.pos_notes || '').trim())"
		@close="showDriverDialog = false"
		@choose="dispatchWithDriver"
	/>
	<DriverSettleDialog :open="showDriverSettle" @close="showDriverSettle = false" />
	<CustomerAddressDialog
		:open="showAddress"
		:customer="cartStore.customer?.name || ''"
		:customer-name="cartStore.customerName"
		:pos-profile="posStore.profileName"
		@close="showAddress = false"
		@chosen="onAddressChosen"
	/>
	<CustomerLocationDialog
		:open="showLocation"
		:pos-profile="posStore.profileName"
		:initial="cartStore.deliveryContact?.location || ''"
		:customer="isWalkInCustomer() ? '' : cartStore.customer?.name"
		@close="showLocation = false"
		@picked="onLocationPicked"
	/>
	<ApprovalDialog
		:open="showEditApproval"
		action="edit"
		:invoice="cartStore.currentDraftName || ''"
		:title="__('Edit the active order')"
		@close="showEditApproval = false"
		@approved="onEditApproved"
	/>
</template>

<script setup lang="ts">
import { plainClone } from "@/services/dbBridge";
import { ref, computed, watch, onMounted, onBeforeUnmount } from "vue";
import { usePosStore } from "@/stores/posStore";
import { hasPermission } from "@/services/userRights";
import { useCartStore } from "@/stores/cartStore";
import { ensureDiscountApproval, removeService } from "@/services/discountApproval";
import { useAuthStore } from "@/stores/authStore";
import { useOfferStore } from "@/stores/offerStore";
import { call, isNetworkError, showSuccess, showError, showInfo } from "@/services/api";
import { __ } from "@/lib/translate";
import { isElectron } from "@/services/electronBridge";
import { isTabConflictError } from "@/utils";
import { useOfflineStore } from "@/stores/offlineStore";
import { usePrintInvoice } from "@/composables/usePrintInvoice";
import { Button } from "@/components/ui/button";
import { TooltipWrapper } from "@/components/ui/tooltip";
import { Input } from "@/components/ui/input";
import { NumberInput } from "@/components/ui/number-input";
import { Separator } from "@/components/ui/separator";
import {
	Tag,
	Ticket,
	Clock,
	Trash2,
	Wallet,
	Gift,
	Loader2,
	Percent,
	FileText,
	Truck,
	WifiOff,
	X,
	ChefHat,
	Bike,
	HandCoins,
	ListOrdered,
	Unlock,
} from "lucide-vue-next";
import DriverDialog, { type Driver } from "@/components/delivery/DriverDialog.vue";
import CustomerLocationDialog from "@/components/delivery/CustomerLocationDialog.vue";
import CustomerAddressDialog from "@/components/delivery/CustomerAddressDialog.vue";
import ApprovalDialog from "@/components/dialogs/ApprovalDialog.vue";
import DriverSettleDialog from "@/components/delivery/DriverSettleDialog.vue";
import type { DeliveryCharge } from "@/types/pos.types";
import { useMoney } from "@/composables/useMoney";
import { formatTaxAmount } from "@/utils/numberFormat";
import { kitchenEnabled, sendToKitchen, adoptSessionForDraft } from "@/services/kitchen";
import { isScheduledLater, showBefore, slotText } from "@/services/pickupSchedule";
import { receiptNumber } from "@/services/packing";
import { announceTable } from "@/services/lanTables";

const posStore = usePosStore();
const { money, moneyPrecision, percent } = useMoney();
const cartStore = useCartStore();
const authStore = useAuthStore();
const offerStore = useOfferStore();
const offlineStore = useOfflineStore();
const { printInvoice, printInvoiceLocal, printReceiptOffline } = usePrintInvoice();

// ---- Delivery: an order leaves unpaid with a driver; the cash comes in at settlement.
const isElectronApp = isElectron();
const isDeliveryOrder = computed(() => cartStore.effectiveOrderType === "Delivery");
const showDriverDialog = ref(false);
const showDriverSettle = ref(false);
const dispatching = ref(false);

function isWalkInCustomer(): boolean {
	const c = cartStore.customer?.name;
	return !c || c === (posStore.posProfile as Record<string, unknown> | null)?.customer;
}

// The cart is on the page twice (wide and narrow layouts): only the one shown answers the
// window events, or each order would be placed (and printed) twice.
const summaryRoot = ref<HTMLElement | null>(null);
const isShown = () => !!summaryRoot.value && summaryRoot.value.offsetParent !== null;

// The waiting-orders badge opens an order and asks for its driver.
const onOpenDriver = () => {
	if (!isShown()) return;
	if (isDeliveryOrder.value && !cartStore.isEmpty) openDriverDialog();
};
const onPlaceOrder = () => {
	if (isShown()) void placeOrder();
};
onMounted(() => {
	window.addEventListener("xpos:open-driver", onOpenDriver);
	window.addEventListener("xpos:place-order", onPlaceOrder);
});
onBeforeUnmount(() => {
	window.removeEventListener("xpos:open-driver", onOpenDriver);
	window.removeEventListener("xpos:place-order", onPlaceOrder);
});

function openDriverDialog() {
	if (
		posStore.useDeliveryCharges &&
		!cartStore.selectedDeliveryCharge &&
		!(cartStore.currentDraftName && cartStore.deliveryContact?.location)
	) {
		showError(__("Choose the delivery zone first."));
		showDelivery.value = true;
		void loadDeliveryCharges();
		return;
	}
	if (isWalkInCustomer()) {
		showError(__("Choose the customer (with phone and address) for a delivery order."));
		return;
	}
	showDriverDialog.value = true;
}

async function dispatchWithDriver(
	driver: Driver,
	contact: { phone: string; address: string; prepaid?: string; location?: string; printNotes?: boolean },
) {
	if (cartStore.isEmpty) return;
	driverNotes.value = !!contact.printNotes;
	if (!offlineStore.isOnline) {
		await dispatchOffline(driver, contact);
		return;
	}
	const profileName = posStore.profileName;
	const shiftName = posStore.posOpeningShift?.name || "";
	if (!profileName || !shiftName) {
		showError(__("No open shift found. Please open a shift first."));
		return;
	}
	dispatching.value = true;
	try {
		const data = cartStore.getInvoiceData(profileName, shiftName);
		if (!data.customer || data.customer === (posStore.posProfile as Record<string, unknown> | null)?.customer) {
			showError(__("Choose the customer (with phone and address) for a delivery order."));
			return;
		}
		const serverData = { ...data, xpos_order_type: "Delivery" } as Record<string, unknown>;
		if (serverData.pos_opening_shift && /^\d+$/.test(String(serverData.pos_opening_shift))) {
			const serverShift = isElectron()
				? await window.electronAPI?.serverShiftName?.(String(serverData.pos_opening_shift))
				: null;
			if (serverShift) serverData.pos_opening_shift = serverShift;
			else delete serverData.pos_opening_shift;
		}
		// One call: the order is saved and sent together, or nothing is saved.
		const heldRowId = cartStore.openLocalHeldId;
		const out = await call<DispatchSummary>("xpos.api.delivery.send_with_driver", {
			data: JSON.stringify(serverData),
			driver: driver.name,
			phone: contact.phone,
			address: contact.address,
			location: contact.location || "",
		});
		posStore.lastInvoiceName = out.name;
		// The order leaves now: the kitchen gets it with its number (like a paid sale).
		if (kitchenEnabled(posStore.posProfile)) await sendKitchenSilently(out.name);
		if (heldRowId && isElectron()) {
			await window.electronAPI?.db?.deletePendingInvoice(heldRowId).catch(() => undefined);
			cartStore.forgetOpenLocalHeld();
		}
		// Paid online before leaving (InstaPay, Vodafone Cash, Visa): settle it now; the driver collects nothing.
		if (contact.prepaid) {
			const shift = String(serverData.pos_opening_shift || "");
			if (shift) {
				await call("xpos.api.delivery.settle", {
					invoices: JSON.stringify([{ name: out.name, mode: contact.prepaid }]),
					pos_opening_shift: shift,
				});
				out.prepaid = contact.prepaid;
			}
		}
		showDriverDialog.value = false;
		(out as DispatchSummary).notes = cartStore.orderNotes || "";
		(out as DispatchSummary).print_notes = driverNotes.value;
		cartStore.clearAll();
		showSuccess(__("Out with {0}: {1}", [out.driver_name || driver.driver_name, out.name]));
		// The orders out kept on this computer stay current (closing / settling without internet).
		if (isElectron()) void import("@/services/offlineDrivers").then(({ primeDriverCache }) => primeDriverCache(profileName));
		void printDeliverySlip(out).catch(() => undefined); // in the background: the cashier goes on
	} catch (error: unknown) {
		showError(extractErrorMessage(error));
	} finally {
		dispatching.value = false;
	}
}

/** No internet (desktop): the order goes out with a shop driver and stays on this computer. */
async function dispatchOffline(driver: Driver, contact: { phone: string; address: string; prepaid?: string; location?: string }) {
	if (!isElectron() || !window.electronAPI?.db) {
		showError(__("Sending with a driver needs the internet."));
		return;
	}
	if (!contact.phone || !contact.address) {
		showError(__("A delivery order needs the customer's phone and address."));
		return;
	}
	const profileName = posStore.profileName;
	const shiftName = String(posStore.posOpeningShift?.name || "");
	if (!profileName || !shiftName) {
		showError(__("No open shift found. Please open a shift first."));
		return;
	}
	dispatching.value = true;
	try {
		const data = cartStore.getInvoiceData(profileName, shiftName) as unknown as Record<string, unknown>;
		if (!data.customer || data.customer === (posStore.posProfile as Record<string, unknown> | null)?.customer) {
			showError(__("Choose the customer (with phone and address) for a delivery order."));
			return;
		}
		const receipt = cartStore.getReceiptSnapshot("", authStore.userFullName) as unknown as Record<string, any>;
		const { sendOutOffline } = await import("@/services/offlineDrivers");
		delete data.modified;
		const heldRowId = cartStore.openLocalHeldId;
		const out = sendOutOffline({
			data,
			driver: driver as never,
			phone: contact.phone,
			address: contact.address,
			location: contact.location,
			customer_name: cartStore.customerName || String(data.customer),
			grand_total: cartStore.grandTotal || 0,
			shift: shiftName,
		});
		if (kitchenEnabled(posStore.posProfile)) await sendKitchenSilently(out.name);
		if (heldRowId) {
			await window.electronAPI.db.deletePendingInvoice(heldRowId).catch(() => undefined);
			cartStore.forgetOpenLocalHeld();
		}
		// Paid online before leaving: settled now (a paid sale on this computer); the driver collects nothing.
		if (contact.prepaid) {
			const { settleOffline } = await import("@/services/offlineDrivers");
			await settleOffline([out], () => contact.prepaid!, shiftName, profileName);
		}
		showDriverDialog.value = false;
		const orderNotes = cartStore.orderNotes || "";
		cartStore.clearAll();
		showSuccess(__("Out with {0}: {1}", [driver.driver_name, out.name]));
		const now = new Date();
		void printDeliverySlip({
			name: out.name,
			customer_name: out.customer_name,
			phone: contact.phone,
			address: contact.address,
			location: contact.location,
			driver_name: driver.driver_name,
			driver_fee: out.driver_fee || 0,
			grand_total: out.grand_total,
			prepaid: contact.prepaid || undefined,
			posting_date: now.toISOString().slice(0, 10),
			posting_time: now.toTimeString().slice(0, 8),
			items: (receipt.items || []).map((i: Record<string, any>) => ({ item_code: i.item_code, item_name: i.item_name, qty: Number(i.qty) || 0, rate: Number(i.rate) || 0, amount: Number(i.amount) || 0 })),
			taxes: (receipt.taxes || []).map((t: Record<string, any>) => ({ description: t.description, amount: Number(t.amount) || 0 })),
			net_total: Number(receipt.net_total) || out.grand_total,
			total_discount: Number(receipt.total_discount) || 0,
			notes: orderNotes,
			print_notes: driverNotes.value,
		}).catch(() => undefined);
	} catch (error: unknown) {
		showError(extractErrorMessage(error));
	} finally {
		dispatching.value = false;
	}
}

interface DispatchSummary {
	name: string;
	customer_name: string;
	phone?: string;
	address?: string;
	location?: string;
	zone?: string;
	driver_name?: string;
	driver_fee: number;
	grand_total: number;
	prepaid?: string;
	posting_date: string;
	posting_time: string;
	items: { item_code: string; item_name: string; qty: number; rate: number; amount: number }[];
	taxes: { description: string; amount: number }[];
	net_total: number;
	total_discount: number;
	/** The order's notes, printed only if the cashier ticked "print with the notes". */
	notes?: string;
	print_notes?: boolean;
}

async function printDeliverySlip(out: DispatchSummary) {
	const snapshot = {
		name: await receiptNumber(out.name, posStore.profileName || ""),
		posting_date: out.posting_date,
		posting_time: out.posting_time,
		is_return: false,
		cashier: String(authStoreUser() || ""),
		customer_name: out.customer_name,
		items: out.items,
		taxes: out.taxes.map((t) => ({ description: t.description, rate: 0, amount: t.amount, included_in_print_rate: false })),
		payments: out.prepaid ? [{ mode_of_payment: __(out.prepaid), amount: out.grand_total }] : [],
		subtotal: out.net_total,
		total_discount: out.total_discount,
		net_total: out.net_total,
		grand_total: out.grand_total,
		total_qty: out.items.reduce((s, i) => s + i.qty, 0),
		change: 0,
		notes: out.notes || "",
		// The notes on the driver's copy (it goes to the customer) only if the cashier ticked it.
		print_notes: !!out.print_notes,
		delivery: {
			phone: out.phone,
			address: out.address,
			location: out.location,
			zone: out.zone,
			driver: out.driver_name,
			driver_fee: out.driver_fee,
			unpaid: !out.prepaid,
		},
	} as unknown as Parameters<typeof printReceiptOffline>[0];
	const printed = await printReceiptOffline(snapshot);
	if (!printed && !isElectron()) await printInvoice(out.name);
}

function authStoreUser(): string {
	return (window.xpos?.boot as Record<string, unknown> | undefined)?.full_name as string || "";
}

const showDiscount = ref(false);
const showCoupon = ref(false);
const showGiftCard = ref(false);
const giftCardValue = ref(0);
const canSellGiftCards = computed(
	() => !!posStore.giftCards && !cartStore.isReturnMode && hasPermission("sell_gift_card"),
);

function addGiftCard() {
	const result = cartStore.addGiftCardLine(giftCardValue.value);
	if (!result.success) {
		showError(result.message || __("Could not add the gift card."));
		return;
	}
	giftCardValue.value = 0;
	showGiftCard.value = false;
}
const showDelivery = ref(false);
const showLocation = ref(false);
const showAddress = ref(false);
/** An address chosen / added: on this order (and its door picks the zone fee when it has one). */
async function onAddressChosen(a: { text: string; location: string; name: string }) {
	showAddress.value = false;
	cartStore.deliveryContact = {
		...(cartStore.deliveryContact || {}),
		phone: cartStore.deliveryContact?.phone || String(cartStore.customer?.mobile_no || ""),
		address: a.text,
		location: a.location || cartStore.deliveryContact?.location || "",
	};
	if (a.location) {
		const [lat, lng] = a.location.split(",").map(Number);
		const { loadZoneMaps, inside } = await import("@/services/zoneMap");
		const zone = (await loadZoneMaps(posStore.profileName).catch(() => [])).find((z) => inside(lat, lng, z.polygon));
		if (zone) {
			const charges = availableDeliveryCharges.value.length ? availableDeliveryCharges.value : await loadDeliveryCharges();
			const c = (charges || []).find((x) => x.name === zone.name);
			if (c) selectDeliveryCharge(c);
		} else showError(__("This place is outside the delivery areas."));
	}
}
/** The customer's door picked on the map: its zone's fee, the QR on the ticket, kept on the customer. */
async function onLocationPicked(location: string, zone: string) {
	showLocation.value = false;
	cartStore.deliveryContact = location || cartStore.deliveryContact?.phone || cartStore.deliveryContact?.address
		? { ...(cartStore.deliveryContact || {}), location }
		: null;
	if (zone) {
		const charges = availableDeliveryCharges.value.length ? availableDeliveryCharges.value : await loadDeliveryCharges();
		const c = (charges || []).find((x) => x.name === zone);
		if (c) selectDeliveryCharge(c);
	}
	const customer = cartStore.customer?.name;
	if (location && customer && !isWalkInCustomer()) {
		void call("xpos.api.zone_maps.save_customer_location", { customer, location }).catch(() => undefined);
	}
}
const isLoadingDelivery = ref(false);
const availableDeliveryCharges = ref<DeliveryCharge[]>([]);
const discountType = ref("percentage");
const discountInput = ref(0);
const couponInput = ref("");
const couponError = ref("");
const isApplyingCoupon = ref(false);

const hasDiscount = computed(() => cartStore.discountPercentage > 0 || cartStore.discountAmount > 0);

const grandTotalOfferDiscount = computed(() => {
	if (cartStore.offerGrandTotalDiscountPct <= 0) return 0;
	const baseTotal =
		cartStore.subtotal +
		cartStore.calculatedTaxes.filter((t) => !t.included_in_print_rate).reduce((s, t) => s + t.amount, 0) -
		cartStore.offerItemDiscountTotal;
	return (baseTotal * cartStore.offerGrandTotalDiscountPct) / 100;
});

const hasAnyDiscount = computed(
	() =>
		hasDiscount.value ||
		itemDiscountTotal.value > 0 ||
		cartStore.hasOffers ||
		cartStore.offerItemDiscountTotal > 0 ||
		cartStore.offerGrandTotalDiscountPct > 0,
);

function clearAllDiscounts() {
	cartStore.clearAllDiscounts();
	discountInput.value = 0;
	showDiscount.value = false;
	showCoupon.value = false;
}

function handleClearCart() {
	if (cartStore.isEmpty) return;
	window.dispatchEvent(new CustomEvent("xpos:clear-cart"));
}

const itemDiscountTotal = computed(() => {
	return cartStore.items.reduce((sum, item) => {
		const itemTotal = item.qty * item.rate;
		if (item.discount_percentage > 0) {
			return sum + Math.abs((itemTotal * item.discount_percentage) / 100);
		}
		return sum + Math.abs(item.discount_amount || 0);
	}, 0);
});

const discountValue = computed(() => {
	if (cartStore.discountPercentage > 0) {
		return (cartStore.subtotal * cartStore.discountPercentage) / 100;
	}
	return cartStore.discountAmount;
});

const payButtonLabel = computed(() => {
	if (cartStore.isEmpty) return __("Add items to pay");
	if (isDeliveryOrder.value && !cartStore.isReturnMode && !cartStore.hasAdditions()) return __("Delivery goes out with a driver 🛵");
	if (cartStore.isPickupOrder && !cartStore.isReturnMode && !cartStore.xposPlaced && isScheduledLater(cartStore.pickupAt, showBefore(posStore.posProfile as Record<string, unknown> | null)))
		return __("Keep it scheduled 🕒 ({0})", [slotText(cartStore.pickupAt)]);
	if (cartStore.isPickupOrder && !cartStore.isReturnMode && cartStore.hasAdditions()) return __("Send to the kitchen 🕒 (paid on pickup)");
	if (!cartStore.customer) return __("Select customer first");
	if (posStore.enableCashierSettlement && !cartStore.isReturnMode) return __("Send to Cashier");
	const amt = `${money(Math.abs(cartStore.grandTotal))}`;
	return cartStore.isReturnMode ? __("Process Return {0}", [amt]) : __("Pay {0}", [amt]);
});

function handleCheckout() {
	const type = cartStore.effectiveOrderType;
	if (!cartStore.isReturnMode && (type === "Dine In" || type === "Delivery" || cartStore.isPickupOrder)) {
		cartStore.openPaymentDialog(); // places the order, then pays it / sends it out
		return;
	}
	if (posStore.enableCashierSettlement && !cartStore.isReturnMode) {
		sendToCashier();
		return;
	}
	cartStore.openPaymentDialog();
}

async function applyDiscount() {
	// Every discount needs someone with the power (or the signed-in user has it).
	if ((discountInput.value || 0) > 0 && !(await ensureDiscountApproval())) {
		discountInput.value = 0;
		return;
	}
	cartStore.setDiscount(discountType.value as "percentage" | "amount", discountInput.value || 0);
}

async function loadDeliveryCharges(): Promise<DeliveryCharge[]> {
	if (!posStore.profileName || !posStore.companyName) {
		availableDeliveryCharges.value = [];
		return [];
	}

	isLoadingDelivery.value = true;
	try {
		const charges = await offerStore.fetchDeliveryCharges(
			posStore.profileName,
			posStore.companyName,
			cartStore.customer?.name || "",
		);
		availableDeliveryCharges.value = charges;
		return charges;
	} finally {
		isLoadingDelivery.value = false;
	}
}

function syncSelectedDeliveryCharge(charges: DeliveryCharge[]) {
	const currentCharge = cartStore.selectedDeliveryCharge;
	const matchingCharge = currentCharge
		? charges.find((charge) => charge.name === currentCharge.name)
		: undefined;

	if (matchingCharge) {
		cartStore.setDeliveryCharge(matchingCharge);
		return;
	}

	if (currentCharge) {
		cartStore.setDeliveryCharge(null);
		showInfo(
			__("Delivery charge {0} is no longer available and was removed.", [
				currentCharge.label || currentCharge.name,
			]),
		);
	}

	if (posStore.autoSetDeliveryCharges && charges.length > 0) {
		cartStore.setDeliveryCharge(charges[0]);
	}
}

async function syncAutoDeliveryCharge() {
	if (cartStore.isReturnMode || cartStore.isEmpty) {
		availableDeliveryCharges.value = [];
		cartStore.setDeliveryCharge(null);
		return;
	}

	if (!posStore.useDeliveryCharges) {
		availableDeliveryCharges.value = [];
		showDelivery.value = false;
		// A recalled order keeps the zone fee it came with (e.g. a web order).
		if (cartStore.selectedDeliveryCharge && !cartStore.currentDraftName) {
			cartStore.setDeliveryCharge(null);
			showInfo(__("Delivery charges are disabled for this POS Profile; the charge was removed."));
		}
		return;
	}

	if (!posStore.autoSetDeliveryCharges && !cartStore.selectedDeliveryCharge) {
		return;
	}

	const charges = await loadDeliveryCharges();
	syncSelectedDeliveryCharge(charges);
}

watch(
	[
		() => posStore.useDeliveryCharges,
		() => posStore.autoSetDeliveryCharges,
		() => posStore.profileName,
		() => posStore.companyName,
		() => cartStore.customer?.name || "",
		() => cartStore.isReturnMode,
		() => cartStore.isEmpty,
	],
	() => {
		void syncAutoDeliveryCharge();
	},
	{ immediate: true },
);

watch(
	() => cartStore.isEmpty,
	(empty) => {
		if (!empty) return;
		discountInput.value = 0;
		discountType.value = "percentage";
		couponInput.value = "";
		couponError.value = "";
		showDiscount.value = false;
		showCoupon.value = false;
		showDelivery.value = false;
	},
);

async function toggleDelivery() {
	showDelivery.value = !showDelivery.value;
	if (showDelivery.value) {
		const charges = await loadDeliveryCharges();
		syncSelectedDeliveryCharge(charges);
	}
}

function selectDeliveryCharge(charge: DeliveryCharge) {
	if (cartStore.selectedDeliveryCharge?.name === charge.name) {
		cartStore.setDeliveryCharge(null);
	} else {
		cartStore.setDeliveryCharge(charge);
	}
}

async function applyCouponCode() {
	if (!couponInput.value) return;
	isApplyingCoupon.value = true;
	couponError.value = "";

	try {
		if (offerStore.offers.length === 0) {
			await offerStore.fetchOffers(
				posStore.profileName,
				cartStore.items.map((i) => i.item_code),
				cartStore.customer?.name || "",
			);
		}

		const result = await offerStore.fetchCoupon(
			couponInput.value,
			cartStore.customer?.name || "",
			posStore.companyName,
		);
		if (cartStore.appliedCoupon) cartStore.removeCoupon();
		if (result.coupon) {
			const posOfferName = (result.coupon as Record<string, unknown>).pos_offer as string | undefined;
			const storeOffer = posOfferName
				? offerStore.offers.find((o) => o.name === posOfferName)
				: undefined;
			const linkedOffer = storeOffer || result.offer;
			if (linkedOffer) {
				(result.coupon as Record<string, unknown>)._offer = linkedOffer;
			}
			cartStore.applyCoupon(result.coupon);
			showCoupon.value = false;
			couponInput.value = "";
		} else {
			couponError.value = result.msg || __("Invalid or expired coupon code");
		}
	} catch (error) {
		couponError.value = __("Failed to validate coupon");
	} finally {
		isApplyingCoupon.value = false;
	}
}

function extractErrorMessage(error: unknown): string {
	if (!error) return __("Unknown error");
	if (typeof error === "string") return error;
	const err = error as Record<string, unknown>;
	if (err._server_messages) {
		try {
			const msgs = JSON.parse(err._server_messages as string);
			const parsed = typeof msgs === "string" ? [msgs] : msgs;
			return parsed
				.map((m: string) => {
					try {
						return JSON.parse(m).message || m;
					} catch {
						return m;
					}
				})
				.join(", ");
		} catch {
			/* fallthrough */
		}
	}
	if (err.message && typeof err.message === "string") return err.message;
	if (err.exc_type && typeof err.exc_type === "string") return err.exc_type;
	try {
		return JSON.stringify(error);
	} catch {
		return String(error);
	}
}

async function holdOrder() {
	await saveOpenOrder(false);
}

/**
 * Dine-in / delivery "Pay": the order is placed, not paid. The kitchen gets it (only what is new
 * on an order already placed), a priced bill prints on the cashier's printer, and the order waits
 * in the active orders until it is paid (dine-in) or goes out with a driver (delivery).
 */
async function placeOrder() {
	if (cartStore.isEmpty || placing.value) return;
	if (cartStore.isPickupOrder && isWalkInCustomer()) {
		showError(__("Choose the customer (name and phone) for a pickup order."));
		return;
	}
	if (isDeliveryOrder.value) {
		if (isWalkInCustomer()) {
			showError(__("Choose the customer (with phone and address) for a delivery order."));
			return;
		}
		if (
			posStore.useDeliveryCharges &&
			!cartStore.selectedDeliveryCharge &&
			!(cartStore.currentDraftName && cartStore.deliveryContact?.location)
		) {
			showError(__("Choose the delivery zone first."));
			showDelivery.value = true;
			void loadDeliveryCharges();
			return;
		}
	}
	// A pickup for later (nothing of it in the kitchen yet): kept as scheduled; it shows to the
	// cashier shortly before its time and goes to the kitchen then.
	if (cartStore.isPickupOrder && !cartStore.xposPlaced) {
		const before = showBefore(posStore.posProfile as Record<string, unknown> | null);
		if (isScheduledLater(cartStore.pickupAt, before)) {
			const due = new Date(Date.parse(cartStore.pickupAt.replace(" ", "T")) - before * 60_000);
			holdNote.value = __("Scheduled for {0}: it shows here at {1} to go to the kitchen.", [
				slotText(cartStore.pickupAt),
				due.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }),
			]);
			placing.value = true;
			try {
				await saveOpenOrder(false);
			} finally {
				placing.value = false;
				holdNote.value = "";
			}
			return;
		}
	}
	placing.value = true;
	try {
		await saveOpenOrder(true);
	} finally {
		placing.value = false;
	}
}
/** "Print with the notes" ticked in the driver dialog (for the copy that goes with the driver). */
const driverNotes = ref(false);
/** Said instead of "saved as draft" when a pickup is kept for later. */
const holdNote = ref("");
const placing = ref(false);
const showEditApproval = ref(false);
function onEditApproved(a: import("@/services/activeApproval").Approval) {
	showEditApproval.value = false;
	cartStore.unlockForEdit(a);
	showSuccess(__("Approved by {0}: you can lower or remove items now, then press Pay to save.", [a.approver_name]));
}

/** Hold (place = false) or place (place = true) the cart as an open order. */
async function saveOpenOrder(place: boolean) {
	if (cartStore.isEmpty) return;

	const profileName = posStore.profileName;
	const shiftName = posStore.posOpeningShift?.name || "";

	if (!profileName) {
		showError(__("POS Profile is not set. Please close and reopen the shift."));
		return;
	}

	if (!shiftName) {
		showError(__("No open shift found. Please open a shift first."));
		return;
	}

	try {
		const data = cartStore.getInvoiceData(profileName, shiftName);
		if (place || cartStore.xposPlaced) (data as unknown as Record<string, unknown>).xpos_placed = 1;
		if (!offlineStore.isOnline) delete (data as unknown as Record<string, unknown>).modified; // kept here: no stale check on upload
		if (!data.customer) {
			const bootCustomer = (window.xpos?.boot as Record<string, unknown>)?.sysdefaults as
				| Record<string, string>
				| undefined;
			data.customer = bootCustomer?.customer || "";
		}

		if (!data.customer) {
			showError(__("Please select a customer before holding the order."));
			return;
		}

		if (!data.items || data.items.length === 0) {
			showError(__("No items in cart to save."));
			return;
		}

		// An approved edit: what was taken off is recorded once the order is saved.
		const edit = cartStore.editApproval ? { approval: cartStore.editApproval, removed: cartStore.removedSinceEdit() } : null;
		const editedName = cartStore.currentDraftName || "";
		// Placed orders: the kitchen gets what is new now (the cart is still here to compare).
		const billSnapshot = place ? cartStore.getReceiptSnapshot(cartStore.currentDraftName || "", authStore.userFullName) : null;
		// An online order nobody took yet: taken on the server first (before the kitchen paper), so
		// two cashiers never take it twice; without internet it waits for the connection.
		if (place && cartStore.xposSource === "WhatsApp" && !cartStore.xposPlaced && cartStore.currentDraftName && !cartStore.openLocalHeldId) {
			if (!offlineStore.isOnline) {
				showError(__("An online order needs the internet to be taken. It waits until the connection is back."));
				return;
			}
			try {
				await call("xpos.api.delivery.claim_web_order", { name: cartStore.currentDraftName, pos_profile: profileName });
			} catch (error) {
				if (isNetworkError(error)) showError(__("An online order needs the internet to be taken. It waits until the connection is back."));
				else {
					showError(error instanceof Error ? error.message : String(error));
					cartStore.clearAll();
				}
				return;
			}
			cartStore.xposPlaced = true;
		}
		if (place && kitchenEnabled(posStore.posProfile)) await sendKitchenSilently();

		let savedName = "";
		// Desktop: online drafts go to the server like the web POS (so they can be recalled);
		// offline they wait in the local queue and sync as drafts.
		/** Kept on this computer (no internet): synced later as a draft. */
		const saveHere = async () => {
			const db = window.electronAPI?.db;
			if (!db) return;
			const record = plainClone({
				data: { ...data, is_draft: true, pos_opening_shift_local_id: shiftName },
				customer_name: cartStore.customerName || data.customer,
				grand_total: cartStore.grandTotal || 0,
			});
			// An order held on this computer and opened again is saved over itself (never lost,
			// never doubled).
			const sameRow = cartStore.openLocalHeldId;
			let rowId = sameRow;
			if (sameRow) {
				await db.updatePendingInvoice(sameRow, {
					data: JSON.stringify(record.data),
					customer_name: record.customer_name,
					grand_total: record.grand_total,
				});
			} else {
				rowId = Number((await db.addPendingInvoice(record))?.id || 0);
			}
			savedName = `LOCAL-HELD-${rowId}`;
			adoptSessionForDraft(data.name ? String(data.name) : savedName);
			if (data.xpos_table) {
				announceTable(String(data.xpos_table), "Occupied", savedName, cartStore.grandTotal, cartStore.customerName);
			}
			cartStore.forgetOpenLocalHeld();
			cartStore.clearAll();
			showSuccess(place ? __("Order placed (kept on this computer)") : holdNote.value || __("Order saved as draft locally"));
		};
		if (isElectron() && window.electronAPI?.db && !offlineStore.isOnline) {
			await saveHere();
		} else {
			const serverData = { ...data };
			if (serverData.pos_opening_shift && /^\d+$/.test(String(serverData.pos_opening_shift))) {
				// Desktop: a local shift id; use its server copy when it has synced.
				const serverShift = isElectron()
					? await window.electronAPI?.serverShiftName?.(String(serverData.pos_opening_shift))
					: null;
				if (serverShift) serverData.pos_opening_shift = serverShift;
				else delete serverData.pos_opening_shift;
			}
			if (offlineStore.isOnline) {
				let saved: { name: string } | undefined;
				try {
					saved = await call<{ name: string }>("xpos.api.invoices.save_draft_invoice", {
						data: JSON.stringify(serverData),
					});
				} catch (error) {
					// The connection dropped just now: kept on this computer instead (never lost).
					if (isElectron() && window.electronAPI?.db && isNetworkError(error)) {
						await saveHere();
						return;
					}
					throw error;
				}
				savedName = saved?.name || "";
				if (saved?.name) adoptSessionForDraft(saved.name);
				if (serverData.xpos_table) {
					announceTable(String(serverData.xpos_table), "Occupied", saved?.name, cartStore.grandTotal, cartStore.customerName);
				}
				cartStore.clearAll();
				showSuccess(place ? __("Order placed: it is in the active orders") : holdNote.value || __("Order saved as draft"));
			} else {
				await offlineStore.saveOffline(
					{ ...serverData, is_draft: true } as Parameters<typeof offlineStore.saveOffline>[0],
					cartStore.customerName || data.customer,
					cartStore.grandTotal || 0,
				);
				cartStore.clearAll();
				showSuccess(holdNote.value || __("No connection – draft saved offline"));
			}
		}
		// The customer's bill when the order goes to the kitchen: only when the branch asks for it
		// (else it prints once: when paid, or when it goes out with the driver).
		if (place && billSnapshot && (posStore.posProfile as Record<string, unknown> | null)?.xpos_bill_on_kitchen) {
			const snap = {
				...billSnapshot,
				name: await receiptNumber(billSnapshot.name || savedName, profileName),
				xpos_unpaid: true, // "not paid yet" on the paper
			} as typeof billSnapshot;
			void printReceiptOffline(snap).catch(() => undefined);
		}
		if (place) void import("@/services/activeOrders").then(({ refreshActiveOrders }) => refreshActiveOrders(profileName));
		if (edit) {
			const { recordEdit } = await import("@/services/activeApproval");
			recordEdit(profileName, editedName || savedName, edit.removed, edit.approval);
		}
	} catch (error: unknown) {
		if (handleTabConflict(error)) return;
		showError(__("Failed to save draft: {0}", [extractErrorMessage(error)]));
	}
}

const kitchenOn = computed(() => kitchenEnabled(posStore.posProfile) && !cartStore.isGiftCardSale);
const isSendingKitchen = ref(false);

function kitchenSendOptions() {
	return {
		profile: posStore.posProfile,
		cart: cartStore,
		cashier: authStore.userFullName,
	};
}

async function handleSendToKitchen() {
	if (isSendingKitchen.value || cartStore.isEmpty) return;
	isSendingKitchen.value = true;
	try {
		await sendToKitchen(kitchenSendOptions());
	} finally {
		isSendingKitchen.value = false;
	}
}

/** Draft saves still succeed when the kitchen send fails: the cashier can resend from the tab. */
async function sendKitchenSilently(invoice = "") {
	try {
		const orderNo = invoice ? await receiptNumber(invoice, posStore.profileName || "") : "";
		await sendToKitchen({ ...kitchenSendOptions(), silent: true, orderNo });
	} catch (error) {
		console.error("Kitchen send failed", error);
	}
}

function handleTabConflict(error: unknown): boolean {
	if (!isTabConflictError(error)) return false;

	showError(__("This tab was changed on another terminal. Reload it and try again."));
	cartStore.openDraftDialog();
	return true;
}

async function sendToCashier() {
	if (cartStore.isEmpty) return;

	const profileName = posStore.profileName;
	const shiftName = posStore.posOpeningShift?.name || "";

	if (!profileName) {
		showError(__("POS Profile is not set. Please close and reopen the shift."));
		return;
	}

	if (!shiftName) {
		showError(__("No open shift found. Please open a shift first."));
		return;
	}

	try {
		const data = cartStore.getInvoiceData(profileName, shiftName);
		data.pos_awaiting_settlement = true;

		if (!data.customer) {
			const bootCustomer = (window.xpos?.boot as Record<string, unknown>)?.sysdefaults as
				| Record<string, string>
				| undefined;
			data.customer = bootCustomer?.customer || "";
		}

		if (!data.customer) {
			showError(__("Please select a customer before sending to cashier."));
			return;
		}

		if (!data.items || data.items.length === 0) {
			showError(__("No items in cart to send."));
			return;
		}

		if (isElectron() && window.electronAPI?.db && !offlineStore.isOnline) {
			const result = await window.electronAPI.db.addPendingInvoice(plainClone({
				data: {
					...data,
					is_draft: true,
					pos_opening_shift_local_id: shiftName,
					receipt: cartStore.getReceiptSnapshot("", authStore.userFullName),
				},
				customer_name: cartStore.customerName || data.customer,
				grand_total: cartStore.grandTotal || 0,
			}));
			if (posStore.printBackupReceipt && result?.id) {
				await printInvoiceLocal(result.id);
			}
			cartStore.clearAll();
			showSuccess(__("Sent to cashier"));
		} else {
			const serverData = { ...data };
			if (serverData.pos_opening_shift && /^\d+$/.test(String(serverData.pos_opening_shift))) {
				// Desktop: a local shift id; use its server copy when it has synced.
				const serverShift = isElectron()
					? await window.electronAPI?.serverShiftName?.(String(serverData.pos_opening_shift))
					: null;
				if (serverShift) serverData.pos_opening_shift = serverShift;
				else delete serverData.pos_opening_shift;
			}
			if (offlineStore.isOnline) {
				const result = await call<{ name: string }>("xpos.api.invoices.save_draft_invoice", {
					data: JSON.stringify(serverData),
				});
				if (posStore.printBackupReceipt && result?.name) {
					await printInvoice(result.name);
				}
				cartStore.clearAll();
				showSuccess(__("Sent to cashier"));
			} else {
				await offlineStore.saveOffline(
					{ ...serverData, is_draft: true } as Parameters<typeof offlineStore.saveOffline>[0],
					cartStore.customerName || data.customer,
					cartStore.grandTotal || 0,
				);
				cartStore.clearAll();
				showSuccess(__("No connection – will sync to cashier when back online"));
			}
		}
	} catch (error: unknown) {
		if (handleTabConflict(error)) return;
		showError(__("Failed to send to cashier: {0}", [extractErrorMessage(error)]));
	}
}
</script>
