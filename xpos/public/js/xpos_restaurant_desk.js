// Restaurant tweaks for the desk (see xpos/xpos_restaurant/home.py):
//  1. Restaurant staff go straight to their screen instead of the apps desktop; the owner
//     (System Manager) keeps the normal desktop.
//  2. A small Arabic / English switch pinned to every desk page.
(function () {
	function sendHome() {
		const home = frappe.boot && frappe.boot.xpos_home;
		if (!home) return false;
		const atDesktop = () => window.location.pathname.replace(/\/+$/, "") === "/desk";
		if (home.startsWith("/")) {
			// POS and kitchen live outside the desk: the bare desk opens them.
			if (atDesktop()) window.location.replace(home);
			frappe.router &&
				frappe.router.on &&
				frappe.router.on("change", () => {
					if (atDesktop()) window.location.replace(home);
				});
		} else {
			frappe.re_route = frappe.re_route || {};
			frappe.re_route[""] = home;
			if (atDesktop() && frappe.set_route && frappe.app) frappe.set_route(home);
		}
		return true;
	}

	function addLanguageSwitch() {
		if (document.getElementById("xpos-lang-switch") || !document.body) return;
		const arabic = (document.documentElement.lang || "").startsWith("ar");
		const btn = document.createElement("button");
		btn.id = "xpos-lang-switch";
		btn.type = "button";
		btn.textContent = arabic ? "EN" : "ع";
		btn.title = arabic ? "English" : "العربية";
		btn.style.cssText =
			"position:fixed;bottom:12px;inset-inline-end:12px;z-index:1050;min-width:38px;height:38px;" +
			"padding:0 12px;border-radius:999px;border:1px solid var(--border-color,#ddd);" +
			"background:var(--card-bg,#fff);color:var(--text-color,#111);font-weight:700;font-size:14px;" +
			"box-shadow:0 2px 8px rgba(0,0,0,.15);cursor:pointer";
		btn.addEventListener("click", () => {
			btn.disabled = true;
			frappe
				.call({
					method: "xpos.api.restaurant.set_language",
					args: { lang: arabic ? "en" : "ar" },
				})
				.then(() => window.location.reload())
				.catch(() => (btn.disabled = false));
		});
		document.body.appendChild(btn);
	}

	if (!sendHome()) $(document).on("startup", sendHome);
	$(document).on("startup", addLanguageSwitch);
	$(addLanguageSwitch);
})();
