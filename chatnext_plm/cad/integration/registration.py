# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""New files: a part, a document and a check-out for each, before the first check-in."""

import frappe

from chatnext_plm.chatnext_plm.approvals import change_awaiting_release
from chatnext_plm.cad.integration import checkout
from chatnext_plm.cad.logic import file_names, registration
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import refuse

DOCUMENT, REVISION, FILE = "PLM Document", "PLM Item Revision", "PLM CAD File"


def register(sent, where):
    """Register every file or none: a refusal undoes the whole request.

    A repeated request returns the same records. It also adds configurations that are new since.
    """
    entries, problems = registration.clean(sent)
    settings = frappe.get_single("PLM CAD Settings")
    known = _known(entries)
    refuse(problems + _unusable(entries, known, settings), frappe._("Cannot add the files to PLM"))
    warnings, done = [], {}
    for entry in registration.models_first(entries):
        cad = known.get(file_names.key(entry["file_name"]))
        try:
            cad = _extend(cad, entry, settings) if cad else _create(entry, settings)
        except frappe.UniqueValidationError:
            frappe.clear_last_message()
            refuse([Problem(_("{0} was added to PLM just now by someone else. Refresh its status."),
                            entry["file_name"])], frappe._("Cannot add the files to PLM"))
        if not cad.is_library:
            checkout.take(cad, where)
        if entry["models"]:
            warnings += _link_drawing(cad, entry["models"])
        done[entry["file_name"]] = cad
    return {"files": [answer(done[entry["file_name"]]) for entry in entries],
            "warnings": [frappe._(warning.text).format(*warning.values) for warning in warnings]}


def _known(entries):
    keys = [file_names.key(name) for entry in entries for name in (entry["file_name"], *entry["models"])]
    names = frappe.get_all(FILE, filters={"file_key": ["in", keys or [""]]}, pluck="name")
    return {cad.file_key: cad for cad in (frappe.get_doc(FILE, name) for name in names)}


def _unusable(entries, known, settings):
    found, sent = [], {file_names.key(entry["file_name"]) for entry in entries}
    needs_part = False
    for entry in entries:
        name = entry["file_name"]
        cad = known.get(file_names.key(name))
        if cad:
            found += _conflicts(cad, entry)
        items = {row["item"] for row in entry["configurations"] if row["item"]}
        found += [Problem(_("{0}: there is no Item {1}."), name, item)
                  for item in sorted(items) if not frappe.db.exists("Item", item)]
        for model in entry["models"]:
            if file_names.key(model) not in sent | set(known):
                found.append(Problem(
                    _("{0} shows {1}, which is not in PLM yet. Add it as well."), name, model))
        needs_part = needs_part or any(row["own_part"] for row in entry["configurations"])
    if needs_part and not (settings.default_item_group and settings.default_unit):
        found.append(Problem(_("New parts need an item group and a unit. "
                               "Ask an administrator to set the defaults in PLM CAD Settings.")))
    return found


def _conflicts(cad, entry):
    """A known name is fine when the caller already holds that file, or shares a library part."""
    name = entry["file_name"]
    if bool(cad.is_library) != bool(entry["is_library"]):
        return [Problem(_("{0} is a library part in PLM."), name) if cad.is_library
                else Problem(_("{0} is in PLM, but not as a library part."), name)]
    if cad.is_library:
        return registration.changed_items(name, cad.configurations, entry["configurations"])
    holder = frappe.db.get_value(DOCUMENT, cad.document, "checked_out_by")
    if holder != frappe.session.user:
        return [Problem(
            _("A file with the name {0} is already in PLM. Check it out, or rename yours."), name)]
    return []


