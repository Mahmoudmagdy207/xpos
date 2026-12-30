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

	// Wherever the desk takes you (an ERPNext list, a report, another app), one tap brings you back
	// to the Restaurant screen. Hidden on the Restaurant screen itself and for cashiers.
	function addHomeButton() {
		if (!document.body || !frappe.user_roles) return;
		const allowed = ["System Manager", "Restaurant Manager", "Restaurant Owner", "HR Manager"];
		if (!frappe.user_roles.some((r) => allowed.includes(r))) return;
		let btn = document.getElementById("xpos-home-btn");
		if (!btn) {
			const arabic = (document.documentElement.lang || "").startsWith("ar");
			btn = document.createElement("a");
			btn.id = "xpos-home-btn";
			btn.href = "/desk/restaurant";
			btn.textContent = arabic ? "🏠 المطعم" : "🏠 Restaurant";
			btn.style.cssText =
				"position:fixed;bottom:12px;inset-inline-end:60px;z-index:1050;height:38px;display:flex;" +
				"align-items:center;padding:0 14px;border-radius:999px;background:#ea580c;color:#fff;" +
				"font-weight:700;font-size:14px;text-decoration:none;box-shadow:0 2px 8px rgba(0,0,0,.2)";
			btn.addEventListener("click", (e) => {
				if (frappe.set_route) {
					e.preventDefault();
					frappe.set_route("restaurant");
				}
			});
			document.body.appendChild(btn);
		}
		const path = window.location.pathname.replace(/\/+$/, "");
		// The Restaurant screens have their own menu on the side: no extra button there.
		const atHome = /\/desk\/restaurant(\/|$)/.test(path) || path === "/desk";
		btn.style.display = atHome ? "none" : "flex";
	}

	if (!sendHome()) $(document).on("startup", sendHome);
	$(document).on("startup", () => {
		addHomeButton();
		frappe.router && frappe.router.on && frappe.router.on("change", () => setTimeout(addHomeButton, 50));
	});
	$(document).on("startup", addLanguageSwitch);
	$(addLanguageSwitch);
})();

// Restaurant shortcuts to our own desk screens (/desk/...) open in the same tab, not a new one.
(function () {
	if (window.__xpos_same_tab) return;
	window.__xpos_same_tab = true;
	let clicked = 0;
	document.addEventListener("click", (e) => {
		if (e.target?.closest?.(".shortcut-widget-box, .widget.shortcut")) clicked = Date.now();
	}, true);
	const open = window.open;
	window.open = function (url, target, ...rest) {
		if (typeof url === "string" && /^\/(desk|app)\//.test(url) && target === "_blank" && Date.now() - clicked < 1000 && window.frappe?.set_route) {
			if (frappe.open_in_new_tab) {
				frappe.open_in_new_tab = false;
				return open.call(window, url, target, ...rest);
			}
			frappe.set_route(url.replace(/^\/(desk|app)\//, "").split("?")[0].split("/"));
			return null;
		}
		// Shortcuts to our own screens outside the desk (cashier, tables, kitchen): same tab too.
		if (typeof url === "string" && /^\/xpos\//.test(url) && target === "_blank" && Date.now() - clicked < 1000) {
			if (window.frappe?.open_in_new_tab) {
				frappe.open_in_new_tab = false;
				return open.call(window, url, target, ...rest);
			}
			window.location.href = url;
			return null;
		}
		return open.call(window, url, target, ...rest);
	};
})();

// The sidebar opens every "URL" link in a new tab (it may point outside the desk). Ours point to
// our own screens (/desk/..., /xpos/...): open them in the same tab. Ctrl / middle click still
// opens a new tab.
(function () {
	if (window.__xpos_sidebar_same_tab) return;
	window.__xpos_sidebar_same_tab = true;
	const own = (a) => {
		const href = a.getAttribute("href") || "";
		return href.startsWith("/") && !href.startsWith("//");
	};
	const strip = (e) => {
		const a = e.target?.closest?.('.body-sidebar a[target="_blank"], .sidebar-item-container a[target="_blank"]');
		if (!a || !own(a)) return;
		if (e.ctrlKey || e.metaKey || e.shiftKey || e.button === 1) return;
		a.removeAttribute("target");
	};
	document.addEventListener("click", strip, true);
})();

// A job the owner made: hide the sidebar links and shortcuts it doesn't include.
(function () {
	function apply() {
		const hide = window.frappe?.boot?.xpos_hide;
		if (!hide) return;
		// Longest matching address decides (stock/count before stock).
		const blocked = (href) => {
			let path = href;
			try {
				path = new URL(href, location.origin).pathname;
			} catch (e) {}
			// Sidebar links carry the workspace: /desk/restaurant/xpos-screen/... → /desk/xpos-screen/...
			path = decodeURIComponent(path).replace(/^\/(desk|app)\/[^/]+\/xpos-screen\//, "/desk/xpos-screen/");
			const rule = (hide.rules || []).find(([u]) => path === u || path.startsWith(u + "/"));
			return rule ? !rule[1] : false;
		};
		document.querySelectorAll(".body-sidebar a[href], .layout-side-section a[href], .sidebar-item-container a[href]").forEach((a) => {
			if (!blocked(a.getAttribute("href"))) return;
			const item = a.closest(".sidebar-item-container, .standard-sidebar-item, li") || a;
			item.style.display = "none";
		});
		const labels = new Set(hide.labels || []);
		document.querySelectorAll(".widget.shortcut").forEach((w) => {
			const title = (w.querySelector(".widget-title")?.textContent || "").trim();
			if (labels.has(title)) w.style.display = "none";
		});
	}
	let timer = 0;
	const later = () => {
		clearTimeout(timer);
		timer = setTimeout(apply, 60);
	};
	$(document).on("startup", () => {
		if (!window.frappe?.boot?.xpos_hide) return;
		apply();
		new MutationObserver(later).observe(document.body, { childList: true, subtree: true });
	});
})();
