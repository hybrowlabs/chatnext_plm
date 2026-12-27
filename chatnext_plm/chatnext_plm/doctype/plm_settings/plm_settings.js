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
		html += `<p>${__("Examples:")}</p>`;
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

const SAMPLE_ROLES = ["PLM Administrator", "System Manager"];
const SAMPLE_API = "chatnext_plm.api.samples.";

function sample_call(method, type, done) {
	frappe.call({ method: SAMPLE_API + method, type, freeze: true, callback: (r) => done(r.message) });
}

// What a person calls these records. Other DocTypes, such as Item, keep their name.
const SAMPLE_LABELS = {
	"PLM Item Revision": __("Part revisions"),
	"PLM BOM": __("BOMs"),
	"PLM Document": __("Documents"),
	"PLM ECO": __("Changes"),
	"PLM ECO Type": __("Change types"),
	Item: __("ERPNext Items"),
	BOM: __("ERPNext BOMs"),
};

function sample_label(doctype) {
	return SAMPLE_LABELS[doctype] || __(doctype);
}

function count_list(counts) {
	const rows = Object.entries(counts).map(([doctype, count]) => `<li>${sample_label(doctype)}: ${count}</li>`);
	return `<ul>${rows.join("")}</ul>`;
}

function kept_list(kept) {
	if (!kept.length) return "";
	const rows = kept.slice(0, 20).map((row) => {
		const text = `${__(row.doctype)} ${row.name}: ${row.reason}`;
		return `<li>${frappe.utils.escape_html(text)}</li>`;
	});
	if (kept.length > rows.length) {
		rows.push(`<li>${__("and {0} more", [kept.length - rows.length])}</li>`);
	}
	return `<p>${__("These stay, because something else needs them:")}</p><ul>${rows.join("")}</ul>`;
}

function load_samples() {
	sample_call("get_sample_status", "GET", (status) => {
		const warning = status.own_parts
			? `<p>${__("This site already has {0} parts of your own.", [status.own_parts])}</p>`
			: "";
		const question = __(
			"Add sample parts, BOMs, documents and changes? Released samples also go to ERPNext. You can remove them later."
		);
		const load = () =>
			sample_call("load_sample_data", "POST", (created) => {
				const message = Object.values(created).some(Boolean)
					? count_list(created)
					: __("All sample data is already there.");
				frappe.msgprint({ title: __("Sample data loaded"), message });
			});
		frappe.confirm(`${warning}<p>${question}</p>`, load, null, __("Load sample data"), __("Cancel"));
	});
}

function remove_samples() {
	sample_call("preview_removal", "GET", (preview) => {
		const kept = kept_list(preview.kept);
		if (!Object.keys(preview.removed).length) {
			const message = kept || __("There is no sample data.");
			frappe.msgprint({ title: __("Nothing to remove"), message });
			return;
		}
		const question = `<p>${__("This deletes these records for good:")}</p>`;
		const remove = () =>
			sample_call("remove_sample_data", "POST", (done) => {
				const message = count_list(done.removed) + kept_list(done.kept);
				frappe.msgprint({ title: __("Sample data removed"), message });
			});
		frappe.warn(
			__("Remove sample data?"),
			question + count_list(preview.removed) + kept,
			remove,
			__("Delete sample data")
		);
	});
}

frappe.ui.form.on("PLM Settings", {
	refresh(frm) {
		if (frappe.user.has_role(SAMPLE_ROLES)) {
			frm.add_custom_button(__("Load"), load_samples, __("Sample Data"));
			frm.add_custom_button(
				__("Try a First Change"),
				() => window.location.assign("/plm/first-change"),
				__("Sample Data")
			);
			frm.add_custom_button(__("Remove"), remove_samples, __("Sample Data"));
		}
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
