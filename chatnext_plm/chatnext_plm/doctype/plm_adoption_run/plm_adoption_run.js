// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

// The server sends an update after each batch, and Frappe then reloads the form.
frappe.ui.form.on("PLM Adoption Run", {
	refresh(frm) {
		frm.disable_save();
		if (!frm.doc.__onload || !frm.doc.__onload.can_start_again) {
			if (["Queued", "Running"].includes(frm.doc.status)) {
				frm.dashboard.add_progress(__("Adopting"), frm.doc.progress || 0);
				frm.dashboard.set_headline(__("You can leave this page. The run continues in the background."));
			}
			return;
		}
		frm.dashboard.set_headline(__("This run stopped. What it adopted is kept; start again to do the rest."));
		frm.add_custom_button(__("Start Again"), () => {
			frappe.call({
				method: "chatnext_plm.integration.adoption_run.start",
				args: {
					item_groups: (frm.doc.item_groups || "").split("\n").filter(Boolean),
					include_subgroups: frm.doc.include_subgroups,
				},
				freeze: true,
				callback: (r) => frappe.set_route("Form", "PLM Adoption Run", r.message),
			});
		});
	},
});
