<template>
	<div class="flex h-dvh flex-col overflow-hidden bg-muted/40 text-foreground">
		<header class="flex flex-none flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3">
			<div class="flex items-center gap-2 text-lg font-extrabold"><LayoutDashboard class="h-6 w-6 text-primary" /> {{ __("Control panel") }}</div>
			<select v-if="branches.length > 1" v-model="branch" class="field w-auto text-sm" @change="saveBranch">
				<option value="">{{ __("All branches") }}</option>
				<option v-for="b in branches" :key="b" :value="b">{{ b }}</option>
			</select>
			<div class="flex-1" />
			<router-link to="/pos" class="rounded-lg px-3 py-1.5 text-sm font-semibold text-primary no-underline hover:bg-primary/10">{{ __("Open the POS") }}</router-link>
			<a href="/app" class="rounded-lg px-3 py-1.5 text-sm text-muted-foreground no-underline hover:bg-muted">ERPNext</a>
		</header>

		<main class="flex-1 overflow-y-auto p-4">
			<p v-if="!allowed" class="mx-auto max-w-lg rounded-lg bg-red-50 p-4 text-center text-red-700">{{ __("Only a manager can open the control panel.") }}</p>
			<div v-else class="mx-auto grid max-w-5xl gap-3 sm:grid-cols-2 lg:grid-cols-3">
				<button v-for="c in cards" :key="c.title" class="rounded-2xl border bg-card p-5 text-start shadow-sm transition hover:border-primary hover:shadow-md" @click="c.go()">
					<div class="text-3xl">{{ c.icon }}</div>
					<div class="mt-2 text-base font-bold">{{ __(c.title) }}</div>
					<div class="mt-1 text-sm text-muted-foreground">{{ __(c.text) }}</div>
				</button>
			</div>
			<DriverReportDialog :open="showDrivers" @close="showDrivers = false" />
		</main>
	</div>
</template>

<script setup lang="ts">
// The owner's and managers' easy screen (also on the Frappe apps page): every branch in one place.
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { LayoutDashboard } from "lucide-vue-next";
import DriverReportDialog from "@/components/delivery/DriverReportDialog.vue";
import { call } from "@/services/api";
import { hasPermission } from "@/services/userRights";
import { useAuthStore } from "@/stores/authStore";
import { __ } from "@/lib/translate";

const router = useRouter();
const authStore = useAuthStore();
const allowed = computed(() => hasPermission("view_expected_amount") || authStore.isSystemManager);
const showDrivers = ref(false);
const BRANCH_KEY = "xpos_admin_branch";
const branch = ref(localStorage.getItem(BRANCH_KEY) || "");
const branches = ref<string[]>([]);
const saveBranch = () => localStorage.setItem(BRANCH_KEY, branch.value);
const desk = (path: string) => () => window.open(path, "_blank");

const cards = [
	{ icon: "👥", title: "Staff", text: "Attendance today, overtime to approve, the month and salaries.", go: () => router.push("/staff") },
	{ icon: "🛵", title: "Drivers report", text: "Orders, money and timing per driver.", go: () => (showDrivers.value = true) },
	{ icon: "📊", title: "Reports", text: "Sales, items, shifts and more.", go: () => router.push("/reports") },
	{ icon: "💵", title: "Count the Drawer", text: "Count the cash in any open shift.", go: () => router.push("/drawer-count") },
	{ icon: "📍", title: "Delivery zones", text: "Where you deliver, the fee and the minimum order.", go: () => router.push("/delivery-zones") },
	{ icon: "🧾", title: "Receipt Design", text: "Logo, text and what the receipt shows.", go: () => router.push("/receipt-design") },
	{ icon: "🍔", title: "Menu items", text: "Items, prices, photos and recipes.", go: desk("/app/item") },
	{ icon: "🏪", title: "Branches", text: "Branches and the attendance location.", go: desk("/app/branch") },
	{ icon: "💻", title: "Devices", text: "Approve or block tills and phones.", go: desk("/app/pos-device") },
];

onMounted(async () => {
	try {
		branches.value = (await call<string[]>("xpos.api.staff.get_branches")) || [];
	} catch {
		branches.value = [];
	}
});
</script>

<style scoped>
.field { border: 1px solid hsl(var(--border)); border-radius: 8px; background: hsl(var(--background)); padding: 6px 10px; font-size: 14px; }
</style>
