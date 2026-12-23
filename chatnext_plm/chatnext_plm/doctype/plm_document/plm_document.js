// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

frappe.ui.form.on("PLM Document", {
	refresh(frm) {
		if (frm.is_new()) return;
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
