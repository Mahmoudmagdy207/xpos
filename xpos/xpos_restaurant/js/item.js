// Item form: one button to open (or start) the recipe of this menu item, already linked to it.
frappe.ui.form.on("Item", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.is_stock_item || !frm.doc.is_sales_item) return;
		frappe.db.exists("Product Bundle", frm.doc.name).then((exists) => {
			const label = exists ? __("Edit Recipe") : __("Add Recipe");
			frm.add_custom_button(label, () => {
				if (exists) {
					frappe.set_route("Form", "Product Bundle", frm.doc.name);
					return;
				}
				frappe.new_doc("Product Bundle", { new_item_code: frm.doc.name }).then(() => {
					cur_frm && cur_frm.set_value("new_item_code", frm.doc.name);
				});
			}).addClass("btn-primary");
		});
	},
});
