# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Why the current user cannot change a part or a BOM, asked before a save that would stop everything else."""

import frappe

from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.chatnext_plm.approvals import change_awaiting_release

CHANGE_FIELD = {"PLM Item Revision": "item_revision_to", "PLM BOM": "bom_to"}
HIDDEN, STATE, READ_ONLY, CHANGE = "hidden", "state", "read_only", "change"


def barrier(record):
    """Return (kind, detail), or None. Do not name or describe a record that is HIDDEN."""
    if not frappe.has_permission(record.doctype, "read", record):
        return HIDDEN, None
    if record.state != "Draft":
        return STATE, record.state
    if not frappe.has_permission(record.doctype, "write", record):
        return READ_ONLY, None
    change = change_awaiting_release(CHANGE_FIELD[record.doctype], record.name)
    return (CHANGE, change["name"]) if change else None


def not_linked(label, part):
    """Why this part cannot take the document with this label, or None."""
    kind, detail = barrier(part) or (None, None)
    if kind == HIDDEN:
        return Problem(_("{0} is not linked to one part, because you may not see that part."), label)
    if kind == STATE:
        return Problem(_("{0} is not linked to part {1}, because that is {2}."), label, part.name, detail)
    if kind == READ_ONLY:
        return Problem(_("{0} is not linked to part {1}, because you may not change that part."), label, part.name)
    if kind == CHANGE:
        return Problem(_("{0} is not linked to part {1}, because change {2} waits to release it as it is."),
                       label, part.name, detail)
    return None
