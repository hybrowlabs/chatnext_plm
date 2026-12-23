// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

function show_cad(frm) {
	frappe.call({
		method: "chatnext_plm.api.cad.get_preview",
		args: { document: frm.doc.name },
		freeze: true,
	}).then(({ message }) => {
		const dialog = new frappe.ui.Dialog({ title: __("CAD Preview"), size: "large" });
		const { summary, geometry } = message;
		const body = dialog.$body.get(0);
		if (geometry.triangles.length || geometry.segments.length) {
			const canvas = document.createElement("canvas");
			Object.assign(canvas, { width: 760, height: 460 });
			canvas.style.cssText = "width:100%;touch-action:none;cursor:grab";
			body.appendChild(canvas);
			chatnext_plm_cad.mount(canvas, geometry);
		}
		// textContent: names come from the file and must never be read as HTML.
		const info = document.createElement("pre");
		info.style.maxHeight = "240px";
		info.textContent = JSON.stringify(summary, null, 2);
		body.appendChild(info);
		dialog.show();
	});
}

frappe.ui.form.on("PLM Document", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (/\.(stl|obj|dxf|stp|step)$/i.test(frm.doc.file || "")) {
			frm.add_custom_button(__("View CAD"), () => show_cad(frm));
		}
		const me = frappe.session.user;
		const holder = frm.doc.checked_out_by;
		if (frm.doc.state === "Draft") {
			if (!holder) {
				frm.add_custom_button(__("Check Out"), () => frm.call("check_out").then(() => frm.reload_doc()));
			} else {
				frm.dashboard.set_headline(__("Checked out by {0}", [holder]));
				frm.add_custom_button(__("Check In"), () => {
					frappe.prompt(
						[
							{ fieldname: "file_url", fieldtype: "Attach", label: __("File"), reqd: 1 },
							{ fieldname: "comment", fieldtype: "Small Text", label: __("Comment") },
						],
						(values) =>
							frm.call("check_in", values).then(() => frm.reload_doc()),
						__("Check In")
					);
				});
				frm.add_custom_button(__("Cancel Check Out"), () =>
					frm.call("undo_check_out").then(() => frm.reload_doc())
				);
			}
			if (!holder) {
				frm.add_custom_button(__("Release"), () => frm.call("release").then(() => frm.reload_doc()), __("Actions"));
			}
		}
		if (frm.doc.state === "Released") {
			frm.add_custom_button(__("Make Obsolete"), () => frm.call("make_obsolete").then(() => frm.reload_doc()), __("Actions"));
		}
	},
});
