// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

// A workflow action cannot carry a comment, so the rejection asks for its reason here and the
// plain action is stopped by never settling the promise it waits on.
function reject_with_reason(frm) {
	// The desk froze the page before asking us, which would cover the dialog.
	frappe.dom.unfreeze();
	return new Promise(() => {
		frappe.prompt(
			[{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }],
			({ reason }) =>
				frappe
					.call({
						method: "chatnext_plm.chatnext_plm.doctype.plm_ecr.plm_ecr.reject",
						args: { name: frm.doc.name, reason },
						freeze: true,
					})
					.then(() => frm.reload_doc()),
			__("Reject {0}", [frm.doc.name]),
			__("Reject")
		);
	});
}

frappe.ui.form.on("PLM ECR", {
	before_workflow_action(frm) {
		if (frm.selected_workflow_action === "Reject") return reject_with_reason(frm);
	},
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
