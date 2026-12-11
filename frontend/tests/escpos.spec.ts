import { describe, it, expect } from "vitest";
import { escPosRaster } from "../electron/escpos";

function image(width: number, height: number, black: (x: number, y: number) => boolean): Buffer {
	const buf = Buffer.alloc(width * height * 4, 255);
	for (let y = 0; y < height; y++)
		for (let x = 0; x < width; x++)
			if (black(x, y)) buf.fill(0, (y * width + x) * 4, (y * width + x) * 4 + 3);
	return buf;
}

describe("ESC/POS raster", () => {
	it("packs pixels MSB first, inits, feeds and cuts", () => {
		const out = escPosRaster(image(16, 1, (x) => x === 0 || x === 9), 16, 1);
		expect([...out.subarray(0, 2)]).toEqual([0x1b, 0x40]);
		expect([...out.subarray(2, 10)]).toEqual([0x1d, 0x76, 0x30, 0x00, 2, 0, 1, 0]);
		expect([...out.subarray(10, 12)]).toEqual([0x80, 0x40]);
		expect([...out.subarray(out.length - 4)]).toEqual([0x1d, 0x56, 0x42, 0x00]);
	});

	it("splits tall images into bands of 128 rows", () => {
		const out = escPosRaster(image(8, 200, () => false), 8, 200);
		const headers = [...out].reduce((n, b, i, a) => n + (b === 0x1d && a[i + 1] === 0x76 ? 1 : 0), 0);
		expect(headers).toBe(2);
	});
});
