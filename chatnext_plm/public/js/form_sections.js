// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

// Read-only blocks that other apps add to PLM forms (hook plm_form_sections).
(() => {
	function section_table(section) {
		const table = document.createElement("table");
		table.className = "table table-sm";
		section.rows.forEach(([label, value]) => {
			const row = table.insertRow();
			// textContent: the values are never read as HTML.
			row.insertCell().textContent = label;
			row.insertCell().textContent = value;
		});
		return table;
	}

	function show_sections(frm) {
		if (frm.is_new()) return;
		const name = frm.doc.name;
		return frappe
			.call({
				method: "chatnext_plm.extensions.get_form_sections",
				args: { doctype: frm.doctype, name },
			})
			.then(({ message }) => {
				// The user may have moved to another record meanwhile.
				if (frm.doc.name !== name) return;
				(message || []).forEach((section) => {
					const box = frm.dashboard.add_section("", section.title);
					(box.get ? box.get(0) : box).appendChild(section_table(section));
					frm.dashboard.show();
				});
			});
	}

	["PLM Item Revision", "PLM BOM", "PLM Document", "PLM ECO"].forEach((doctype) =>
		frappe.ui.form.on(doctype, { refresh: show_sections })
	);
})();
