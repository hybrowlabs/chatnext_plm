# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Released documents of a part on its ERPNext Item (docs/03 section 2).

The Item gets its own File records pointing at the stored files; PLM keeps the
master copy. Only records marked here are ever removed. Whoever can read the
Item can read them.
"""

import frappe

from chatnext_plm import extensions

MARKER = "plm_released_document"


def _released_files(item):
    """``{file_url: document}`` for the Released documents of the Item's Released revision
    that no other app keeps off the Item."""
    revisions = frappe.get_all("PLM Item Revision", pluck="name",
                               filters={"erpnext_item": item, "state": "Released"})
    if not revisions:
        return {}
    documents = frappe.get_all("PLM Document Link", pluck="document",
                               filters={"parent": ["in", revisions], "parenttype": "PLM Item Revision"})
    if not documents:
        return {}
    return {d.file: d.name for d in frappe.get_all(
        "PLM Document", filters={"name": ["in", documents], "state": "Released"},
        fields=["name", "file"])
            if d.file and extensions.goes_on_item(d.name, item)}


def _attach(item, file_url, document):
    """Copy the document's File record to the Item without rewriting the stored file."""
    for filters in ({"attached_to_doctype": "PLM Document", "attached_to_name": document}, {}):
        names = frappe.get_all("File", filters=dict(filters, file_url=file_url), pluck="name")
        if names:
            frappe.get_doc("File", names[0]).create_attachment_copy(
                "Item", item, attached_to_field=MARKER, ignore_permissions=True)
            return


def refresh(item):
    """Make the Item's PLM attachments match. Safe to repeat; one file that cannot be attached does not stop it."""
    if not item:
        return
    wanted = _released_files(item)
    attached = frappe.get_all("File", filters={"attached_to_doctype": "Item", "attached_to_name": item},
                              fields=["name", "file_url", "attached_to_field"])
    for row in attached:
        if row.attached_to_field == MARKER and row.file_url not in wanted:
            frappe.delete_doc("File", row.name, ignore_permissions=True)
    present = {row.file_url for row in attached}
    for file_url, document in wanted.items():
        if file_url in present:
            continue
        try:
            _attach(item, file_url, document)
        except Exception:
            # A missing file or an attachment limit must not fail the Item sync.
            frappe.log_error(title=f"PLM could not attach {document} to Item {item}")


def queue_for_document(document):
    """Refresh, after commit, the Items of the Released revisions that link *document*."""
    if frappe.db.get_single_value("PLM Settings", "enable_release_sync") == 0:
        return
    revisions = frappe.get_all("PLM Document Link", pluck="parent",
                               filters={"document": document, "parenttype": "PLM Item Revision"})
    if not revisions:
        return
    items = frappe.get_all("PLM Item Revision", pluck="erpnext_item",
                           filters={"name": ["in", revisions], "state": "Released"})
    for item in sorted({i for i in items if i}):
        frappe.enqueue("chatnext_plm.integration.item_files.refresh", item=item,
                       enqueue_after_commit=True)
