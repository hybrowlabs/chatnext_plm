// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

// Roles of the PLM Where Used and PLM BOM Compare reports.
const REPORT_ROLES = [
	"PLM Administrator", "PLM Manager", "PLM Engineer", "PLM Planner", "PLM Quality Manager", "PLM Viewer",
];

// PLM BOM has no Workflow record. Mirrors role_may_transition in logic/revision.py,
// which the controller enforces.
const MANAGER_ROLES = ["PLM Manager", "PLM Administrator", "System Manager"];
const STATE_ACTIONS = {
	Draft: [
		["Submit for Review", "In Review", ["PLM Engineer"]],
		["Cancel BOM", "Cancelled", ["PLM Engineer"]],
	],
	"In Review": [
		["Release", "Released", []],
		["Return to Draft", "Draft", []],
		["Cancel BOM", "Cancelled", []],
	],
	Released: [["Make Obsolete", "Obsolete", []]],
};

function set_state(frm, state) {
	// The reload afterwards would drop unsaved edits.
	if (frm.is_dirty()) frappe.throw(__("Save the BOM first."));
	return frappe
		.call({
			method: "frappe.client.set_value",
			args: { doctype: "PLM BOM", name: frm.doc.name, fieldname: "state", value: state },
			freeze: true,
		})
		.then(() => frm.reload_doc());
}

function add_state_buttons(frm) {
	if (!frappe.model.can_write("PLM BOM")) return;
	(STATE_ACTIONS[frm.doc.state] || []).forEach(([label, state, roles]) => {
		if (!frappe.user.has_role([...MANAGER_ROLES, ...roles])) return;
		frm.add_custom_button(
			__(label),
			() => {
				if (state === "In Review" || state === "Draft") return set_state(frm, state);
				return frappe.confirm(__("{0}: this changes what the BOM can be used for. Continue?", [__(label)]), () =>
					set_state(frm, state)
				);
			},
			__("Actions")
		);
	});
}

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

// The previous BOM is the previous revision's of the same type and plant.
async function compare_with_previous(frm) {
	const revision = await frappe.db.get_value("PLM Item Revision", frm.doc.item_revision, "previous_revision");
	const previous = revision.message && revision.message.previous_revision;
	const bom = previous && (await frappe.db.get_value("PLM BOM", { item_revision: previous, bom_type: frm.doc.bom_type, plant: frm.doc.plant || ["is", "not set"] }, "name")).message;
	if (!bom || !bom.name) {
		frappe.msgprint(__("There is no BOM of a previous revision that you can compare with."));
		return;
	}
	frappe.set_route("query-report", "PLM BOM Compare", { bom_a: bom.name, bom_b: frm.doc.name });
}

frappe.ui.form.on("PLM BOM", {
	refresh(frm) {
		if (frm.is_new()) return;
		add_state_buttons(frm);
		frm.add_custom_button(__("Explode"), () => explode(frm));
		if (frappe.user.has_role(REPORT_ROLES)) {
			frm.add_custom_button(__("Where Used"), () =>
				frappe.set_route("query-report", "PLM Where Used", { component: frm.doc.item_revision })
			);
			frm.add_custom_button(__("Compare with Previous"), () => compare_with_previous(frm));
		}
	},
});
