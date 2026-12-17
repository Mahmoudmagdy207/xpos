import { describe, it, expect, vi } from "vitest";
vi.mock("electron", () => ({ app: {}, dialog: {}, ipcMain: {}, BrowserWindow: {} }));
vi.mock("../../electron/sync/syncEngine", () => ({ apiCall: vi.fn() }));
vi.mock("../../electron/logger", () => ({ createLogger: () => ({ info() {}, warn() {} }) }));
import { readRows, toTime } from "../../electron/attendance/punchUploader";
describe("punches", () => {
	it("reads iVMS layouts", () => {
		expect(readRows([["Attendance"],["No.","Employee ID","Name","Date","Time"],[1,"77","Ahmed","2026/12/17","11:55:03"]])).toEqual([{id:"77",time:"2026-12-17 11:55:03"}]);
		expect(readRows([["Person ID","Name","Authentication Date","Authentication Time"],["5","x","17-12-2026","19:02"]])).toEqual([{id:"5",time:"2026-12-17 19:02:00"}]);
		expect(readRows([["Employee ID","Time"],["9","2026-12-17 05:40:00"]])).toEqual([{id:"9",time:"2026-12-17 05:40:00"}]);
		expect(toTime(new Date(2026,11,17,11,5,0))).toBe("2026-12-17 11:05:00");
	});
});
