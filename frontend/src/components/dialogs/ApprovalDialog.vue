<template>
	<Dialog :open="open" @update:open="(v: boolean) => !v && emit('close')">
		<DialogContent class="max-w-sm" data-testid="approval-dialog">
			<DialogHeader>
				<DialogTitle class="flex items-center gap-2">🔐 {{ title }}</DialogTitle>
				<DialogDescription>{{ __("Someone with the power (given by the owner in Jobs) types their own user and password.") }}</DialogDescription>
			</DialogHeader>
			<form class="space-y-2" autocomplete="off" @submit.prevent="submit">
				<input v-model.trim="usr" class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm" dir="ltr" :placeholder="__('User (e-mail)')" autocomplete="off" />
				<input v-model="pwd" type="password" class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm" dir="ltr" :placeholder="__('Password')" autocomplete="new-password" />
				<input v-model.trim="reason" class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm" :placeholder="__('Reason')" />
				<p v-if="error" class="rounded bg-red-50 p-2 text-xs text-red-700">{{ error }}</p>
				<div class="flex gap-2 pt-1">
					<Button type="submit" class="flex-1" :disabled="busy || !usr || !pwd || !reason">
						<Loader2 v-if="busy" class="h-4 w-4 animate-spin" />
						{{ __("Approve") }}
					</Button>
					<Button type="button" variant="outline" @click="emit('close')">{{ __("Cancel") }}</Button>
				</div>
			</form>
		</DialogContent>
	</Dialog>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { Loader2 } from "lucide-vue-next";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { requestApproval, type Approval, type ApprovalAction } from "@/services/activeApproval";
import { usePosStore } from "@/stores/posStore";
import __ from "@/lib/translate";

const props = defineProps<{ open: boolean; action: ApprovalAction; invoice: string; title: string }>();
const emit = defineEmits<{ (e: "close"): void; (e: "approved", a: Approval): void }>();
const posStore = usePosStore();
const usr = ref("");
const pwd = ref("");
const reason = ref("");
const error = ref("");
const busy = ref(false);

watch(
	() => props.open,
	(o) => {
		if (o) {
			usr.value = pwd.value = reason.value = error.value = "";
		}
	},
);

async function submit() {
	error.value = "";
	busy.value = true;
	try {
		const a = await requestApproval(posStore.profileName || "", props.action, props.invoice, usr.value, pwd.value, reason.value);
		pwd.value = "";
		emit("approved", a);
	} catch (e) {
		error.value = e instanceof Error ? e.message : String(e);
	} finally {
		busy.value = false;
	}
}
</script>
