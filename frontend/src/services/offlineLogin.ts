/**
 * Offline sign-in for the web POS (browser, installed PWA, Android app).
 *
 * After a user signs in online once on this device, a salted PBKDF2 hash of their password and
 * their profile are kept on the device. With no connection the same user can then sign in again,
 * and a device that was signed in reopens straight into the POS. The password itself is never stored.
 */
import type { UserSession } from "@/types/pos.types";

const USERS_KEY = "xpos_offline_users";
const CURRENT_KEY = "xpos_offline_current";
const ITERATIONS = 150_000;
const MAX_AGE_DAYS = 30;

interface SavedUser {
	hash: string;
	salt: string;
	iterations: number;
	user: UserSession;
	savedAt: number;
}

type SavedUsers = Record<string, SavedUser>;

function storage(): Storage | null {
	try {
		return typeof localStorage !== "undefined" ? localStorage : null;
	} catch {
		return null;
	}
}

function readUsers(): SavedUsers {
	try {
		return JSON.parse(storage()?.getItem(USERS_KEY) || "{}") as SavedUsers;
	} catch {
		return {};
	}
}

function writeUsers(users: SavedUsers): void {
	try {
		storage()?.setItem(USERS_KEY, JSON.stringify(users));
	} catch {
		/* storage full or blocked: offline sign-in just stays unavailable */
	}
}

const toHex = (buf: ArrayBuffer) =>
	Array.from(new Uint8Array(buf))
		.map((b) => b.toString(16).padStart(2, "0"))
		.join("");

const fromHex = (hex: string) => new Uint8Array((hex.match(/.{2}/g) || []).map((h) => parseInt(h, 16)));

async function derive(password: string, salt: Uint8Array, iterations: number): Promise<string> {
	const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, [
		"deriveBits",
	]);
	const bits = await crypto.subtle.deriveBits(
		{ name: "PBKDF2", hash: "SHA-256", salt: salt as BufferSource, iterations },
		key,
		256,
	);
	return toHex(bits);
}

function keysFor(login: string, user: UserSession): string[] {
	return [login, user.user, user.user_email]
		.filter(Boolean)
		.map((k) => String(k).trim().toLowerCase());
}

export function offlineLoginSupported(): boolean {
	return typeof crypto !== "undefined" && !!crypto.subtle;
}

/** Remember a successful online sign-in (call with the password the user just typed). */
export async function rememberLogin(login: string, password: string, user: UserSession): Promise<void> {
	if (!offlineLoginSupported() || !password) return;
	const salt = crypto.getRandomValues(new Uint8Array(16));
	const entry: SavedUser = {
		hash: await derive(password, salt, ITERATIONS),
		salt: toHex(salt.buffer),
		iterations: ITERATIONS,
		user,
		savedAt: Date.now(),
	};
	const users = readUsers();
	for (const key of keysFor(login, user)) users[key] = entry;
	writeUsers(users);
	markSignedIn(user);
}

/** Check typed credentials against the saved hash. Returns the saved profile when they match. */
export async function verifyOffline(login: string, password: string): Promise<UserSession | null> {
	if (!offlineLoginSupported() || !login || !password) return null;
	const entry = readUsers()[login.trim().toLowerCase()];
	if (!entry) return null;
	if (Date.now() - entry.savedAt > MAX_AGE_DAYS * 86_400_000) return null;
	const hash = await derive(password, fromHex(entry.salt), entry.iterations || ITERATIONS);
	if (hash.length !== entry.hash.length) return null;
	let diff = 0;
	for (let i = 0; i < hash.length; i++) diff |= hash.charCodeAt(i) ^ entry.hash.charCodeAt(i);
	if (diff !== 0) return null;
	markSignedIn(entry.user);
	return entry.user;
}

export function hasOfflineUser(login: string): boolean {
	return !!readUsers()[login.trim().toLowerCase()];
}

/** The user this device is signed in as (kept until sign-out), for reopening without a connection. */
export function markSignedIn(user: UserSession): void {
	try {
		storage()?.setItem(CURRENT_KEY, JSON.stringify(user));
	} catch {
		/* ignore */
	}
}

export function currentOfflineUser(): UserSession | null {
	try {
		const raw = storage()?.getItem(CURRENT_KEY);
		return raw ? (JSON.parse(raw) as UserSession) : null;
	} catch {
		return null;
	}
}

export function clearSignedIn(): void {
	try {
		storage()?.removeItem(CURRENT_KEY);
	} catch {
		/* ignore */
	}
}
