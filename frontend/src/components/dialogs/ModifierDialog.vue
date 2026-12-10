<template>
	<Teleport to="body">
		<div
			v-if="open && item"
			class="fixed inset-0 z-[70] flex items-end justify-center bg-black/50 sm:items-center"
			role="dialog"
			aria-modal="true"
			data-testid="modifier-dialog"
			@click.self="emit('close')"
			@keydown.esc="emit('close')"
		>
			<div
				class="flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-2xl bg-card shadow-2xl sm:max-w-lg sm:rounded-2xl"
			>
				<header class="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
					<div class="min-w-0">
						<h2 class="truncate text-lg font-bold" dir="auto">
							{{ item.local_item_name || item.item_name }}
						</h2>
						<p class="text-sm text-muted-foreground">{{ money(item.rate || 0) }}</p>
					</div>
					<button
						class="rounded-full p-1.5 text-muted-foreground hover:bg-muted"
						:title="__('Close')"
						@click="emit('close')"
					>
						<X class="h-5 w-5" />
					</button>
				</header>

				<div class="min-h-0 flex-1 space-y-5 overflow-y-auto px-5 py-4">
					<section
						v-for="group in groups"
						:key="group.name"
						:data-testid="`modifier-group-${group.name}`"
					>
						<div class="mb-2 flex items-baseline justify-between gap-2">
							<h3 class="font-bold" dir="auto">{{ group.label }}</h3>
							<span
								class="text-xs font-medium"
								:class="
									invalid.includes(group.name) ? 'text-red-600' : 'text-muted-foreground'
								"
							>
								{{ ruleText(group) }}
							</span>
						</div>
						<div class="grid grid-cols-2 gap-2">
							<button
								v-for="option in group.options"
								:key="option.id"
								type="button"
								class="flex items-center justify-between gap-2 rounded-xl border-2 px-3 py-2.5 text-start transition-colors"
								:class="
									isSelected(group, option)
										? 'border-primary bg-primary/10 text-primary'
										: 'border-border hover:bg-muted'
								"
								data-testid="modifier-option"
								@click="toggle(group, option)"
							>
								<span class="flex min-w-0 items-center gap-2">
									<span
										class="flex h-4 w-4 shrink-0 items-center justify-center border-2"
										:class="[
											single(group) ? 'rounded-full' : 'rounded',
											isSelected(group, option)
												? 'border-primary bg-primary'
												: 'border-muted-foreground/40',
										]"
									>
										<Check
											v-if="isSelected(group, option)"
											class="h-3 w-3 text-primary-foreground"
										/>
									</span>
									<span class="truncate font-semibold" dir="auto">{{ option.label }}</span>
								</span>
								<span
									v-if="option.item && option.price"
									class="shrink-0 text-sm font-semibold"
									>+{{ money(option.price) }}</span
								>
							</button>
						</div>
					</section>
				</div>

				<footer class="border-t border-border px-5 py-3">
					<button
						class="flex w-full items-center justify-between rounded-xl bg-primary px-4 py-3 text-base font-bold text-primary-foreground shadow disabled:opacity-50"
						:disabled="invalid.length > 0"
						data-testid="modifier-confirm"
						@click="confirm"
					>
						<span>{{ __("Add to cart") }}</span>
						<span>{{ money(total) }}</span>
					</button>
				</footer>
			</div>
		</div>
	</Teleport>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Check, X } from "lucide-vue-next";
import { __ } from "@/lib/translate";
import { useMoney } from "@/composables/useMoney";
import type { POSItem } from "@/types/pos.types";
import {
	choicesExtra,
	choicesFromSelection,
	defaultSelection,
	validateChoices,
	type ModifierChoice,
	type ModifierGroup,
	type ModifierOption,
} from "@/services/restaurant";

const props = defineProps<{ open: boolean; item: POSItem | null; groups: ModifierGroup[] }>();
const emit = defineEmits<{ (e: "close"): void; (e: "confirm", choices: ModifierChoice[]): void }>();

const { money } = useMoney();
const selected = ref<Record<string, string[]>>({});

watch(
	() => [props.open, props.item?.item_code],
	() => {
		if (props.open) selected.value = defaultSelection(props.groups);
	},
	{ immediate: true },
);

const single = (group: ModifierGroup) => group.max === 1;
const isSelected = (group: ModifierGroup, option: ModifierOption) =>
	(selected.value[group.name] || []).includes(option.id);

function toggle(group: ModifierGroup, option: ModifierOption) {
	const current = selected.value[group.name] || [];
	let next: string[];
	if (current.includes(option.id)) {
		next = current.filter((id) => id !== option.id);
	} else if (single(group)) {
		next = [option.id];
	} else if (group.max && current.length >= group.max) {
		next = [...current.slice(1), option.id];
	} else {
		next = [...current, option.id];
	}
	selected.value = { ...selected.value, [group.name]: next };
}

function ruleText(group: ModifierGroup): string {
	if (group.min && group.max && group.min === group.max) {
		return group.min === 1 ? __("Required · choose 1") : __("Required · choose {0}", [group.min]);
	}
	if (group.min) return __("Required · at least {0}", [group.min]);
	if (group.max) return __("Optional · up to {0}", [group.max]);
	return __("Optional");
}

const invalid = computed(() => validateChoices(props.groups, selected.value));
const choices = computed(() => choicesFromSelection(props.groups, selected.value));
const total = computed(() => Number(props.item?.rate || 0) + choicesExtra(choices.value));

function confirm() {
	if (invalid.value.length) return;
	emit("confirm", choices.value);
}
</script>
