import { describe, expect, it, vi } from "vitest";

describe("storage mirror (desktop)", () => {
	it("restores missing values, mirrors writes / removals, and logs nothing when equal", async () => {
		vi.useFakeTimers();
		const db: Record<string, string> = { xpos_offline_actions: '[{"id":"a"}]', kept: "db" };
		const writes: { k: string; v: string | null }[][] = [];
		(window as unknown as { electronAPI: unknown }).electronAPI = {
			kv: {
				all: async () => ({ ...db }),
				write: async (ops: { k: string; v: string | null }[]) => {
					writes.push(ops);
					for (const o of ops) {
						if (o.v === null) delete db[o.k];
						else db[o.k] = o.v;
					}
				},
			},
			db: { logWarning: async () => undefined },
		};
		localStorage.clear();
		localStorage.setItem("kept", "browser");
		localStorage.setItem("only_browser", "1");

		const { startStorageMirror } = await import("@/services/storageMirror");
		await startStorageMirror();

		// Phase 2: the database is the reference (missing values come back, others are replaced).
		expect(localStorage.getItem("xpos_offline_actions")).toBe('[{"id":"a"}]');
		expect(localStorage.getItem("kept")).toBe("db");

		localStorage.setItem("new_key", "x");
		localStorage.removeItem("only_browser");
		await vi.advanceTimersByTimeAsync(600);

		expect(db.new_key).toBe("x");
		expect(db.kept).toBe("db");
		expect(db.only_browser).toBeUndefined();
		expect(writes.length).toBeGreaterThan(0);
		vi.useRealTimers();
	});
});

describe("storage mirror phase 2", () => {
	it("the database wins on start, except a value changed here and not confirmed", async () => {
		vi.resetModules();
		const db: Record<string, string> = { a: "db-a", b: "db-b" };
		(window as unknown as { electronAPI: unknown }).electronAPI = {
			kv: {
				all: async () => ({ ...db }),
				write: async (ops: { k: string; v: string | null }[]) => {
					for (const o of ops) {
						if (o.v === null) delete db[o.k];
						else db[o.k] = o.v;
					}
				},
			},
			db: { logWarning: async () => undefined },
		};
		localStorage.clear();
		localStorage.setItem("a", "browser-a");
		localStorage.setItem("b", "browser-b-new");
		localStorage.setItem("__xpos_mirror_dirty", JSON.stringify(["b"]));
		const { startStorageMirror } = await import("@/services/storageMirror");
		await startStorageMirror();
		expect(localStorage.getItem("a")).toBe("db-a");
		expect(localStorage.getItem("b")).toBe("browser-b-new");
		await new Promise((r) => setTimeout(r, 700));
		expect(db.b).toBe("browser-b-new");
		expect(JSON.parse(localStorage.getItem("__xpos_mirror_dirty") || "[]")).not.toContain("b");
	});
});

describe("storage phase 3 (database only)", () => {
	it("replaces localStorage with the database store and empties the browser storage", async () => {
		vi.resetModules();
		const db: Record<string, string> = { a: "db-a" };
		(window as unknown as { electronAPI: unknown }).electronAPI = {
			kv: {
				all: async () => ({ ...db }),
				allSource: async () => ({ values: { ...db }, source: "db" }),
				write: async (ops: { k: string; v: string | null }[]) => {
					for (const o of ops) {
						if (o.v === null) delete db[o.k];
						else db[o.k] = o.v;
					}
				},
			},
			db: { logWarning: async () => undefined },
		};
		const legacy = window.localStorage;
		legacy.clear();
		legacy.setItem("only_browser", "1");
		const { startDatabaseStorage } = await import("@/services/storageMirror");
		expect(await startDatabaseStorage()).toBe(true);
		expect(localStorage.getItem("a")).toBe("db-a");
		expect(localStorage.getItem("only_browser")).toBe("1");
		expect(db.only_browser).toBe("1");
		expect(legacy.length).toBe(0); // nothing left in the browser storage
		localStorage.setItem("x", "y");
		expect(Object.keys(localStorage)).toContain("x");
		await new Promise((r) => setTimeout(r, 700));
		expect(db.x).toBe("y");
		expect(legacy.getItem("x")).toBeNull();
		localStorage.removeItem("a");
		await new Promise((r) => setTimeout(r, 700));
		expect(db.a).toBeUndefined();
	});
});
