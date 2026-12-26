# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Why the current user cannot change a part, asked before a save that would stop everything else."""

import frappe

from chatnext_plm.chatnext_plm.approvals import change_awaiting_release

REVISION = "PLM Item Revision"
HIDDEN, STATE, READ_ONLY, CHANGE = "hidden", "state", "read_only", "change"


def barrier(part):
    """Return (kind, detail), or None. Do not name or describe a part that is HIDDEN."""
    if not frappe.has_permission(REVISION, "read", part):
        return HIDDEN, None
    if part.state != "Draft":
        return STATE, part.state
    if not frappe.has_permission(REVISION, "write", part):
        return READ_ONLY, None
    change = change_awaiting_release("item_revision_to", part.name)
    return (CHANGE, change["name"]) if change else None
