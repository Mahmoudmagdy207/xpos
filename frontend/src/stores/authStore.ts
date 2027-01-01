import { call } from "@/services/api";
import { isElectron, setActingUser } from "@/services/electronBridge";
import { loadPermissions, resetPermissions } from "@/services/userRights";
import { UserSession } from "@/types/pos.types";
import { defineStore } from "pinia";
import { ref, computed } from "vue";
import { isOnline, isNetworkError } from "@/utils";
import {
	clearSignedIn,
	currentOfflineUser,
	hasOfflineUser,
	markSignedIn,
	rememberLogin,
	verifyOffline,
} from "@/services/offlineLogin";

function friendlyMessage(err: unknown, fallback: string): string {
	if (isNetworkError(err)) return "Cannot reach the server. Check your connection and try again.";
	const message = err instanceof Error ? err.message : "";
	if (!message || message.includes("Traceback") || message.startsWith("__")) return fallback;
	return message;
}

export const useAuthStore = defineStore("auth", () => {
	const isLoading = ref(false);
	const isAuthenticated = ref(false);
	const user = ref<UserSession | null>(null);
	const error = ref("");
	const resetEmailSent = ref(false);
	/** Desktop: a kitchen-screen user, who only ever sees the kitchen screen. */
	const isKitchenUser = ref(false);
	/** The desktop user's role (Kitchen, Administrator for owners/managers, ...). */
	const posRole = ref("");
	const isOfflineAuth = ref(false);

	const userName = computed(() => user.value?.user || "Guest");
	const userEmail = computed(() => user.value?.user_email || "");
	const userFullName = computed(() => user.value?.user_fullname || "");
	const isGuest = computed(() => !user.value || user.value.user === "Guest");
	const isSystemManager = computed(() =>
		Boolean((window.xpos?.boot as Record<string, unknown> | undefined)?.xpos_is_system_manager),
	);
	const canManagePermissions = computed(() =>
		Boolean((window.xpos?.boot as Record<string, unknown> | undefined)?.xpos_can_manage_permissions),
	);

	async function checkAuth(): Promise<boolean> {
		try {
			isLoading.value = true;
			error.value = "";

			if (isElectron()) {
				return await checkOfflineAuth();
			}

			const response = await call("frappe.auth.get_logged_user");

			if (!response) {
				isAuthenticated.value = false;
				user.value = null;
				return false;
			}
			const loggedUser = response as string;

			if (loggedUser && loggedUser !== "Guest") {
				isAuthenticated.value = true;
				isOfflineAuth.value = false;
				if (window.xpos) {
					const bootUserInfo = xpos?.boot?.user_info[loggedUser] as any;
					user.value = {
						user: loggedUser,
						user_email: bootUserInfo?.user_email || loggedUser,
						user_fullname: bootUserInfo?.user_fullname || loggedUser,
						image: bootUserInfo?.image || "",
					};
				}
				if (user.value) markSignedIn(user.value);
				await loadPermissions(loggedUser);
				return true;
			}

			isAuthenticated.value = false;
			user.value = null;
			return false;
		} catch (err) {
			console.error("Auth check failed:", err);
			if (isAuthenticated.value && !isOnline()) {
				return true;
			}
			// No connection: a device that was signed in reopens into the POS as the same user.
			const saved = isNetworkError(err) || !isOnline() ? currentOfflineUser() : null;
			if (saved) {
				isAuthenticated.value = true;
				isOfflineAuth.value = true;
				user.value = saved;
				await loadPermissions(saved.user);
				return true;
			}
			isAuthenticated.value = false;
			user.value = null;
			return false;
		} finally {
			isLoading.value = false;
		}
	}

	async function checkOfflineAuth(): Promise<boolean> {
		try {
			const lastUser = await window.electronAPI!.db.getSetting("last_logged_user");
			if (!lastUser) return false;

			const posUser = (await window.electronAPI!.db.getPosUser(lastUser)) as Record<
				string,
				unknown
			> | null;
			if (!posUser || posUser.enabled === 0 || posUser.enabled === false) {
				return false;
			}
			// Local-only setup users (no company) must sign in again so the server-user rule applies.
			if (!posUser.company) {
				return false;
			}

			isAuthenticated.value = true;
			isOfflineAuth.value = true;
			isKitchenUser.value = posUser.role === "Kitchen";
			posRole.value = String(posUser.role || "");
			setActingUser((posUser.name as string) || lastUser);
			user.value = {
				// The account (e-mail), not the code typed at sign-in ("258"): every per-user list and
				// power on the till is kept by account.
				user: (posUser.name as string) || lastUser,
				user_email: (posUser.email as string) || lastUser,
				user_fullname: (posUser.full_name as string) || lastUser,
			};

			window
				.electronAPI!.startSyncEngine()
				.catch((err) => console.warn("[XPOS] startSyncEngine error:", err));

			await loadPermissions(lastUser);
			return true;
		} catch (err) {
			console.error("Offline auth check failed:", err);
			return false;
		}
	}

	async function login(username: string, password: string): Promise<boolean> {
		// Arabic keyboards and copy/paste add invisible direction marks and spaces around the
		// username ("User not found" although it is right): keep only the visible characters.
		username = String(username || "")
			.replace(/[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g, "")
			.trim();
		try {
			isLoading.value = true;
			error.value = "";

			if (isElectron()) {
				return await loginOffline(username, password);
			}

			await call("login", {
				usr: username,
				pwd: password,
			});

			isAuthenticated.value = true;
			isOfflineAuth.value = false;
			user.value = {
				user: username,
				user_email: username,
			};
			// Lets the same user sign in on this device later without a connection.
			rememberLogin(username, password, user.value).catch((e) =>
				console.warn("[XPOS] could not keep offline sign-in:", e),
			);

			await loadPermissions(username);
			return true;
		} catch (err) {
			if (isNetworkError(err) || !isOnline()) {
				const saved = await verifyOffline(username, password).catch(() => null);
				if (saved) {
					isAuthenticated.value = true;
					isOfflineAuth.value = true;
					user.value = saved;
					await loadPermissions(saved.user);
					return true;
				}
				error.value = hasOfflineUser(username)
					? "Invalid login credentials."
					: "No connection. Sign in once with the internet on this device, then it works offline.";
				return false;
			}
			console.error("Login failed:", err);
			error.value = friendlyMessage(err, "Invalid login credentials.");
			return false;
		} finally {
			isLoading.value = false;
		}
	}

	/** pbkdf2-sha256 check of a cashier PIN against the hash synced to this computer. */
	async function pinMatches(stored: string, pin: string): Promise<boolean> {
		const [iters, salt, digest] = stored.split("$");
		if (!iters || !salt || !digest || !globalThis.crypto?.subtle) return false;
		const bytes = new Uint8Array((salt.match(/../g) || []).map((h) => parseInt(h, 16)));
		const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(pin), "PBKDF2", false, ["deriveBits"]);
		const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: bytes, iterations: Number(iters) }, key, 256);
		return [...new Uint8Array(bits)].map((x) => x.toString(16).padStart(2, "0")).join("") === digest;
	}

	async function loginOffline(username: string, password: string): Promise<boolean> {
		try {
			const posUser = await window.electronAPI!.db.getPosUser(username);
			if (!posUser) {
				error.value = "User not found. Check your username.";
				return false;
			}

			const userData = posUser as Record<string, unknown>;
			if (userData.enabled !== undefined && !Number(userData.enabled)) {
				error.value = "This user is disabled. Sign in with your ERPNext user.";
				return false;
			}

			// The employee's 4-digit cashier PIN: checked here (works with or without internet).
			const pinOk = /^\d{4}$/.test(password) && !!userData.pin_hash && (await pinMatches(String(userData.pin_hash), password));
			// Same users and passwords as the web POS: ask the server first, and
			// fall back to the password cached on this device when offline.
			const server = pinOk ? { ok: true, name: String(userData.name || username) } : await window.electronAPI!.db.serverLogin(username, password);
			if (server.ok) {
				username = server.name || username;
			} else if (server.reason === "invalid") {
				error.value = "Invalid login credentials.";
				return false;
			} else if (server.reason === "disabled" || server.reason === "not_pos_user") {
				error.value = "This user is disabled. Sign in with your ERPNext user.";
				return false;
			} else {
				if (!userData.password_hash) {
					error.value =
						server.reason === "offline"
							? "No connection. Sign in once with the internet on this device, then it works offline."
							: "No password configured for this user.";
					return false;
				}
				const valid = await window.electronAPI!.db.verifyPassword(username, password);
				if (!valid) {
					// Offline: only the last password used on this computer works until the server is reachable.
					error.value =
						server.reason === "offline"
							? "No connection to the server. Use the last password you signed in with on this computer, or check the internet."
							: "Invalid password";
					return false;
				}
			}

			// Signed in with the employee code: from here on the account itself.
			username = String(userData.name || username);
			isAuthenticated.value = true;
			isOfflineAuth.value = true;
			isKitchenUser.value = userData.role === "Kitchen";
			posRole.value = String(userData.role || "");
			setActingUser((userData.name as string) || username);
			user.value = {
				user: username,
				user_email: (userData.email as string) || username,
				user_fullname: (userData.full_name as string) || username,
			};

			await window.electronAPI!.db.setSetting("last_logged_user", username, "auth");
			window
				.electronAPI!.startSyncEngine()
				.then((result) => {
					if (!result.success) {
						console.warn("[XPOS] Sync engine start failed:", result.error);
					}
				})
				.catch((err) => {
					console.warn("[XPOS] startSyncEngine error:", err);
				});

			await loadPermissions(username);
			return true;
		} catch (err) {
			console.error("Login failed:", err);
			error.value = friendlyMessage(err, "Could not sign in. Please try again.");
			return false;
		}
	}

	async function sendResetPasswordEmail(email: string): Promise<boolean> {
		try {
			isLoading.value = true;
			error.value = "";
			resetEmailSent.value = false;

			await call("frappe.core.doctype.user.user.reset_password", { user: email });

			resetEmailSent.value = true;
			return true;
		} catch (err) {
			console.error("Reset password failed:", err);
			error.value = friendlyMessage(err, "Failed to send reset email.");
			return false;
		} finally {
			isLoading.value = false;
		}
	}

	async function logout(): Promise<void> {
		try {
			isLoading.value = true;

			if (!isOfflineAuth.value) {
				await call("logout");
			}

			isAuthenticated.value = false;
			isOfflineAuth.value = false;
			user.value = null;
			isKitchenUser.value = false;
			posRole.value = "";
			setActingUser("");
			resetPermissions();
			clearSignedIn();

			if (isElectron()) {
				try {
					await window.electronAPI!.db.setSetting("last_logged_user", "", "auth");
				} catch {
					/* ignore */
				}
				window.location.hash = "#/login";
				window.location.reload();
			} else {
				window.location.href = "/xpos/login";
			}
		} catch (err) {
			console.error("Logout failed:", err);
		} finally {
			isLoading.value = false;
		}
	}

	function clearError(): void {
		error.value = "";
	}

	function $reset(): void {
		isLoading.value = false;
		isAuthenticated.value = false;
		isOfflineAuth.value = false;
		user.value = null;
		error.value = "";
		resetEmailSent.value = false;
		resetPermissions();
	}

	return {
		isKitchenUser,
		posRole,
		isLoading,
		isAuthenticated,
		isOfflineAuth,
		user,
		error,
		resetEmailSent,
		userName,
		userEmail,
		userFullName,
		isGuest,
		isSystemManager,
		canManagePermissions,
		checkAuth,
		login,
		sendResetPasswordEmail,
		logout,
		clearError,
		$reset,
	};
});
