// Sends restaurant staff straight to their screen instead of the apps desktop.
// The owner (System Manager) keeps the normal desktop. Set up in xpos/xpos_restaurant/home.py.
(function () {
	function apply() {
		const home = frappe.boot && frappe.boot.xpos_home;
		if (!home) return false;
		if (home.startsWith("/")) {
			// POS and kitchen live outside the desk: the bare desk opens them.
			frappe.re_route = frappe.re_route || {};
			if (window.location.pathname.replace(/\/+$/, "") === "/desk") window.location.replace(home);
			frappe.router &&
				frappe.router.on &&
				frappe.router.on("change", () => {
					if (window.location.pathname.replace(/\/+$/, "") === "/desk") window.location.replace(home);
				});
		} else {
			frappe.re_route = frappe.re_route || {};
			frappe.re_route[""] = home;
			if (window.location.pathname.replace(/\/+$/, "") === "/desk" && frappe.set_route && frappe.app) {
				frappe.set_route(home);
			}
		}
		return true;
	}
	if (!apply()) $(document).on("startup", apply);
})();
