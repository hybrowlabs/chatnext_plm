# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Who created a record, and that they do not decide on it themselves.

``before_validate`` handlers, so the controllers' own checks see the stored author.
"""

import frappe
from frappe import _


def keep_author(doc, method=None):
    """Frappe sets the owner on insert, but a later save writes whatever the request sent."""
    before = doc.get_doc_before_save()
    if before:
        doc.owner, doc.creation = before.owner, before.creation


def refuse_own_approval(doc, method=None):
    """Apply the workflow's self-approval setting, which Frappe checks for its action button only."""
    before = doc.get_doc_before_save()
    if not before or before.state == doc.state:
        return
    from frappe.model.workflow import get_transitions, get_workflow_name, has_approval_access

    if not get_workflow_name(doc.doctype):
        return
    steps = [t for t in get_transitions(before) if t["next_state"] == doc.state]
    # Without a step, Frappe itself refuses the change.
    if steps and not any(has_approval_access(frappe.session.user, before, t) for t in steps):
        frappe.throw(_("You created this record, so someone else has to move it to {0}.").format(_(doc.state)),
                     frappe.PermissionError)
