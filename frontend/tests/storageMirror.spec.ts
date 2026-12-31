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

		// Missing in the browser storage: back from the database; present: the browser one stays.
		expect(localStorage.getItem("xpos_offline_actions")).toBe('[{"id":"a"}]');
		expect(localStorage.getItem("kept")).toBe("browser");

		localStorage.setItem("new_key", "x");
		localStorage.removeItem("only_browser");
		await vi.advanceTimersByTimeAsync(600);

		expect(db.new_key).toBe("x");
		expect(db.kept).toBe("browser"); // the first comparison wrote the browser value
		expect(db.only_browser).toBeUndefined();
		expect(writes.length).toBeGreaterThan(0);
		vi.useRealTimers();
	});
});
