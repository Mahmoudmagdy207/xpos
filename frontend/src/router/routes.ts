import PosView from "@/views/PosView.vue";

const OrdersView = () => import("@/views/OrdersView.vue");
const CashierView = () => import("@/views/CashierView.vue");
const ReportsIndexView = () => import("@/views/ReportsIndexView.vue");
const ReportViewerView = () => import("@/views/ReportViewerView.vue");
const SettingsView = () => import("@/views/SettingsView.vue");
const PurchaseOrderView = () => import("@/views/PurchaseOrderView.vue");
const PurchaseOrderListView = () => import("@/views/PurchaseOrderListView.vue");
const PurchaseInvoiceView = () => import("@/views/PurchaseInvoiceView.vue");
const PurchaseInvoiceListView = () => import("@/views/PurchaseInvoiceListView.vue");
const StockReceivingView = () => import("@/views/StockReceivingView.vue");
const ExpenseView = () => import("@/views/ExpenseView.vue");
const BankDropView = () => import("@/views/BankDropView.vue");
const LoginView = () => import("@/views/LoginView.vue");
const ResetPasswordView = () => import("@/views/ResetPasswordView.vue");
const BarcodePrintView = () => import("@/views/BarcodePrintView.vue");
const SetupWizardView = () => import("@/views/SetupWizardView.vue");
const RolePermissionsView = () => import("@/views/RolePermissionsView.vue");
const KitchenView = () => import("@/views/KitchenView.vue");
const DrawerCountView = () => import("@/views/DrawerCountView.vue");
const TablesView = () => import("@/views/TablesView.vue");
const PrintersView = () => import("@/views/PrintersView.vue");
import { RouteRecordRaw } from "vue-router";

