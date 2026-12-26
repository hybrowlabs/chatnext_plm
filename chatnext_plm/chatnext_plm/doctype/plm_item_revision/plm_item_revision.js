// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

const PLM_REV = "chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision";

// Roles of the PLM Where Used report.
const PART_WHERE_USED_ROLES = [
	"PLM Administrator", "PLM Manager", "PLM Engineer", "PLM Planner", "PLM Quality Manager", "PLM Viewer",
];

// The workflow has no step back from Obsolete, so say who still needs the part.
function confirm_obsolete(frm) {
	// The desk froze the page before asking us, which would cover the dialog.
	frappe.dom.unfreeze();
	const ask = (rows) => {
		const names = rows
			.filter((row) => row.level === 1 && row.state === "Released")
			.map((row) => frappe.utils.escape_html(row.parent));
		const more = names.length > 5 ? __(" and {0} more", [names.length - 5]) : "";
		const used = names.length
			? "<br><br>" +
			  __("These released assemblies still use it: {0}. Release new BOMs without it for them.", [
					names.slice(0, 5).join(", ") + more,
			  ])
			: "";
		// Without a yes the promise stays open and the action does not run.
		return new Promise((resolve) =>
			frappe.confirm(__("Make {0} obsolete? This cannot be undone.", [frappe.utils.escape_html(frm.doc.name)]) + used, () => {
				frappe.dom.freeze();
				resolve();
			})
		);
	};
	return frappe
		.call({ method: "chatnext_plm.api.engineer.get_part", args: { name: frm.doc.name }, freeze: true })
		.then(({ message }) => ask(message.where_used || []));
}

frappe.ui.form.on("PLM Item Revision", {
	before_workflow_action(frm) {
		if (frm.selected_workflow_action === "Obsolete") return confirm_obsolete(frm);
	},
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.state === "Released" && frappe.model.can_create("PLM Item Revision")) {
			frm.add_custom_button(__("New Revision"), () =>
				frappe.call({ method: PLM_REV + ".new_revision", args: { source: frm.doc.name } }).then((r) => {
					if (r.message) frappe.set_route("Form", "PLM Item Revision", r.message);
				})
			);
		}
		if (frm.doc.state === "Draft" && frappe.model.can_create("PLM ECO")) {
			frm.add_custom_button(__("Raise Change Order"), () =>
				frappe.model.with_doctype("PLM ECO", () => {
					const eco = frappe.model.get_new_doc("PLM ECO");
					const row = frappe.model.add_child(eco, "affected_items");
					row.item_revision_from = frm.doc.previous_revision;
					row.item_revision_to = frm.doc.name;
					frappe.set_route("Form", "PLM ECO", eco.name);
				})
			);
		}
		if (frm.doc.state === "Draft" && frm.doc.previous_revision && frappe.model.can_create("PLM BOM")) {
			frm.add_custom_button(__("Copy Previous BOM"), () =>
				frappe
					.call({
						method: "chatnext_plm.chatnext_plm.doctype.plm_bom.plm_bom.copy_previous",
						args: { item_revision: frm.doc.name },
						freeze: true,
					})
					.then((r) => {
						if (r.message) frappe.set_route("Form", "PLM BOM", r.message);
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
		if (frappe.user.has_role(PART_WHERE_USED_ROLES)) {
			frm.add_custom_button(__("Where Used"), () =>
				frappe.set_route("query-report", "PLM Where Used", { component: frm.doc.name })
			);
		}
		if (frm.doc.previous_revision) {
			frm.add_custom_button(__("Compare with Previous"), () =>
				frappe.call({
					method: PLM_REV + ".compare_revisions",
					args: { old: frm.doc.previous_revision, new: frm.doc.name },
				}).then((r) => {
					const { fields = [], documents = {} } = r.message || {};
					const changes = [
						...fields.map((c) => [__(c.label), c.old, c.new]),
						...(documents.added || []).map((d) => [d, "", __("Added")]),
						...(documents.removed || []).map((d) => [d, __("Removed"), ""]),
						...(documents.changed || []).map((c) => [c.document, c.old, c.new]),
					];
					const rows = changes.map(
						(cells) => `<tr>${cells.map((v) => `<td>${frappe.utils.escape_html(String(v ?? ""))}</td>`).join("")}</tr>`
					);
					frappe.msgprint({
						title: __("Changes since {0}", [frm.doc.previous_revision]),
						message: rows.length
							? `<table class="table table-bordered"><tr><th>${__("Field or Document")}</th><th>${__("Old")}</th><th>${__("New")}</th></tr>${rows.join("")}</table>`
							: __("No changes."),
					});
				})
			);
		}
		if (frm.doc.state === "Released" && frappe.model.can_create("PLM Supplier Share")) {
			frm.add_custom_button(__("Share with Supplier"), () => share_with_supplier(frm));
		}
		if (frm.doc.sync_status === "Failed" && frm.doc.sync_error) {
			// Without a tag the desk inserts this as text and the entities would show.
			frm.dashboard.set_headline(`<div>${__("Sync failed: {0}", [frappe.utils.escape_html(frm.doc.sync_error)])}</div>`);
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
