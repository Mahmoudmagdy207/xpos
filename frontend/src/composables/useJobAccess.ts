// What the signed-in user's job (made by the owner) allows on the restaurant screens. Users
// without a job (owner, manager...) see everything here; the server still checks every call.
import { ref } from "vue";
import { call } from "@/services/api";

type Level = "none" | "view" | "edit";
interface Access {
	job: string | null;
	areas?: Record<string, Level>;
	sections?: Record<string, Level>;
}

const access = ref<Access | null>(null);
let loading: Promise<void> | null = null;

export function loadJobAccess(): Promise<void> {
	if (!loading) {
		loading = call<Access>("xpos.xpos_restaurant.access.my_access")
			.then((a) => {
				access.value = a || { job: null };
			})
			.catch(() => {
				access.value = { job: null };
			});
	}
	return loading;
}

function levelOf(key: string): Level {
	const a = access.value;
	if (!a || !a.job) return "edit";
	return a.areas?.[key] || a.sections?.[key] || "none";
}

/** true when the user may open (or, with edit, change) any of these parts. */
export function canDo(parts: string | string[] | undefined, edit = false): boolean {
	if (!parts) return true;
	const list = Array.isArray(parts) ? parts : [parts];
	return list.some((p) => {
		const l = levelOf(p);
		return edit ? l === "edit" : l !== "none";
	});
}

export function useJobAccess() {
	return { access, loadJobAccess, canDo };
}
