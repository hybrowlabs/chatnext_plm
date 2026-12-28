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

// The server also checks that the new approver holds the role of the row.
function reassign_approver(frm, pending) {
	// Reloading afterwards would discard edits that were not saved yet.
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save the ECO before reassigning an approver."));
		return;
	}
	frappe.prompt(
		[
			{
				fieldname: "approval_row",
				fieldtype: "Select",
				label: __("Pending Approval"),
				reqd: 1,
				default: pending[0].name,
				options: pending.map((row) => ({
					value: row.name,
					label: row.user ? `${row.approver_role} (${row.user})` : row.approver_role,
				})),
			},
			{ fieldname: "user", fieldtype: "Link", options: "User", label: __("New Approver"), reqd: 1 },
		],
		({ approval_row, user }) =>
			frappe
				.call({
					method: "chatnext_plm.api.manager.reassign_approver",
					args: { eco: frm.doc.name, approval_row, user },
					freeze: true,
				})
				.then(() => frm.reload_doc()),
		__("Reassign Approver")
	);
}

// Works in every state and with read access, because the workflow locks the form after Draft.
function finish_task(frm, tasks) {
	// Reloading afterwards would discard edits that were not saved yet.
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save the ECO before finishing a task."));
		return;
	}
	frappe.prompt(
		[
			{
				fieldname: "task",
				fieldtype: "Select",
				label: __("Task"),
				reqd: 1,
				default: tasks[0].name,
				options: tasks.map((row) => ({ value: row.name, label: row.subject })),
			},
		],
		({ task }) =>
			frappe
				.call({
					method: "chatnext_plm.chatnext_plm.doctype.plm_eco.plm_eco.finish_task",
					args: { name: frm.doc.name, task },
					freeze: true,
				})
				.then(() => frm.reload_doc()),
		__("Finish Task"),
		__("Set to Done")
	);
}

// The states release accepts; the server also checks that both belong to one part.
const ITEM_PICKERS = {
	item_revision_from: ["Released", "Obsolete"],
	item_revision_to: ["Draft", "In Review"],
};

// A workflow action cannot carry a comment, so the rejection is recorded here instead and the
// plain action is stopped by never settling the promise it waits on (a rejection is uncaught).
function reject_with_reason(frm) {
	// The desk froze the page before asking us, which would cover the dialog.
	frappe.dom.unfreeze();
	return new Promise(() => {
		frappe.prompt(
			[{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }],
			({ reason }) =>
				frappe
					.call({
						method: "chatnext_plm.chatnext_plm.doctype.plm_eco.plm_eco.decide",
						args: { name: frm.doc.name, decision: "Rejected", comment: reason },
						freeze: true,
					})
					.then(() => frm.reload_doc()),
			__("Reject {0}", [frm.doc.name]),
			__("Reject")
		);
	});
}

frappe.ui.form.on("PLM ECO", {
	setup(frm) {
		for (const [field, states] of Object.entries(ITEM_PICKERS)) {
			frm.set_query(field, "affected_items", () => ({ filters: { state: ["in", states] } }));
		}
	},
	onload(frm) {
		frm.set_query("source_ecr", () => ({ filters: { state: "Approved", linked_eco: ["is", "not set"] } }));
	},
	before_workflow_action(frm) {
		if (frm.selected_workflow_action === "Reject") return reject_with_reason(frm);
	},
	refresh(frm) {
		const manager = frappe.user.has_role(["PLM Manager", "PLM Administrator", "System Manager"]);
		const tasks = (frm.doc.tasks || []).filter(
			(row) => row.status === "Open" && (manager || row.assigned_to === frappe.session.user)
		);
		if (!frm.is_new() && tasks.length) {
			frm.add_custom_button(__("Finish Task"), () => finish_task(frm, tasks));
		}
		const pending = (frm.doc.approvals || []).filter((row) => (row.decision || "Pending") === "Pending");
		if (frm.doc.state === "In Approval" && pending.length && manager) {
			frm.add_custom_button(__("Reassign Approver"), () => reassign_approver(frm, pending));
		}
		const closed = ["Released", "Cancelled"].includes(frm.doc.state);
		// Once submitted, a recorded impact is what the approvers saw.
		const frozen = closed || (!["Draft", "Submitted"].includes(frm.doc.state) && frm.doc.impact_summary);
		if (frm.is_new() || frozen || !frappe.model.can_write("PLM ECO")) return;
		frm.add_custom_button(__("Refresh Impact"), () => refresh_impact(frm));
	},
});
