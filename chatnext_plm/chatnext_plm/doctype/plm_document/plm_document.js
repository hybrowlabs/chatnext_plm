// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.

function show_cad(frm) {
	frappe.call({
		method: "chatnext_plm.api.cad.get_preview",
		args: { document: frm.doc.name },
		freeze: true,
	}).then(({ message }) => {
		const dialog = new frappe.ui.Dialog({ title: __("CAD Preview"), size: "large" });
		const { summary, geometry, drawing, model } = message;
		const view = document.createElement("div");
		// textContent: names come from the file and must never be read as HTML.
		const info = document.createElement("pre");
		info.style.maxHeight = "240px";
		info.textContent = JSON.stringify(summary, null, 2);
		dialog.$body.get(0).append(view, info);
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

frappe.ui.form.on("PLM Document", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (/\.(stl|obj|dxf|stp|step|glb)$/i.test(frm.doc.file || "")) {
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
				frm.add_custom_button(__("Release"), () =>
					frappe.confirm(__("Release this document? A released document can no longer be checked out."), () =>
						frm.call("release").then(() => frm.reload_doc())
					), __("Actions"));
			}
		}
		if (frm.doc.state === "Released") {
			frm.add_custom_button(__("Make Obsolete"), () =>
					frappe.confirm(__("Make this document obsolete? This cannot be undone from the form."), () =>
						frm.call("make_obsolete").then(() => frm.reload_doc())
					), __("Actions"));
		}
	},
});
