/**
 * The branch's dine-in service charge and tax (Other settings > Service and tax), kept on this
 * computer so a sale counts them the same without internet (the server adds the same lines).
 */
import { ref } from "vue";
import { call } from "@/services/api";

export interface Charges {
	service_enabled: number;
	service_rate: number;
	tax_enabled: number;
	tax_rate: number;
	service_label?: string;
	tax_label?: string;
}

export const charges = ref<Charges>({ service_enabled: 0, service_rate: 0, tax_enabled: 0, tax_rate: 0 });

export async function loadCharges(profile: string): Promise<void> {
	if (!profile) return;
	try {
		const c = await call<Charges>("xpos.api.charges.get_charges", { pos_profile: profile });
		if (c) charges.value = c;
	} catch {
		/* keeps the last known */
	}
}
