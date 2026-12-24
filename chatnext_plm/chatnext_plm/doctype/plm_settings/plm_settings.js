// Copyright (c) 2026, Hybrowlabs and contributors
// License: GNU Affero General Public License v3.0 or later. See LICENSE.

// The server checks the same roles; this only hides the button from everyone else.
const ADOPT_ROLES = ["PLM Manager", "PLM Administrator", "System Manager"];
const ADOPT_METHOD = "chatnext_plm.integration.adopt.adopt_existing";

function adopt_call(args, done) {
	frappe.call({ method: ADOPT_METHOD, args, freeze: true, callback: (r) => done(r.message) });
}

function adopt_report(result) {
	const counts = __("Part revisions: {0}. BOMs: {1}. Skipped: {2}.", [
		result.revisions,
		result.boms,
		result.skipped,
	]);
	// Records PLM already manages are expected on every run, so they are not listed.
	const rows = result.skipped_rows.filter((row) => row.reason !== "already managed by PLM");
	const shown = rows.slice(0, 20).map((row) => {
		const text = `${row.doctype} ${row.name}: ${row.reason}`;
		return `<li>${frappe.utils.escape_html(text)}</li>`;
	});
	if (rows.length > shown.length) {
		shown.push(`<li>${__("and {0} more", [rows.length - shown.length])}</li>`);
	}
	return shown.length ? `<p>${counts}</p><ul>${shown.join("")}</ul>` : `<p>${counts}</p>`;
}

function adopt_items(args) {
	adopt_call({ ...args, dry_run: 1 }, (preview) => {
		if (!preview.revisions && !preview.boms) {
			frappe.msgprint({ title: __("Nothing to adopt"), message: adopt_report(preview) });
			return;
		}
		const question = `<p>${__("Create these PLM records from ERPNext?")}</p>`;
		frappe.confirm(question + adopt_report(preview), () => {
			adopt_call({ ...args, dry_run: 0 }, (done) => {
				frappe.msgprint({ title: __("Adopted"), message: adopt_report(done) });
			});
		});
	});
}

frappe.ui.form.on("PLM Settings", {
	refresh(frm) {
		if (!frappe.user.has_role(ADOPT_ROLES)) return;
		frm.add_custom_button(__("Adopt ERPNext Items"), () => {
			frappe.prompt(
				[
					{
						fieldname: "item_group",
						fieldtype: "Link",
						options: "Item Group",
						label: __("Item Group"),
						description: __("Only Items directly in this group. Leave empty for all Items."),
					},
				],
				(values) => adopt_items(values.item_group ? { item_group: values.item_group } : {}),
				__("Adopt ERPNext Items"),
				__("Preview")
			);
		});
	},
});
