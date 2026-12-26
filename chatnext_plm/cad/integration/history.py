# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The stored versions of a SolidWorks file, also those from before a revision."""

import frappe

from chatnext_plm import extensions
from chatnext_plm.cad.logic import file_names
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import refuse
from chatnext_plm.integration import cad_files, download_log, file_response

DOCUMENT = "PLM Document"


def version_row(cad, document=None, version=None):
    """The document and the row of one version. Without a version, the latest one."""
    document = document or cad.document
    if document not in documents(cad):
        refuse([Problem(_("{0} does not belong to {1}."), document, cad.file_name)], frappe._("Not found"))
    if not version and not frappe.db.get_value(DOCUMENT, document, "version"):
        refuse([Problem(_("{0} has not been checked in yet."), cad.file_name)], frappe._("Nothing to open"))
    return cad_files.version_row(document, version)


def documents(cad):
    """The document of the file and every document it replaces, the newest first."""
    return chain(cad.document)


def chain(name):
    """This document and every document it replaces, the newest first."""
    found = []
    while name and name not in found:
        found.append(name)
        name = frappe.db.get_value(DOCUMENT, name, "supersedes")
    return found


def replaced(name):
    """Every document before this one, and Obsolete ones that replaced one of those."""
    found, older = [], frappe.db.get_value(DOCUMENT, name, "supersedes")
    while older and older not in found:
        found.append(older)
        older = frappe.db.get_value(DOCUMENT, older, "supersedes")
    if not found:
        return []
    return found + frappe.get_all(DOCUMENT, pluck="name", filters={
        "supersedes": ["in", found], "state": "Obsolete", "name": ["not in", [*found, name]]})


def send(cad, document, version):
    """The original bytes of one version, as a download that is written to the log."""
    doc, row = version_row(cad, document, version)
    title = frappe._("Cannot download")
    if file_names.cad_type(row.file) != cad.cad_type:
        refuse([Problem(_("Version {0} of {1} is not a SolidWorks file. Open it in the browser."),
                        row.version, cad.file_name)], title)
    file = cad_files.own_file(doc.name, row.file, row.checked_in_by)
    if extensions.handlers("plm_document_download_transformers"):
        content = cad_files.content_of(file)
        if extensions.transform_download(doc.name, row.file, content) != content:
            refuse([Problem(_("This site changes files on download, for example to add a watermark. A changed "
                              "SolidWorks file could be damaged, so {0} is not sent. Ask an administrator."),
                            cad.file_name)], title)
    size, chunks = cad_files.stored(file)
    download_log.record(doc.name, row.version, row.file, size)
    return file_response.attachment(cad.file_name, size, chunks)
