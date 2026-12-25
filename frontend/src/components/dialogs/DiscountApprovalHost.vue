<template>
	<ApprovalDialog
		:open="discountGate.open"
		action="discount"
		:invoice="cartStore.currentDraftName || ''"
		:title="__('Approve a discount')"
		@close="answerDiscountGate(null)"
		@approved="answerDiscountGate"
	/>
</template>

<script setup lang="ts">
import ApprovalDialog from "@/components/dialogs/ApprovalDialog.vue";
import { discountGate, answerDiscountGate } from "@/services/discountApproval";
import { useCartStore } from "@/stores/cartStore";
import __ from "@/lib/translate";

const cartStore = useCartStore();
</script>
