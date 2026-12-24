# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""What an engineer's Draft revision is waiting on. Framework-free."""
from chatnext_plm.logic import eco_logic

RAISE = "Raise a change"


def waiting_on(change=None, checked_out=None, needs_bom=False):
    """The first thing in the way. ``change`` is (name, state) of the open change order."""
    name, state = change or (None, None)
    if state == eco_logic.APPROVED:
        return "Release of %s" % name
    if state and state != eco_logic.DRAFT:
        return "Approval of %s" % name
    if checked_out:
        return "Check in %s" % checked_out
    if needs_bom:
        return "Add a BOM"
    return "Send %s for approval" % name if state else RAISE
