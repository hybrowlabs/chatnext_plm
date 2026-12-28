# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Keeps the STEP or PDF copy of a file as a PLM Document of its own."""

import frappe

from chatnext_plm.cad.integration import checkout, history, part_links, revise
from chatnext_plm.cad.integration.part_properties import part_of
from chatnext_plm.cad.logic import copies
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import refuse, translated

DOCUMENT, FILE = "PLM Document", "PLM CAD File"


def store(cad, sent, version):
    """Add each copy as a version of its document. Return the warnings."""
    warnings = [Problem(_("{0} came without a new {1} copy. The copy in PLM shows an earlier version."),
                        cad.file_name, kind) for kind in copies.left_behind(cad, sent)]
    for copy in sent:
        document, not_linked = _draft(cad, copy["kind"])
        warnings += not_linked
        if document.checked_out_by:
            warnings.append(Problem(
                _("The {0} copy of {1} is not stored, because {2} has checked out {3}."), copy["kind"],
                cad.file_name, checkout.person(document.checked_out_by), document.name))
            continue
        document.check_out()
        document.check_in(copy["file_url"], frappe._("From version {0} of {1}").format(version, cad.file_name))
        if document.versions[-1].sha256 != copy["sha256"]:
            refuse([Problem(_("The {0} copy of {1} was damaged during upload. Try again."),
                            copy["kind"], cad.file_name)], frappe._("Cannot check in"))
    return list(dict.fromkeys(translated(warning) for warning in warnings))


def _draft(cad, kind):
    """Return (the document of this copy, ready for a new version; a Problem for each part not linked to it)."""
    problems = []
    field, doc_type, *_rest = copies.KINDS[kind]
    current = cad.get(field)
    document = revise.newest(current) if current else None
    if document and document.state == "Released":
        document = frappe.get_doc(DOCUMENT, document.revise(), for_update=True)
    if not document or document.state != "Draft":
        title = frappe.db.get_value(DOCUMENT, cad.document, "title")
        document = frappe.get_doc({"doctype": DOCUMENT, "doc_type": doc_type,
                                   "title": f"{title[:140 - len(kind) - 3]} ({kind})"}).insert()
    if document.name != current:
        frappe.db.set_value(FILE, cad.name, {field: document.name})
        cad.set(field, document.name)
        problems += part_links.replace({current, *history.replaced(document.name)} - {None, ""}, document.name)
    part = part_of(cad)
    problems += part_links.add(document.name, [part] if part else part_links.draft_parts([cad.document]))
    return document, problems
