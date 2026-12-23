// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

// Releasing an ECO whose type requires impact analysis needs the summary stored by this action.
function refresh_impact(frm) {
	// Reloading afterwards would discard edits that were not saved yet.
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save the ECO before refreshing its impact."));
		return;
	}
	return frappe
		.call({
			method: "chatnext_plm.chatnext_plm.impact.refresh_impact",
			args: { name: frm.doc.name },
			freeze: true,
		})
		.then(({ message }) => {
			frm.reload_doc();
			frappe.msgprint({
				title: __("Impact"),
				message: `<pre>${frappe.utils.escape_html(message.summary)}</pre>`,
			});
		});
}

frappe.ui.form.on("PLM ECO", {
	refresh(frm) {
		const closed = ["Released", "Cancelled"].includes(frm.doc.state);
		if (frm.is_new() || closed || !frappe.model.can_write("PLM ECO")) return;
		frm.add_custom_button(__("Refresh Impact"), () => refresh_impact(frm));
	},
});
