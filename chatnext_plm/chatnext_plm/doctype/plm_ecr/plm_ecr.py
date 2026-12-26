# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

from html import escape

import frappe
from frappe import _
from frappe.model.document import Document

from chatnext_plm.api.guard import require_names

DRAFT, CANCELLED = "Draft", "Cancelled"
REVIEWED = ("title", "severity", "source_type", "source_ref_doctype", "source_ref_name",
            "problem_statement", "proposed_solution")


class PLMECR(Document):
    """Change request. Its workflow says who moves it; a PLM ECO answers an Approved one."""

    def validate(self):
        before = self.get_doc_before_save()
        if not before:
            self.state = DRAFT
            self.linked_eco = None
            return
        self.linked_eco = before.linked_eco  # written by the ECO only
        if before.state != DRAFT and any(
                (before.get(f) or None) != (self.get(f) or None) for f in REVIEWED):
            frappe.throw(_("A change request can only be edited while it is a Draft"))
        if self.state == CANCELLED and self.linked_eco:
            frappe.throw(_("Cancel the change order {0} first").format(self.linked_eco))

    def on_trash(self):
        if self.state not in (DRAFT, CANCELLED):
            frappe.throw(_("Only a Draft or Cancelled change request can be deleted"))


@frappe.whitelist(methods=["POST"])
def reject(name, reason):
    """Reject a change request and say why, so that its author can rework it."""
    from frappe.model.workflow import apply_workflow

    require_names(name)
    reason = reason.strip() if isinstance(reason, str) else ""
    if not reason:
        frappe.throw(_("Give a reason for the rejection"))
    frappe.flags.plm_ecr_reason = reason  # for the mail to the author
    doc = apply_workflow(frappe.get_doc("PLM ECR", name), "Reject")
    doc.add_comment("Comment", text=escape(_("Rejected: {0}").format(reason)))
    return doc.state
