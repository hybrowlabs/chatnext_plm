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

const IMPORT_METHOD = "chatnext_plm.integration.spreadsheet.import_workbook";
const TEMPLATE_METHOD = "chatnext_plm.integration.spreadsheet.download_template";
// The server enforces the same limits (logic/part_import.py).
const IMPORT_LIMITS = { parts: 1000, lines: 5000, mb: 2 };

function import_list(texts) {
	const shown = texts.slice(0, 20).map((text) => `<li>${frappe.utils.escape_html(text)}</li>`);
	if (texts.length > shown.length) {
		shown.push(`<li>${__("and {0} more", [texts.length - shown.length])}</li>`);
	}
	return shown.length ? `<ul>${shown.join("")}</ul>` : "";
}

function import_report(result) {
	const parts = [];
	if (result.errors.length) {
		parts.push(`<p>${__("Nothing was imported. Problems to correct: {0}.", [result.errors.length])}</p>`);
		parts.push(import_list(result.errors.map(
			(e) => `${e.sheet}, ${__("row")} ${e.row}${e.column ? `, ${e.column}` : ""}: ${e.message}`)));
	} else {
		parts.push(`<p>${__("New parts: {0}. New BOMs: {1}, with {2} lines. All as Draft.", [
			result.parts, result.boms, result.bom_lines])}</p>`);
	}
	if (result.skipped.length) {
		parts.push(`<p>${__("Skipped: {0}.", [result.skipped.length])}</p>`);
		parts.push(import_list(result.skipped.map((s) => `${s.name}: ${s.reason}`)));
	}
	if (result.ignored.length) {
		parts.push(`<p>${__("Not used from this file:")}</p>`, import_list(result.ignored));
	}
	return parts.join("");
}

function import_save_errors(csv) {
	const link = document.createElement("a");
	// The mark at the start tells Excel that the file is UTF-8.
	link.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv" }));
	link.download = "plm-import-problems.csv";
	link.click();
	URL.revokeObjectURL(link.href);
}

function import_call(content, dry_run, done) {
	frappe.call({
		method: IMPORT_METHOD,
		args: { content, dry_run },
		freeze: true,
		freeze_message: dry_run ? __("Checking the file") : __("Importing"),
		callback: (r) => done(r.message),
	});
}

function import_show(content, result) {
	if (result.errors.length) {
		frappe.msgprint({
			title: __("Correct the file"),
			message: import_report(result),
			primary_action: {
				label: __("Download Problems"),
				action: () => import_save_errors(result.errors_csv),
			},
		});
	} else if (result.imported || !(result.parts || result.boms)) {
		const title = result.imported ? __("Imported") : __("Nothing new to import");
		frappe.msgprint({ title, message: import_report(result) });
	} else {
		const question = `<p>${__("Import this file?")}</p>`;
		frappe.confirm(question + import_report(result), () => {
			import_call(content, 0, (done) => import_show(content, done));
		});
	}
}

function import_read(file, done) {
	if (file.size > IMPORT_LIMITS.mb * 1024 * 1024) {
		frappe.msgprint(__("The file is larger than {0} MB. Split it.", [IMPORT_LIMITS.mb]));
		return;
	}
	const reader = new FileReader();
	reader.onload = () => done(reader.result.split(",")[1] || "");
	reader.readAsDataURL(file);
}

function import_dialog() {
	const limits = __("Up to {0} parts, {1} BOM lines and {2} MB for each file.", [
		IMPORT_LIMITS.parts, IMPORT_LIMITS.lines, IMPORT_LIMITS.mb]);
	const dialog = new frappe.ui.Dialog({
		title: __("Import from Spreadsheet"),
		fields: [
			{
				fieldname: "file",
				fieldtype: "HTML",
				options: `<p><a href="/api/method/${TEMPLATE_METHOD}">${__("Download the template")}</a></p>
					<label for="plm-import-file">${__("Excel file (.xlsx)")}</label>
					<input id="plm-import-file" type="file" accept=".xlsx" class="form-control">
					<p class="help-box small text-muted">${limits}</p>`,
			},
		],
		primary_action_label: __("Preview"),
		primary_action() {
			const file = dialog.$wrapper.find("#plm-import-file")[0].files[0];
			if (!file) {
				frappe.msgprint(__("Choose a file first."));
				return;
			}
			import_read(file, (content) => {
				import_call(content, 1, (result) => {
					dialog.hide();
					import_show(content, result);
				});
			});
		},
	});
	dialog.show();
}

frappe.ui.form.on("PLM Settings", {
	refresh(frm) {
		if (!frappe.user.has_role(ADOPT_ROLES)) return;
		frm.add_custom_button(__("Import from Spreadsheet"), import_dialog);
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
