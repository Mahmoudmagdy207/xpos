/**
 * Manager screens shown inside the ERPNext desk ("المطعم" workspace) in a frame: /xpos/staff?embed=1.
 * Embedded, the app shows only that screen and never the POS.
 */
const KEY = "xpos_embed";
export const EMBED_ROUTES = new Set(["staff", "delivery-zones", "receipt-design", "drivers-report", "drawer-count", "attendance-place", "branches", "dashboard", "min-stock", "stop-items", "stock", "menu", "purchases", "cash", "sales-reports", "admin-settings", "staff-setup", "other-settings", "offers", "shift-reports", "order-returns"]);

export function initEmbed(): void {
	try {
		if (new URLSearchParams(location.search).get("embed") === "1") sessionStorage.setItem(KEY, "1");
		if (isEmbedded()) document.documentElement.classList.add("xpos-embed");
	} catch {
		/* storage blocked */
	}
}

export function isEmbedded(): boolean {
	try {
		return sessionStorage.getItem(KEY) === "1" || window.self !== window.top;
	} catch {
		return true;
	}
}
