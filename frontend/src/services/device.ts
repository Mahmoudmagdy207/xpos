/**
 * Approved devices (see xpos/xpos_restaurant/devices.py). The device id lives in an httpOnly
 * cookie the server issues, so this page never sees it; here we only track the refusal screen.
 */
import { reactive } from "vue";

/** Set when the server refuses this device or the hour; App shows the DeviceGate screen. */
export const deviceGate = reactive<{ reason: "" | "device" | "hours"; message: string }>({
	reason: "",
	message: "",
});

export function noteAccessError(excType: string | undefined, rawMessage: string): void {
	// Drop the "xpos.module.ClassName: " prefix the server adds to the message.
	const message = rawMessage.replace(/^[\w.]+(?:NotApproved|OpeningHours):\s*/, "");
	if (excType === "XPosDeviceNotApproved") {
		deviceGate.reason = "device";
		deviceGate.message = message;
	} else if (excType === "XPosOutsideOpeningHours") {
		deviceGate.reason = "hours";
		deviceGate.message = message;
	}
}
