# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Points a CAD file at a revision that was made in the browser, as soon as that revision is Released.

A file whose Draft document or part was given up goes back to the Released one.
"""

import frappe

from chatnext_plm.cad.integration import history
from chatnext_plm.cad.logic import copies, file_names

DOCUMENT, REVISION, FILE, CONFIGURATION = (
    "PLM Document", "PLM Item Revision", "PLM CAD File", "PLM CAD Configuration")


def state_changed(doctype, name, old_state, new_state):
    """``plm_lifecycle_events``: a part and its document may be released in any order."""
    if doctype == DOCUMENT:
        if new_state == "Released":
            _follow_document(name)
        elif (old_state, new_state) == ("Draft", "Obsolete"):
            _leave_document(name)
    elif doctype == REVISION:
        if new_state == "Released":
            _stand_for(name, _others(name))
        elif not old_state and new_state == "Draft":
            _stand_for(name, _others(name), only_drafts=True)
        elif new_state == "Cancelled":
            _leave_part(name)


def _follow_document(name):
    replaced = history.replaced(name)
    files = frappe.get_all(FILE, filters={"document": ["in", replaced]}, pluck="name") if replaced else []
    stored = frappe.db.get_value(DOCUMENT, name, "file") if files else None
    for file in files:
        cad = frappe.get_doc(FILE, file, for_update=True)
        # A PDF in the next revision is no file that SolidWorks can open.
        if cad.document in replaced and file_names.cad_type(stored or "") == cad.cad_type:
            cad.document = name
            cad.save(ignore_permissions=True)  # no role writes CAD files


def _leave_document(name):
    """The file, or its STEP or PDF copy, stands for the last Released document again."""
    fields = ["document", *(field for field, *_rest in copies.KINDS.values())]
    for file in frappe.get_all(FILE, or_filters=[[field, "=", name] for field in fields], pluck="name"):
        cad = frappe.get_doc(FILE, file, for_update=True)
        for field in fields:
            if cad.get(field) == name:
                cad.set(field, _last_released(name, cad.cad_type if field == "document" else None) or name)
        cad.save(ignore_permissions=True)  # no role writes CAD files


def _last_released(name, cad_type):
    """The nearest Released document before this one, with a file of this type."""
    for older in history.chain(name)[1:]:
        row = frappe.db.get_value(DOCUMENT, older, ["state", "file"], as_dict=True)
        if row.state == "Released" and file_names.cad_type(row.file or "") == cad_type:
            return older
    return None


def _leave_part(name):
    number = frappe.db.get_value(REVISION, name, "part_number")
    released = frappe.db.get_value(REVISION, {"part_number": number, "state": "Released"}, "name")
    if released:
        _stand_for(released, [name])


def _others(name):
    # A part has one open revision at a time, so this one is the newest.
    number = frappe.db.get_value(REVISION, name, "part_number")
    return frappe.get_all(REVISION, filters={"part_number": number, "name": ["!=", name]}, pluck="name")


def _stand_for(part, others, only_drafts=False):
    """Configurations that stood for one of the other revisions stand for this part."""
    files = frappe.get_all(CONFIGURATION, pluck="parent", filters={
        "item_revision": ["in", others], "parenttype": FILE}) if others else []
    for file in sorted(set(files)):
        cad = frappe.get_doc(FILE, file, for_update=True)
        # The next Draft part is only for a file that somebody works on already.
        if only_drafts and frappe.db.get_value(DOCUMENT, cad.document, "state") != "Draft":
            continue
        for row in cad.configurations:
            if row.item_revision in others:
                row.item_revision = part
        cad.save(ignore_permissions=True)  # no role writes CAD files
