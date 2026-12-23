# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Guards for the files behind document versions: usable at check-in, unchanged afterwards.

PLM Document is not submittable, so Frappe's own protection of attached files
does not apply to it.
"""

import frappe
from frappe import _


def _holders(file_url):
    """Documents that record *file_url* as a version."""
    if not file_url:
        return []
    return frappe.get_all("PLM Document Version",
                          filters={"file": file_url, "parenttype": "PLM Document"}, pluck="parent")


def _attached_to_holder(file_doc, holders):
    return file_doc.get("attached_to_doctype") == "PLM Document" and file_doc.get("attached_to_name") in holders


def _refuse():
    frappe.throw(_("This file is a version of a controlled document and cannot be changed or removed."))


def check_usable(document, file_url):
    """Refuse a check-in of a path with no File behind it, or one the caller cannot read.

    Frappe only logs a failed attach, so the version would be recorded without its file.
    """
    if not file_url or file_url.startswith(("http://", "https://")):
        return
    for name in frappe.get_all("File", filters={"file_url": file_url}, pluck="name"):
        file_doc = frappe.get_doc("File", name)
        if (file_doc.owner == frappe.session.user or _attached_to_holder(
                {"attached_to_doctype": file_doc.attached_to_doctype,
                 "attached_to_name": file_doc.attached_to_name}, [document])
                or file_doc.has_permission("read")):
            return
    frappe.throw(_("Attach a file that you uploaded or can open."))


def before_validate(doc, method=None):
    # Earlier than validate: Frappe moves the file on disk there when its privacy changes.
    before = doc.get_doc_before_save()
    if not before:
        return
    holders = _holders(before.get("file_url"))
    if not holders:
        return
    changed = any(doc.get(f) != before.get(f) for f in ("file_url", "is_private"))
    moved = _attached_to_holder(before, holders) and any(
        doc.get(f) != before.get(f) for f in ("attached_to_doctype", "attached_to_name"))
    if changed or moved:
        _refuse()


def on_trash(doc, method=None):
    holders = _holders(doc.get("file_url"))
    if not holders:
        return
    # A spare upload of the same content may go; the document's own copy and the last one may not.
    if _attached_to_holder(doc, holders) or not frappe.get_all(
            "File", filters={"file_url": doc.get("file_url"), "name": ["!=", doc.get("name")]}, pluck="name"):
        _refuse()
