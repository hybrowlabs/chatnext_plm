// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

frappe.ui.form.on("PLM ECR", {
	refresh(frm) {
		if (frm.doc.state !== "Approved" || frm.doc.linked_eco) return;
		if (!frappe.model.can_create("PLM ECO")) return;
		frm.add_custom_button(__("Create Change Order"), () =>
			frappe.new_doc("PLM ECO", {
				source_ecr: frm.doc.name,
				title: frm.doc.title,
				reason: frm.doc.problem_statement,
			})
		);
	},
});
