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

const SAMPLE_ROLES = ["PLM Administrator", "System Manager"];
const SAMPLE_API = "chatnext_plm.api.samples.";

function sample_call(method, type, done) {
	frappe.call({ method: SAMPLE_API + method, type, freeze: true, callback: (r) => done(r.message) });
}

function count_list(counts) {
	const rows = Object.entries(counts).map(([doctype, count]) => `<li>${__(doctype)}: ${count}</li>`);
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
		frappe.confirm(`${warning}<p>${question}</p>`, () => {
			sample_call("load_sample_data", "POST", (created) => {
				const message = Object.values(created).some(Boolean)
					? count_list(created)
					: __("All sample data is already there.");
				frappe.msgprint({ title: __("Sample data loaded"), message });
			});
		});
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
		const question = `<p>${__("Delete these sample records for good?")}</p>`;
		frappe.confirm(question + count_list(preview.removed) + kept, () => {
			sample_call("remove_sample_data", "POST", (done) => {
				const message = count_list(done.removed) + kept_list(done.kept);
				frappe.msgprint({ title: __("Sample data removed"), message });
			});
		});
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