def _create(entry, settings):
    document = None
    if not entry["is_library"]:
        document = frappe.get_doc({
            "doctype": DOCUMENT, "title": entry["title"],
            "doc_type": "Drawing" if entry["cad_type"] == "Drawing" else "CAD Model"}).insert().name
    cad = frappe.get_doc({
        "doctype": FILE, "document": document,
        **{field: entry[field] for field in ("file_name", "cad_type", "is_library")}})
    _add_configurations(cad, entry["configurations"], entry["title"], settings)
    return cad.insert(ignore_permissions=True)  # no role writes CAD files


def _extend(cad, entry, settings):
    new = registration.missing(cad.configurations, entry["configurations"])
    if new:
        # The file has its default already.
        _add_configurations(cad, [{**row, "is_default": 0} for row in new], entry["title"], settings)
        cad.save(ignore_permissions=True)  # no role writes CAD files
    return cad


def _add_configurations(cad, rows, title, settings):
    # The default comes first, because the others may stand for the same part.
    for row in sorted(rows, key=lambda row: not row["is_default"]):
        revision = None
        if row["own_part"]:
            revision = _new_part(cad.document, registration.part_title(title, row), settings)
        elif not row["item"]:
            revision = _default_part(cad)
        cad.append("configurations", {
            "configuration": row["configuration"], "is_default": row["is_default"], "item": row["item"],
            "item_revision": revision})


def _new_part(document, title, settings):
    return frappe.get_doc({
        "doctype": REVISION, "title": title, "item_group": settings.default_item_group,
        "stock_uom": settings.default_unit,
        "documents": [{"document": document, "usage": "Primary"}]}).insert().name


def _default_part(cad):
    return next((row.item_revision for row in cad.configurations if row.is_default), None)


def _link_drawing(drawing, models):
    """Link the drawing to the default part of each model. Return a Problem for each one left out."""
    warnings = []
    for cad in _known([{"file_name": model, "models": []} for model in models]).values():
        part = _default_part(cad)
        if not part:
            continue  # a library part has no part revision
        revision = frappe.get_doc(REVISION, part)
        if any(row.document == drawing.document for row in revision.documents or []):
            continue
        problem = _not_linked(drawing.file_name, cad, revision)
        if problem:
            warnings.append(problem)
            continue
        revision.append("documents", {"document": drawing.document, "usage": "Reference"})
        revision.save()
    return warnings


def _not_linked(drawing, model, revision):
    """Why the part cannot take the drawing, or None. A part the user may not see is not named."""
    if not (frappe.has_permission(FILE, "read", model) and frappe.has_permission(REVISION, "read", revision)):
        return Problem(_("{0} is not linked to the part of {1}, because you may not see that part."),
                       drawing, model.file_name)
    if revision.state != "Draft":
        return Problem(_("{0} is not linked to part {1}, because that is {2}."),
                       drawing, revision.name, revision.state)
    if not frappe.has_permission(REVISION, "write", revision):
        return Problem(_("{0} is not linked to part {1}, because you may not change that part."),
                       drawing, revision.name)
    change = change_awaiting_release("item_revision_to", revision.name)
    if change:
        return Problem(_("{0} is not linked to part {1}, because change {2} waits to release it as it is."),
                       drawing, revision.name, change["name"])
    return None


def answer(cad):
    """What the add-in must know about a file it now holds."""
    revisions = [row.item_revision for row in cad.configurations or [] if row.item_revision]
    parts = {part.name: part for part in frappe.get_all(
        REVISION, filters={"name": ["in", revisions or [""]]}, fields=["name", "part_number", "revision"])}
    return {
        "file_name": cad.file_name, "cad_file": cad.name, "document": cad.document,
        "version": frappe.db.get_value(DOCUMENT, cad.document, "version") or 0 if cad.document else 0,
        "configurations": [{
            "configuration": row.configuration, "is_default": bool(row.is_default), "item": row.item,
            "item_revision": row.item_revision,
            "part_number": parts.get(row.item_revision, {}).get("part_number"),
            "revision": parts.get(row.item_revision, {}).get("revision"),
        } for row in cad.configurations or []]}
