// The manager screens (staff, delivery zones, receipt design, drivers report, drawer count)
// inside the desk: /desk/xpos-screen/staff ... They open alone, without the POS.
const XPOS_SCREENS = {
	staff: __("Staff"),
	"delivery-zones": __("Delivery zones"),
	"receipt-design": __("Receipt Design"),
	"drivers-report": __("Drivers report"),
	"drawer-count": __("Count the Drawer"),
	"attendance-place": __("Attendance place"),
	branches: __("Branches"),
	dashboard: __("Dashboard"),
	"min-stock": __("Minimum stock"),
	"stop-items": __("Stop items"),
	stock: __("Stock"),
	menu: __("Menu"),
	purchases: __("Purchases"),
	cash: __("Expenses & cash"),
	"sales-reports": __("Sales & profit"),
	"admin-settings": __("Settings"),
	"staff-setup": __("Shifts & staff rules"),
	"other-settings": __("Other settings"),
	"offers": __("Offers"),
	"shift-reports": __("Shift reports"),
	"order-returns": __("Returns and free orders"),
};

frappe.pages["xpos-screen"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "", single_column: true });
	wrapper.xpos_page = page;
	wrapper.xpos_body = $('<div style="margin:-15px -15px 0"></div>').appendTo(page.main);
};

frappe.pages["xpos-screen"].on_page_show = function (wrapper) {
	let screen = frappe.get_route()[1];
	if (!XPOS_SCREENS[screen]) screen = "staff";
	// An optional tab: /desk/xpos-screen/stock/receive
	const sub = (frappe.get_route()[2] || "").replace(/[^a-z-]/g, "");
	if (wrapper.xpos_shown === screen + "/" + sub) return;
	wrapper.xpos_shown = screen + "/" + sub;
	wrapper.xpos_page.set_title(XPOS_SCREENS[screen]);
	const theme = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
	wrapper.xpos_body.html(
		`<iframe src="/xpos/${screen}?embed=1&theme=${theme}${sub ? "&tab=" + sub : ""}" style="width:100%;height:calc(100vh - 120px);border:0;display:block;background:transparent"></iframe>`
	);
};
