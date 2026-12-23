// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

// Roles of the PLM Where Used report.
const WHERE_USED_ROLES = [
	"PLM Administrator", "PLM Manager", "PLM Engineer", "PLM Planner", "PLM Quality Manager", "PLM Viewer",
];

function explode(frm) {
	return frappe
		.call({
			method: "chatnext_plm.chatnext_plm.doctype.plm_bom.plm_bom.explode",
			args: { name: frm.doc.name },
		})
		.then(({ message }) => {
			const esc = frappe.utils.escape_html;
			const rows = message.map((row) => {
				const name = row.is_phantom ? `${row.component} (${__("phantom")})` : row.component;
				return `<tr><td style="padding-left: ${row.level * 16}px">${esc(name)}</td>
					<td>${row.level}</td><td class="text-right">${Number(row.qty.toFixed(6))}</td></tr>`;
			});
			frappe.msgprint({
				title: __("Exploded BOM"),
				wide: true,
				message: `<table class="table table-bordered"><thead><tr><th>${__("Component")}</th>
					<th>${__("Level")}</th><th class="text-right">${__("Total Qty")}</th></tr></thead>
					<tbody>${rows.join("")}</tbody></table>`,
			});
		});
}

frappe.ui.form.on("PLM BOM", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Explode"), () => explode(frm));
		if (frappe.user.has_role(WHERE_USED_ROLES)) {
			frm.add_custom_button(__("Where Used"), () =>
				frappe.set_route("query-report", "PLM Where Used", { component: frm.doc.item_revision })
			);
		}
	},
});
