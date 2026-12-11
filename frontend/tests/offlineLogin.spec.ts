import { describe, it, expect, beforeEach } from "vitest";
import {
	rememberLogin,
	verifyOffline,
	currentOfflineUser,
	clearSignedIn,
	hasOfflineUser,
} from "@/services/offlineLogin";

const user = { user: "cashier1@kak.local", user_email: "cashier1@kak.local", user_fullname: "كاشير" };

describe("offline sign-in", () => {
	beforeEach(() => localStorage.clear());

	it("accepts the remembered password and rejects others", async () => {
		await rememberLogin("Cashier1@kak.local", "s3cret-pass", user);
		expect(hasOfflineUser("cashier1@kak.local")).toBe(true);
		expect(await verifyOffline("cashier1@kak.local", "wrong")).toBeNull();
		expect((await verifyOffline("CASHIER1@kak.local", "s3cret-pass"))?.user).toBe(user.user);
	});

	it("never stores the password itself", async () => {
		await rememberLogin("cashier1@kak.local", "s3cret-pass", user);
		expect(JSON.stringify(localStorage)).not.toContain("s3cret-pass");
	});

	it("keeps the signed-in user until sign-out", async () => {
		await rememberLogin("cashier1@kak.local", "s3cret-pass", user);
		expect(currentOfflineUser()?.user).toBe(user.user);
		clearSignedIn();
		expect(currentOfflineUser()).toBeNull();
	});

	it("knows nobody before a first online sign-in", async () => {
		expect(await verifyOffline("someone", "x")).toBeNull();
	});
});
