# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Keeps a part from being released while somebody still works on its SolidWorks files."""

import frappe
from frappe import _

from chatnext_plm.cad.integration import checkout

FILE, CONFIGURATION, DOCUMENT = "PLM CAD File", "PLM CAD Configuration", "PLM Document"


def guard(doc):
    """``plm_release_guards``: one reason for each file of this part that is checked out."""
    if doc.doctype != "PLM Item Revision":
        return []
    files = frappe.get_all(CONFIGURATION, filters={"item_revision": doc.name, "parenttype": FILE}, pluck="parent")
    # A drawing has no configuration. The part only links to its document.
    linked = [row.document for row in doc.get("documents") or []]
    rows = frappe.get_all(FILE, filters={"name": ["in", files]}, fields=["file_name", "document"]) if files else []
    rows += frappe.get_all(
        FILE, filters={"document": ["in", linked]}, fields=["file_name", "document"]) if linked else []
    names = {row.document: row.file_name for row in rows if row.document}
    held = frappe.get_all(DOCUMENT, filters={"name": ["in", list(names)], "checked_out_by": ["is", "set"]},
                          fields=["name", "checked_out_by"]) if names else []
    return [_("{0}: {1} is checked out by {2}. Check it in first.").format(
        doc.name, names[row.name], checkout.person(row.checked_out_by)) for row in held]
