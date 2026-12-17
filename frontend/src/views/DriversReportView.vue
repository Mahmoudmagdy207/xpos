<template>
	<div class="h-dvh bg-muted/40">
		<DriverReportDialog :open="true" @close="close" />
	</div>
</template>

<script setup lang="ts">
// The drivers report as a page (shown in the ERPNext desk).
import { useRouter } from "vue-router";
import DriverReportDialog from "@/components/delivery/DriverReportDialog.vue";
import { isEmbedded } from "@/services/embed";

const router = useRouter();
const close = () => {
	if (!isEmbedded()) router.push("/reports");
};
</script>
