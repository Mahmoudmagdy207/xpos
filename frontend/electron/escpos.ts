/** ESC/POS helpers with no Electron dependency (unit-tested). */

/** Pack BGRA pixels (Electron's NativeImage.toBitmap) into ESC/POS GS v 0 raster bands. */
export function escPosRaster(bgra: Buffer, width: number, height: number): Buffer {
	const bytesPerRow = Math.ceil(width / 8);
	const parts: Buffer[] = [Buffer.from([0x1b, 0x40])];
	const band = 128;
	for (let y = 0; y < height; y += band) {
		const rows = Math.min(band, height - y);
		parts.push(
			Buffer.from([0x1d, 0x76, 0x30, 0x00, bytesPerRow & 0xff, bytesPerRow >> 8, rows & 0xff, rows >> 8]),
		);
		const data = Buffer.alloc(bytesPerRow * rows);
		for (let r = 0; r < rows; r++) {
			for (let x = 0; x < width; x++) {
				const i = ((y + r) * width + x) * 4;
				const b = bgra[i];
				const g = bgra[i + 1];
				const red = bgra[i + 2];
				const a = bgra[i + 3];
				const lum = (red * 299 + g * 587 + b * 114) / 1000;
				if (a > 128 && lum < 160) data[r * bytesPerRow + (x >> 3)] |= 0x80 >> (x & 7);
			}
		}
		parts.push(data);
	}
	parts.push(Buffer.from([0x1b, 0x64, 0x04])); // feed
	parts.push(Buffer.from([0x1d, 0x56, 0x42, 0x00])); // cut
	return Buffer.concat(parts);
}