const routes: RouteRecordRaw[] = [
	{
		path: "/setup",
		name: "setup",
		component: SetupWizardView,
		meta: { title: "Setup", requiresAuth: false, isSetupPage: true },
	},
	{
		path: "/login",
		name: "login",
		component: LoginView,
		meta: { title: "Sign In", requiresAuth: false, isAuthPage: true },
	},
	{
		path: "/reset-password",
		name: "reset-password",
		component: ResetPasswordView,
		meta: { title: "Reset Password", requiresAuth: false, isAuthPage: true },
	},
	{
		path: "/",
		redirect: "/pos",
	},
	{
		path: "/pos",
		name: "pos",
		component: PosView,
		meta: { title: "Point of Sale", requiresAuth: true },
	},
	{
		path: "/tables",
		name: "tables",
		component: TablesView,
		meta: { title: "Tables", requiresAuth: true },
	},
	{
		path: "/kitchen",
		name: "kitchen",
		component: KitchenView,
		meta: { title: "Kitchen", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/packing",
		name: "packing",
		component: () => import("@/views/PackingView.vue"),
		meta: { title: "Packing", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/drawer-count",
		name: "drawer-count",
		component: DrawerCountView,
		meta: { title: "Count the Drawer", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/orders",
		name: "orders",
		component: OrdersView,
		meta: { title: "Orders", requiresAuth: true },
	},
	{
		path: "/cashier",
		name: "cashier",
		component: CashierView,
		meta: { title: "Cashier", requiresAuth: true },
	},
	{
		path: "/reports",
		name: "reports",
		component: ReportsIndexView,
		meta: { title: "Reports", requiresAuth: true },
	},
	{
		path: "/reports/:reportSlug",
		name: "report-viewer",
		component: ReportViewerView,
		meta: { title: "Report Viewer", requiresAuth: true },
	},
	{
		path: "/barcode-print",
		name: "barcode-print",
		component: BarcodePrintView,
		meta: { title: "Barcode Printer", requiresAuth: true },
	},
	{
		path: "/purchase-order",
		name: "purchase-order",
		component: PurchaseOrderView,
		meta: { title: "Purchase Order", requiresAuth: true },
	},
	{
		path: "/purchase-orders",
		name: "purchase-orders",
		component: PurchaseOrderListView,
		meta: { title: "Purchase Orders", requiresAuth: true },
	},
	{
		path: "/purchase-invoice",
		name: "purchase-invoice",
		component: PurchaseInvoiceView,
		meta: { title: "Purchase Invoice", requiresAuth: true },
	},
	{
		path: "/purchase-invoices",
		name: "purchase-invoices",
		component: PurchaseInvoiceListView,
		meta: { title: "Purchase Invoices", requiresAuth: true },
	},
	{
		path: "/stock-receiving",
		name: "stock-receiving",
		component: StockReceivingView,
		meta: { title: "Stock Receiving", requiresAuth: true },
	},
	{
		path: "/settings",
		name: "settings",
		component: SettingsView,
		meta: { title: "Settings", requiresAuth: true },
	},
	{
		path: "/expenses",
		name: "expenses",
		component: ExpenseView,
		meta: { title: "Expenses", requiresAuth: true },
	},
	{
		path: "/bank-drops",
		name: "bank-drops",
		component: BankDropView,
		meta: { title: "Bank Drops", requiresAuth: true },
	},
	{
		path: "/role-permissions",
		name: "role-permissions",
		component: RolePermissionsView,
		meta: { title: "Role Permissions", requiresAuth: true, requiresAdmin: true },
	},
	{
		path: "/printers",
		name: "printers",
		component: PrintersView,
		meta: { title: "Printers", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/shift-reports",
		name: "shift-reports",
		component: () => import("@/views/ShiftReportsView.vue"),
		meta: { title: "Shift reports", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/order-returns",
		name: "order-returns",
		component: () => import("@/views/OrderReturnsView.vue"),
		meta: { title: "Returns and free orders", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/offers",
		name: "offers",
		component: () => import("@/views/OffersView.vue"),
		meta: { title: "Offers", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/other-settings",
		name: "other-settings",
		component: () => import("@/views/OtherSettingsView.vue"),
		meta: { title: "Other settings", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/staff-setup",
		name: "staff-setup",
		component: () => import("@/views/StaffSetupView.vue"),
		meta: { title: "Shifts & staff rules", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/admin-settings",
		name: "admin-settings",
		component: () => import("@/views/AdminSettingsView.vue"),
		meta: { title: "Settings", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/sales-reports",
		name: "sales-reports",
		component: () => import("@/views/ReportsView.vue"),
		meta: { title: "Sales & profit", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/cash",
		name: "cash",
		component: () => import("@/views/CashView.vue"),
		meta: { title: "Expenses & cash", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/purchases",
		name: "purchases",
		component: () => import("@/views/PurchasesView.vue"),
		meta: { title: "Purchases", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/menu",
		name: "menu",
		component: () => import("@/views/MenuView.vue"),
		meta: { title: "Menu", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/stock",
		name: "stock",
		component: () => import("@/views/StockView.vue"),
		meta: { title: "Stock", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/stop-items",
		name: "stop-items",
		component: () => import("@/views/StopItemsView.vue"),
		meta: { title: "Stop items", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/min-stock",
		name: "min-stock",
		component: () => import("@/views/MinStockView.vue"),
		meta: { title: "Minimum stock", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/dashboard",
		name: "dashboard",
		component: () => import("@/views/DashboardView.vue"),
		meta: { title: "Dashboard", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/branches",
		name: "branches",
		component: () => import("@/views/BranchesView.vue"),
		meta: { title: "Branches", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/attendance-place",
		name: "attendance-place",
		component: () => import("@/views/AttendancePlaceView.vue"),
		meta: { title: "Attendance place", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/drivers-report",
		name: "drivers-report",
		component: () => import("@/views/DriversReportView.vue"),
		meta: { title: "Drivers report", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/staff",
		name: "staff",
		component: () => import("@/views/StaffView.vue"),
		meta: { title: "Staff", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/delivery-zones",
		name: "delivery-zones",
		component: () => import("@/views/DeliveryZonesView.vue"),
		meta: { title: "Delivery zones", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/server-key",
		name: "server-key",
		component: () => import("@/views/ServerKeyView.vue"),
		meta: { title: "Server key", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/receipt-design",
		name: "receipt-design",
		component: () => import("@/views/ReceiptDesignView.vue"),
		meta: { title: "Receipt Design", requiresAuth: true, fullScreen: true },
	},
	{
		path: "/price-checker",
		name: "price-checker",
		component: () => import("@/views/PriceChecker.vue"),
		meta: { title: "Price Checker", requiresAuth: true, fullScreen: true },
	},
];

export default routes;
