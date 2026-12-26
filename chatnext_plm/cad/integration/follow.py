# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Points a CAD file at a revision that was made in the browser, as soon as that revision is Released.

A file whose Draft was given up goes back to the Released document.
"""

import frappe

from chatnext_plm.cad.integration import history
from chatnext_plm.cad.logic import file_names

DOCUMENT, REVISION, FILE, CONFIGURATION = (
    "PLM Document", "PLM Item Revision", "PLM CAD File", "PLM CAD Configuration")


def state_changed(doctype, name, old_state, new_state):
    """``plm_lifecycle_events``: a part and its document may be released in any order."""
    if (doctype, old_state, new_state) == (DOCUMENT, "Draft", "Obsolete"):
        _go_back(name)
    elif doctype == DOCUMENT and new_state == "Released":
        _follow_document(name)
    elif doctype == REVISION and new_state == "Released":
        _follow_part(name)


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


def _go_back(name):
    for file in frappe.get_all(FILE, filters={"document": name}, pluck="name"):
        cad = frappe.get_doc(FILE, file, for_update=True)
        for older in history.documents(cad)[1:]:
            row = frappe.db.get_value(DOCUMENT, older, ["state", "file"], as_dict=True)
            if row.state == "Released" and file_names.cad_type(row.file or "") == cad.cad_type:
                cad.document = older
                cad.save(ignore_permissions=True)  # no role writes CAD files
                break


def _follow_part(name):
    # A part has one open revision at a time, so the one that is released now is the newest.
    number = frappe.db.get_value(REVISION, name, "part_number")
    others = frappe.get_all(REVISION, filters={"part_number": number, "name": ["!=", name]}, pluck="name")
    files = frappe.get_all(CONFIGURATION, pluck="parent", filters={
        "item_revision": ["in", others], "parenttype": FILE}) if others else []
    for file in sorted(set(files)):
        cad = frappe.get_doc(FILE, file, for_update=True)
        for row in cad.configurations:
            if row.item_revision in others:
                row.item_revision = name
        cad.save(ignore_permissions=True)  # no role writes CAD files
