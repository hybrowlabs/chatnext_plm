// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

const PLM_REV = "chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision";

frappe.ui.form.on("PLM Item Revision", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.state === "Released" && frappe.model.can_create("PLM Item Revision")) {
			frm.add_custom_button(__("New Revision"), () =>
				frappe.call({ method: PLM_REV + ".new_revision", args: { source: frm.doc.name } }).then((r) => {
					if (r.message) frappe.set_route("Form", "PLM Item Revision", r.message);
				})
			);
		}
		frm.add_custom_button(__("Revision History"), () =>
			frappe.call({ method: PLM_REV + ".get_revision_history", args: { part_number: frm.doc.part_number } }).then((r) => {
				const rows = (r.message || []).map(
					(x) => `<tr><td>${frappe.utils.escape_html(x.revision)}</td><td>${frappe.utils.escape_html(x.state)}</td><td>${frappe.utils.escape_html(x.title || "")}</td></tr>`
				);
				frappe.msgprint({
					title: __("Revisions of {0}", [frm.doc.part_number]),
					message: `<table class="table table-bordered"><tr><th>${__("Revision")}</th><th>${__("State")}</th><th>${__("Title")}</th></tr>${rows.join("")}</table>`,
				});
			})
		);
		if (frm.doc.previous_revision) {
			frm.add_custom_button(__("Compare with Previous"), () =>
				frappe.call({
					method: PLM_REV + ".compare_revisions",
					args: { old: frm.doc.previous_revision, new: frm.doc.name },
				}).then((r) => {
					const f = (r.message && r.message.fields) || [];
					const rows = f.map(
						(c) => `<tr><td>${frappe.utils.escape_html(c.field)}</td><td>${frappe.utils.escape_html(c.old || "")}</td><td>${frappe.utils.escape_html(c.new || "")}</td></tr>`
					);
					frappe.msgprint({
						title: __("Changes since {0}", [frm.doc.previous_revision]),
						message: rows.length
							? `<table class="table table-bordered"><tr><th>${__("Field")}</th><th>${__("Old")}</th><th>${__("New")}</th></tr>${rows.join("")}</table>`
							: __("No field changes."),
					});
				})
			);
		}
		if (frm.doc.state === "Released" && frappe.model.can_create("PLM Supplier Share")) {
			frm.add_custom_button(__("Share with Supplier"), () => share_with_supplier(frm));
		}
		if (frm.doc.sync_status === "Failed" && frm.doc.sync_error) {
			frm.dashboard.set_headline(__("Sync failed: {0}", [frappe.utils.escape_html(frm.doc.sync_error)]));
		}
	},
});

function share_with_supplier(frm) {
	frappe.prompt(
		[
			{
				fieldname: "user", fieldtype: "Link", options: "User", label: __("Supplier User"), reqd: 1,
				get_query: () => ({ query: "chatnext_plm.api.supplier.supplier_users" }),
			},
			{ fieldname: "notes", fieldtype: "Small Text", label: __("Notes") },
		],
		({ user, notes }) =>
			frappe.db
				.insert({ doctype: "PLM Supplier Share", user, item_revision: frm.doc.name, notes })
				.then(() => frappe.show_alert({ message: __("Shared with {0}", [user]), indicator: "green" })),
		__("Share {0}", [frm.doc.name]),
		__("Share")
	);
}
