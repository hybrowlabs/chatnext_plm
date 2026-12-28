# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Links from Draft parts to the documents of SolidWorks files. Other parts keep the links they were released with.

A Draft part that this user cannot change keeps its links as well. Each function that writes returns a Problem for it.
"""

import frappe

from chatnext_plm.cad.integration import part_access

DOCUMENT, REVISION, FILE = "PLM Document", "PLM Item Revision", "PLM CAD File"


def draft_parts(documents):
    """Names of the Draft parts that link to one of these documents."""
    linked = frappe.get_all("PLM Document Link", pluck="parent", filters={
        "document": ["in", list(documents)], "parenttype": REVISION})
    return sorted(frappe.get_all(REVISION, pluck="name", filters={
        "name": ["in", linked], "state": "Draft"})) if linked else []


def add(document, parts):
    problems = []
    for part in _drafts(parts):
        links = [(row.document, row.usage) for row in part.documents or []]
        if document not in dict(links):
            problems += _save(part, [*links, (document, "Reference")], document)
    return problems


def replace(old, new):
    """Every Draft part that links to an old document links to the new one."""
    return [problem for part in (_drafts(draft_parts(old)) if old else [])
            for problem in _put(part, dict.fromkeys(old, new))]


def follow(part):
    """A new part revision takes over Released documents. Let it use a newer Draft of a SolidWorks file."""
    problems = []
    for draft in _drafts([part]):
        newer = {row.document: _newer(row.document) for row in draft.documents or []}
        problems += _put(draft, {old: new for old, new in newer.items() if new})
    return problems


def _put(part, newer):
    rows = {}
    for row in part.documents or []:
        rows.setdefault(newer.get(row.document, row.document), row.usage)
    before = [row.document for row in part.documents or []]
    if list(rows) == before:
        return []
    return _save(part, rows.items(), next((name for name in rows if name not in before), before[0]))


def _save(part, links, added):
    problem = part_access.not_linked(frappe.db.get_value(DOCUMENT, added, "title") or added, part)
    if problem:
        return [problem]
    part.set("documents", [])
    for document, usage in links:
        part.append("documents", {"document": document, "usage": usage})
    part.save()
    return []


def _newer(document):
    draft = frappe.db.get_value(DOCUMENT, {"supersedes": document, "state": "Draft"}, "name")
    used = draft and any(frappe.db.get_value(FILE, {field: draft}, "name")
                         for field in ("document", "step_document", "pdf_document"))
    return draft if used else None


def _drafts(names):
    parts = [frappe.get_doc(REVISION, name, for_update=True) for name in names]
    return [part for part in parts if part.state == "Draft"]
