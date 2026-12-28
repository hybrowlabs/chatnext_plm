# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Starts the next revision of a Released file: its part, its document, and a check-out for the caller."""

import frappe

from chatnext_plm.cad.integration import checkout, history, part_links, registration
from chatnext_plm.cad.logic import file_names
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import refuse, translated
from chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision import new_revision

DOCUMENT, REVISION, FILE, REFERENCE = "PLM Document", "PLM Item Revision", "PLM CAD File", "PLM CAD Reference"
LINK = ("parent_file", "child_file", "child_document", "child_version", "configuration", "kind")


def start(cad, where):
    """Revise a file. A repeated request, or a revision begun in the browser, continues that Draft."""
    checkout.refuse_library_part(cad)
    # The lock makes a second request wait, and shows it what the first one stored.
    cad = frappe.get_doc(FILE, cad.name, for_update=True)
    old, document = cad.document, newest(cad.document)
    if document.state == "Released":
        document = newest(document.revise())
    elif document.name == old and not (document.supersedes and document.checked_out_by == frappe.session.user):
        refuse([Problem(_("{0} is {1}. Only a Released file can be revised."), cad.file_name, document.state)],
               frappe._("Cannot revise"))
    problems = []
    if document.name != old:
        problems += _move(cad, document)
        problems += part_links.replace(history.replaced(document.name), document.name)
    checkout.take(cad, where)
    if not document.version:
        _keep_last_version(cad, document)
        checkout.take(cad, where)  # the check-in ended the check-out
    return {**registration.answer(cad), "warnings": list(dict.fromkeys(translated(each) for each in problems))}


def newest(name):
    """The last document that replaces this one, or the document itself. Locked."""
    document = frappe.get_doc(DOCUMENT, name, for_update=True)
    while successor := frappe.db.get_value(
            DOCUMENT, {"supersedes": document.name, "state": ["!=", "Obsolete"]}, "name", for_update=True):
        document = frappe.get_doc(DOCUMENT, successor, for_update=True)
    return document


def _move(cad, document):
    """The file and its configurations now stand for the new records. Return a Problem for each link not made."""
    parts = {row.item_revision: None for row in cad.configurations or [] if row.item_revision}
    parts = {name: _next_part(name) for name in sorted(parts)}
    cad.document = document.name
    for row in cad.configurations or []:
        row.item_revision = parts.get(row.item_revision)
    cad.save(ignore_permissions=True)  # no role writes CAD files
    return [problem for name in sorted(set(parts.values())) for problem in part_links.follow(name)]


def _next_part(name):
    """The Draft revision of this part, or a new one."""
    number = frappe.db.get_value(REVISION, name, "part_number")
    revisions = frappe.get_all(REVISION, filters={"part_number": number}, fields=["name", "state"],
                               order_by="creation desc")
    draft = next((row.name for row in revisions if row.state == "Draft"), None)
    released = next((row.name for row in revisions if row.state == "Released"), name)
    return draft or new_revision(released)


def _keep_last_version(cad, document):
    """Store the Released file as version 1, so that assemblies and other engineers can still open it."""
    document = frappe.get_doc(DOCUMENT, document.name, for_update=True)  # it is checked out since
    source = frappe.get_doc(DOCUMENT, document.supersedes)
    if file_names.cad_type(source.file or "") != cad.cad_type:
        return
    document.check_in(source.file, frappe._("The same as version {0} of {1}").format(source.version, source.name))
    for row in frappe.get_all(REFERENCE, fields=list(LINK), filters={
            "parent_document": source.name, "parent_version": source.version}):
        link = frappe.get_doc({"doctype": REFERENCE, **{field: row.get(field) for field in LINK},
                               "parent_document": document.name, "parent_version": document.version})
        link.insert(ignore_permissions=True)  # no role writes links
