// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

frappe.ui.form.on("PLM ECR", {
	refresh(frm) {
		if (frm.doc.state !== "Approved" || frm.doc.linked_eco) return;
		if (!frappe.model.can_create("PLM ECO")) return;
		// Not frappe.new_doc: it drops no_copy fields such as source_ecr from its options.
		frm.add_custom_button(__("Create Change Order"), () =>
			frappe.model.with_doctype("PLM ECO", () => {
				const eco = frappe.model.get_new_doc("PLM ECO");
				Object.assign(eco, {
					source_ecr: frm.doc.name,
					title: frm.doc.title,
					reason: frm.doc.problem_statement,
				});
				frappe.set_route("Form", "PLM ECO", eco.name);
			})
		);
	},
});
