# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Finds stored SolidWorks files by file name, title or part number."""

import frappe

from chatnext_plm.cad.integration import status
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import refuse

DOCUMENT, REVISION, FILE = "PLM Document", "PLM Item Revision", "PLM CAD File"
SHORTEST, PAGE = 2, 50


def answer(text, page):
    """One page of files with the same rows as a status, and whether there are more."""
    text = text.strip() if isinstance(text, str) else ""
    if len(text) < SHORTEST:
        refuse([Problem(_("Type at least {0} characters."), SHORTEST)], frappe._("Search"))
    like = ["like", f"%{text}%"]
    # get_list leaves out every record this user may not read.
    found = frappe.get_list(
        FILE, filters={"is_library": 0}, pluck="file_name", order_by="file_name, name",
        or_filters=[["file_name", *like],
                    ["document", "in", _names(DOCUMENT, "title", like)],
                    ["name", "in", _files_of(_names(REVISION, "part_number", like))]],
        limit_start=(page - 1) * PAGE, limit=PAGE + 1)
    rows = status.rows([{"file_name": name} for name in found[:PAGE]])
    return {"files": rows, "page": page, "more": len(found) > PAGE}


def _names(doctype, field, like):
    return frappe.get_list(doctype, filters={field: like}, pluck="name", limit=0) or [""]


def _files_of(revisions):
    return frappe.get_all("PLM CAD Configuration", pluck="parent", filters={
        "item_revision": ["in", revisions], "parenttype": FILE}) or [""]
