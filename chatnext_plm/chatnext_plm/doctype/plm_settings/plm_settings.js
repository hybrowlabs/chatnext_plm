// Copyright (c) 2026, Hybrowlabs and contributors
// License: GNU Affero General Public License v3.0 or later. See LICENSE.

// The server checks the same roles; this only hides the button from everyone else.
const ADOPT_ROLES = ["PLM Manager", "PLM Administrator", "System Manager"];
const ADOPT_API = "chatnext_plm.integration.adoption_run.";

function adopt_call(method, args, done) {
	frappe.call({ method: ADOPT_API + method, args, freeze: true, callback: (r) => done(r.message) });
}

function adopt_list(lines) {
	return `<ul>${lines.map((line) => `<li>${frappe.utils.escape_html(line)}</li>`).join("")}</ul>`;
}

function adopt_report(preview) {
	const counts = [preview.revisions, preview.boms, preview.skipped];
	let html = `<p>${__("Parts: {0}. BOMs: {1}. Skipped: {2}.", counts)}</p>`;
	if (!preview.skipped) return html;
	html += adopt_list(preview.reasons.map((row) => `${__(row.reason)}: ${row.count}`));
	if (preview.skipped_rows.length) {
		html += `<p>${__("The first records to look at:")}</p>`;
		html += adopt_list(preview.skipped_rows.map((row) => `${row.doctype} ${row.name}: ${row.reason}`));
	}
	return html;
}

function adopt_items(args) {
	adopt_call("preview", args, (preview) => {
		const found = preview.revisions || preview.boms;
		const dialog = new frappe.ui.Dialog({
			title: found ? __("Create these PLM records from ERPNext?") : __("Nothing to adopt"),
			fields: [{ fieldname: "report", fieldtype: "HTML", options: adopt_report(preview) }],
		});
		if (found) {
			dialog.set_primary_action(__("Adopt"), () => {
				dialog.hide();
				adopt_call("start", args, (run) => frappe.set_route("Form", "PLM Adoption Run", run));
			});
		}
		if (preview.skipped) {
			dialog.set_secondary_action_label(__("Download Skipped (CSV)"));
			dialog.set_secondary_action(() =>
				open_url_post(`/api/method/${ADOPT_API}download_skipped`, { ...args })
			);
		}
		dialog.show();
	});
}

frappe.ui.form.on("PLM Settings", {
	refresh(frm) {
		if (!frappe.user.has_role(ADOPT_ROLES)) return;
		frm.add_custom_button(__("Adopt ERPNext Items"), () => {
			frappe.prompt(
				[
					{
						fieldname: "item_groups",
						fieldtype: "MultiSelectList",
						options: "Item Group",
						label: __("Item Groups"),
						description: __("Leave empty for all Items."),
						get_data: (text) => frappe.db.get_link_options("Item Group", text),
					},
					{
						fieldname: "include_subgroups",
						fieldtype: "Check",
						label: __("Include the groups below them"),
						default: 1,
					},
				],
				(values) =>
					adopt_items({
						item_groups: values.item_groups || [],
						include_subgroups: values.include_subgroups || 0,
					}),
				__("Adopt ERPNext Items"),
				__("Preview")
			);
		});
	},
});
