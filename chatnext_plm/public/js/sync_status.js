// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

// Manual ERPNext sync, on the forms of the synced records: retry a failed one, or send a
// release made while release sync was off.
(() => {
	// Hooked on two DocTypes, so evaluated once for each; handlers would pile up.
	if (frappe.ui.form.plm_sync_status) return;
	frappe.ui.form.plm_sync_status = true;

	// Roles accepted by logic/sync_queue.py manual_retry.
	const RETRY_ROLES = ["PLM Manager", "PLM Administrator", "System Manager"];

	function add_retry(frm) {
		const failed = frm.doc.sync_status === "Failed";
		const unsent = frm.doc.sync_status === "Not Synced" && frm.doc.state === "Released";
		if (frm.is_new() || !(failed || unsent) || !frappe.user.has_role(RETRY_ROLES)) return;
		frm.add_custom_button(failed ? __("Retry Sync") : __("Sync to ERPNext"), () => {
			// The reload afterwards would drop unsaved edits.
			if (frm.is_dirty()) {
				frappe.msgprint(__("Save the record before syncing it."));
				return;
			}
			return frappe
				.call({
					method: "chatnext_plm.sync_jobs.retry_sync",
					args: { doctype: frm.doctype, name: frm.doc.name },
					freeze: true,
				})
				.then(() => frm.reload_doc());
		});
	}

	frappe.ui.form.on("PLM Item Revision", { refresh: add_retry });

	// The part form shows its own error headline.
	frappe.ui.form.on("PLM BOM", {
		refresh(frm) {
			add_retry(frm);
			if (frm.doc.sync_status === "Failed" && frm.doc.sync_error) {
				// Without a tag the desk inserts this as text and the entities would show.
				frm.dashboard.set_headline(`<div>${__("Sync failed: {0}", [frappe.utils.escape_html(frm.doc.sync_error)])}</div>`);
			}
		},
	});
})();
