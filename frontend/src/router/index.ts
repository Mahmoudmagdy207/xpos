import { reportsClosed } from "@/services/cashierRules";
import { deviceRole } from "@/services/lanScreens";
import { EMBED_ROUTES, initEmbed, isEmbedded } from "@/services/embed";
initEmbed();
import {
	createRouter,
	createWebHistory,
	createWebHashHistory,
	type Router,
	type RouteRecordRaw,
} from "vue-router";
import { useAuthStore } from "@/stores/authStore";
import { isElectron } from "@/services/electronBridge";
import routes from "./routes";
import { usePosStore } from "@/stores/posStore";

const history = isElectron() ? createWebHashHistory() : createWebHistory("/xpos");

export const router: Router = createRouter({
	history,
	routes,
});

let _firstRunChecked = false;
let _isFirstRun = false;

async function checkFirstRun(): Promise<boolean> {
	if (_firstRunChecked) return _isFirstRun;
	if (!isElectron()) {
		_firstRunChecked = true;
		_isFirstRun = false;
		return false;
	}
	try {
		_isFirstRun = await window.electronAPI!.isFirstRun();
	} catch {
		_isFirstRun = true;
	}
	_firstRunChecked = true;
	return _isFirstRun;
}

export function markSetupComplete(): void {
	_isFirstRun = false;
	_firstRunChecked = true;
}

router.beforeEach(async (to, _from, next) => {
	const firstRun = await checkFirstRun();
	if (firstRun && to.meta.isSetupPage !== true) {
		next({ name: "setup" });
		return;
	}
	if (!firstRun && to.meta.isSetupPage === true) {
		next({ name: "login" });
		return;
	}
	if (to.meta.isSetupPage === true) {
		next();
		return;
	}

	const authStore = useAuthStore();
	const posStore = usePosStore();

	if (!authStore.isAuthenticated && !authStore.isLoading) {
		await authStore.checkAuth();
	}

	const requiresAuth = to.meta.requiresAuth !== false;
	const isAuthPage = to.meta.isAuthPage === true;

	if (requiresAuth && !authStore.isAuthenticated) {
		next({
			name: "login",
			query: { redirect: to.fullPath },
		});
		return;
	}

	if (isAuthPage && authStore.isAuthenticated) {
		next({ name: isElectron() && authStore.isKitchenUser ? "kitchen" : "pos" });
		return;
	}

	// Desktop app made a kitchen / packing screen: only that screen, whoever signs in.
	const screenKind = isElectron() ? deviceRole().kind : "";
	if (screenKind && authStore.isAuthenticated && !isAuthPage) {
		// Only the kitchen / packing people (and the owner or a manager, to set it up) sign in here.
		if (!authStore.isKitchenUser && authStore.posRole !== "Administrator") {
			await authStore.logout();
			const { showError } = await import("@/services/api");
			const { __ } = await import("@/lib/translate");
			showError(__("This computer is a kitchen screen: sign in with a kitchen user."));
			next({ name: "login" });
			return;
		}
		const want = screenKind === "Packing" ? "packing" : "kitchen";
		if (to.name !== want) {
			next({ name: want });
			return;
		}
		next();
		return;
	}

	// Desktop app: the kitchen user sees only the kitchen screen, and only the kitchen user sees it.
	if (isElectron() && authStore.isAuthenticated && !isAuthPage) {
		if (authStore.isKitchenUser && to.name !== "kitchen" && to.name !== "packing") {
			next({ name: "kitchen" });
			return;
		}
		if (!authStore.isKitchenUser && (to.name === "kitchen" || to.name === "packing")) {
			next({ name: "pos" });
			return;
		}
	}

	// The branch closed the reports on the cashier.
	if (String(to.path).startsWith("/reports") && reportsClosed()) {
		next(false);
		return;
	}

	// Inside the ERPNext desk: only the manager screen that was opened, never the POS.
	if (isEmbedded() && !EMBED_ROUTES.has(String(to.name))) {
		next(false);
		return;
	}

	if (to.name === "settings" && !isElectron()) {
		next({ name: "pos" });
		return;
	}
	if (to.name === "cashier" && (!posStore.enableCashierSettlement || !posStore.isCashier)) {
		next({ name: "pos" });
		return;
	}
	if (to.meta.requiresAdmin === true && (isElectron() || !authStore.canManagePermissions)) {
		// Inside the desk the POS never opens in place of a screen this user can't use.
		if (isEmbedded()) next(false);
		else next({ name: "pos" });
		return;
	}

	if (to.meta.title) {
		document.title = `${to.meta.title} | X POS`;
	}

	next();
});
