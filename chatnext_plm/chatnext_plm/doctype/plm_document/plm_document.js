// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

// Matches RELEASE_ROLES in plm_document.py.
const RELEASE_ROLES = ["PLM Manager", "PLM Document Controller", "PLM Administrator", "System Manager"];
const MANAGER_ROLES = ["PLM Manager", "PLM Administrator", "System Manager"];

// Label and value pairs for what the file actually says.
function cad_summary_rows(summary) {
	const box = summary.bounding_box;
	return [
		[__("Format"), summary.format],
		[__("Triangles"), summary.triangle_count || ""],
		[__("Lines"), summary.segment_count || ""],
		[__("Size"), box ? box.size.map((v) => Number(v.toPrecision(6))).join(" × ") : ""],
		[__("Units"), summary.units],
		[__("Source file"), summary.source_name],
		[__("Schema"), summary.schema],
		[__("Parts"), summary.parts.map((p) => p.name || p.id).join("\n")],
		[__("Assembly"), summary.assembly.map((a) => `${a.parent} → ${a.child} × ${a.qty}`).join("\n")],
		[__("Notes"), summary.notes.join("\n")],
	]
		.filter(([, value]) => value)
		.map(([label, value]) => [label, String(value)]);
}

function cad_summary_table(summary) {
	const table = document.createElement("table");
	table.className = "table table-sm";
	cad_summary_rows(summary).forEach(([label, value]) => {
		const row = table.insertRow();
		row.insertCell().textContent = label;
		const cell = row.insertCell();
		// textContent: names come from the file and must never be read as HTML.
		cell.textContent = value;
		cell.style.whiteSpace = "pre-line";
	});
	const box = document.createElement("div");
	box.style.cssText = "max-height:240px;overflow:auto";
	box.appendChild(table);
	return box;
}

function show_cad(frm) {
	frappe.call({
		method: "chatnext_plm.api.cad.get_preview",
		args: { document: frm.doc.name },
		freeze: true,
	}).then(({ message }) => {
		const dialog = new frappe.ui.Dialog({ title: __("CAD Preview"), size: "large" });
		const { summary, geometry, drawing, model } = message;
		const view = document.createElement("div");
		dialog.$body.get(0).append(view, cad_summary_table(summary));
		// The view needs its on-screen width, so draw once the dialog is visible.
		dialog.$wrapper.one("shown.bs.modal", () => draw_cad(dialog, view, { geometry, drawing, model, format: summary.format }));
		dialog.show();
	});
}

function draw_cad(dialog, view, { geometry, drawing, model, format }) {
	if (drawing) {
		return draw_bundle(dialog, view, geometry, "cad_dxf.bundle.js", () =>
			chatnext_plm_dxf.mount(view, drawing)
		);
	}
	if (model) {
		return draw_bundle(dialog, view, geometry, "cad_3d.bundle.js", () =>
			chatnext_plm_3d.mount(view, format, model)
		);
	}
	draw_shapes(view, geometry);
}

// Renderers are loaded on demand; if one fails, the built-in viewer draws what was parsed.
function draw_bundle(dialog, view, geometry, bundle, mount) {
	view.style.height = "460px";
	let closed = false;
	let release = null;
	dialog.$wrapper.one("hidden.bs.modal", () => {
		closed = true;
		if (release) release();
	});
	frappe
		.require(bundle)
		.then(mount)
		.then((done) => (closed ? done() : (release = done)))
		.catch((error) => {
			console.error(error);
			view.replaceChildren();
			view.style.height = "";
			draw_shapes(view, geometry);
		});
}

function draw_shapes(view, geometry) {
	if (!geometry.triangles.length && !geometry.segments.length) return;
	const canvas = document.createElement("canvas");
	Object.assign(canvas, { width: 760, height: 460 });
	canvas.style.cssText = "width:100%;touch-action:none;cursor:grab";
	view.appendChild(canvas);
	chatnext_plm_cad.mount(canvas, geometry);
}

// The server acts on the stored record and the form then reloads, which would drop unsaved edits.
function add_action(frm, label, run, group) {
	const run_if_saved = () => (frm.is_dirty() ? frappe.msgprint(__("Save the document first.")) : run());
	frm.add_custom_button(label, run_if_saved, group);
}

// What the confirmation says about the parts in use that link the document.
function parts_using(document) {
	return frappe.db
		.get_list("PLM Item Revision", {
			filters: [
				["PLM Document Link", "document", "=", document],
				["PLM Item Revision", "state", "in", ["Draft", "In Review", "Released"]],
			],
			fields: ["name", "state"],
			limit: 0,
		})
		.then((rows) => {
			const parts = [...new Set(rows.map((row) => `${row.name} (${__(row.state)})`))].sort().map(frappe.utils.escape_html);
			if (!parts.length) return "";
			const more = parts.length > 5 ? __(" and {0} more", [parts.length - 5]) : "";
			let text = "<br><br>" + __("These parts still use it: {0}.", [parts.slice(0, 5).join(", ") + more]);
			if (rows.some((row) => row.state === "Released")) {
				text += " " + __("The files of the released parts are removed from ERPNext, and suppliers no longer see them.");
			}
			return text;
		});
}

frappe.ui.form.on("PLM Document", {
	refresh(frm) {
		if (frm.is_new()) return;
		// Plus the formats other apps add (hook plm_cad_parsers).
		const extra = (frappe.boot && frappe.boot.plm_cad_extensions) || [];
		const extension = (frm.doc.file || "").split(".").pop().toLowerCase();
		if (/\.(stl|obj|dxf|stp|step|glb)$/i.test(frm.doc.file || "") || extra.includes(extension)) {
			frm.add_custom_button(__("View CAD"), () => show_cad(frm));
		}
		// Not frm.perm: a reader gets no actions, as the server would refuse them.
		if (!frappe.model.can_write("PLM Document")) return;
		const canRelease = frappe.user.has_role(RELEASE_ROLES);
		const holder = frm.doc.checked_out_by;
		if (frm.doc.state === "Draft") {
			if (!holder) {
				add_action(frm, __("Check Out"), () => frm.call("check_out").then(() => frm.reload_doc()));
			} else {
				frm.dashboard.set_headline(__("Checked out by {0}", [holder]));
				const mine = holder === frappe.session.user;
				if (mine || frappe.user.has_role(MANAGER_ROLES)) {
					add_action(frm, __("Check In"), () => {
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
				}
				if (mine || canRelease) {
					add_action(frm, __("Cancel Check Out"), () =>
						frm.call("undo_check_out").then(() => frm.reload_doc())
					);
				}
			}
			if (!holder && canRelease) {
				add_action(frm, __("Release"), () =>
					frappe.confirm(__("Release this document? A released document can no longer be checked out."), () =>
						frm.call("release").then(() => frm.reload_doc())
					), __("Actions"));
			}
		}
		if (frm.doc.state === "Released" && frappe.model.can_create("PLM Document")) {
			add_action(frm, __("Revise"), () =>
				frm.call("revise").then(({ message }) => frappe.set_route("Form", "PLM Document", message))
			);
		}
		if ((frm.doc.state === "Released" || (frm.doc.state === "Draft" && !holder)) && canRelease) {
			add_action(frm, __("Make Obsolete"), () =>
				parts_using(frm.doc.name).then((used) =>
					frappe.confirm(__("Make this document obsolete? This cannot be undone from the form.") + used, () =>
						frm.call("make_obsolete").then(() => frm.reload_doc())
					)), __("Actions"));
		}
	},
});
