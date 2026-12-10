<template>
	<div
		class="fixed inset-0 z-[100] flex items-center justify-center overflow-y-auto bg-background/95 p-4 backdrop-blur"
		data-testid="device-gate"
		:data-reason="deviceGate.reason"
	>
		<div class="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-xl">
			<div class="mb-4 flex items-center gap-3">
				<div
					class="flex h-12 w-12 items-center justify-center rounded-full bg-amber-500/15 text-amber-600"
				>
					<Clock v-if="deviceGate.reason === 'hours'" class="h-6 w-6" />
					<ShieldAlert v-else class="h-6 w-6" />
				</div>
				<div>
					<h1 class="text-lg font-extrabold">
						{{
							deviceGate.reason === "hours"
								? __("The POS is closed now")
								: __("This device is not approved")
						}}
					</h1>
					<p class="text-sm text-muted-foreground">{{ deviceGate.message }}</p>
				</div>
			</div>

			<template v-if="deviceGate.reason === 'device'">
				<p
					v-if="status === 'Pending'"
					class="mb-3 rounded-lg bg-blue-500/10 px-3 py-2 text-sm text-blue-700"
					data-testid="device-pending"
				>
					{{
						__(
							"Approval requested. A manager can approve it from Restaurant → Settings → Devices, or right here.",
						)
					}}
				</p>
				<p
					v-else-if="status === 'Blocked'"
					class="mb-3 rounded-lg bg-red-500/10 px-3 py-2 text-sm text-red-700"
				>
					{{ __("A manager blocked this device.") }}
				</p>

				<label class="mb-3 block">
					<span class="mb-1 block text-sm font-medium">{{ __("Device name") }}</span>
					<input
						v-model="deviceName"
						class="w-full rounded-lg border border-border bg-background px-3 py-2.5"
						:placeholder="__('e.g. Front counter tablet')"
						data-testid="device-name"
					/>
				</label>

				<button
					v-if="status !== 'Pending' && status !== 'Blocked'"
					class="mb-5 w-full rounded-lg border border-border px-4 py-2.5 font-semibold hover:bg-muted disabled:opacity-50"
					:disabled="busy || !deviceName"
					data-testid="device-request"
					@click="requestApproval"
				>
					{{ __("Request approval") }}
				</button>

				<div class="rounded-xl border border-border p-4">
					<p class="mb-3 text-sm font-semibold">{{ __("Manager approves now") }}</p>
					<input
						v-model="manager"
						dir="ltr"
						autocomplete="off"
						class="mb-2 w-full rounded-lg border border-border bg-background px-3 py-2.5"
						:placeholder="__('Manager login')"
						data-testid="device-manager"
					/>
					<input
						v-model="password"
						dir="ltr"
						type="password"
						autocomplete="new-password"
						class="mb-3 w-full rounded-lg border border-border bg-background px-3 py-2.5"
						:placeholder="__('Manager password')"
						data-testid="device-manager-password"
						@keyup.enter="approveNow"
					/>
					<button
						class="w-full rounded-lg bg-primary px-4 py-2.5 font-bold text-primary-foreground disabled:opacity-50"
						:disabled="busy || !manager || !password || !deviceName"
						data-testid="device-approve"
						@click="approveNow"
					>
						<Loader2 v-if="busy" class="mx-auto h-5 w-5 animate-spin" />
						<span v-else>{{ __("Approve this device") }}</span>
					</button>
				</div>
			</template>

			<p
				v-if="error"
				class="mt-3 rounded-lg bg-red-500/10 px-3 py-2 text-sm text-red-700"
				data-testid="device-error"
			>
				{{ error }}
			</p>

			<div class="mt-5 flex gap-2">
				<button
					class="flex-1 rounded-lg border border-border px-4 py-2 text-sm hover:bg-muted"
					@click="reload"
				>
					{{ __("Check again") }}
				</button>
				<button
					class="flex-1 rounded-lg border border-border px-4 py-2 text-sm hover:bg-muted"
					@click="logout"
				>
					{{ __("Sign out") }}
				</button>
			</div>
			<p class="mt-4 text-center text-[11px] text-muted-foreground" dir="ltr">{{ shortId }}</p>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Clock, Loader2, ShieldAlert } from "lucide-vue-next";
import { call } from "@/services/api";
import { deviceGate, getDeviceId } from "@/services/device";
import __ from "@/lib/translate";

const deviceId = getDeviceId();
const shortId = computed(() => `#${deviceId.slice(0, 8)}`);
const status = ref("New");
const deviceName = ref("");
const manager = ref("");
const password = ref("");
const busy = ref(false);
const error = ref("");

async function loadStatus() {
	try {
		const res = (await call("xpos.xpos_restaurant.devices.device_status", { device_id: deviceId })) as {
			status: string;
		};
		status.value = res?.status || "New";
	} catch {
		/* keep what we have */
	}
}

async function requestApproval() {
	busy.value = true;
	error.value = "";
	try {
		const res = (await call("xpos.xpos_restaurant.devices.request_device_approval", {
			device_id: deviceId,
			device_name: deviceName.value,
		})) as { status: string };
		status.value = res?.status || "Pending";
	} catch (e) {
		error.value = (e as Error)?.message || String(e);
	} finally {
		busy.value = false;
	}
}

async function approveNow() {
	if (!manager.value || !password.value || !deviceName.value) return;
	busy.value = true;
	error.value = "";
	try {
		await call("xpos.xpos_restaurant.devices.approve_device_with_manager", {
			device_id: deviceId,
			device_name: deviceName.value,
			manager: manager.value,
			password: password.value,
		});
		window.location.reload();
	} catch (e) {
		error.value = (e as Error)?.message || String(e);
	} finally {
		password.value = "";
		busy.value = false;
	}
}

function reload() {
	window.location.reload();
}

async function logout() {
	try {
		await call("logout");
	} finally {
		window.location.href = "/xpos/login";
	}
}

onMounted(() => {
	if (deviceGate.reason === "device") void loadStatus();
});
</script>
