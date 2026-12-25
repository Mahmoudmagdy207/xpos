<template>
	<ApprovalDialog
		:open="discountGate.open"
		action="discount"
		:invoice="cartStore.currentDraftName || ''"
		:title="__('Approve a discount')"
		@close="answerDiscountGate(null)"
		@approved="answerDiscountGate"
	/>
	<ApprovalDialog
		:open="serviceGate.open"
		action="service_remove"
		:invoice="cartStore.currentDraftName || ''"
		:title="__('Remove the service charge')"
		@close="answerServiceGate(null)"
		@approved="answerServiceGate"
	/>
</template>

<script setup lang="ts">
import ApprovalDialog from "@/components/dialogs/ApprovalDialog.vue";
import { discountGate, answerDiscountGate, serviceGate, answerServiceGate } from "@/services/discountApproval";
import { useCartStore } from "@/stores/cartStore";
import __ from "@/lib/translate";

const cartStore = useCartStore();
</script>
