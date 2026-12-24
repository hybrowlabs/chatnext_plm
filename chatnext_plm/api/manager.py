# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import now, require_roles
from chatnext_plm.logic import eco_logic, persona

ROLES = ("PLM Manager",)
AGING_DAYS = 5


def _open_ecos():
    return frappe.get_list(
        "PLM ECO", filters={"state": ["in", list(persona.ECO_OPEN_STATES)]},
        fields=["name", "title", "state", "submitted_on", "modified"])


@frappe.whitelist()
def get_stuck_ecos(min_days=AGING_DAYS):
    require_roles(*ROLES)
    ecos = persona.aging(_open_ecos(), now(), int(min_days))
    pending = {}
    for row in frappe.get_all(
            "PLM ECO Approval",
            filters={"parent": ["in", [e["name"] for e in ecos] or [""]], "parenttype": "PLM ECO"},
            fields=["parent", "approver_role", "user", "decision", "stage"]):
        pending.setdefault(row["parent"], []).append(row)
    for eco in ecos:
        if eco["state"] == "Approved":
            eco["waiting_on"] = "release"
        else:
            rows = eco_logic.current_rows(pending.get(eco["name"], [])) if eco["state"] == "In Approval" else []
            eco["waiting_on"] = ", ".join(r.get("user") or r.get("approver_role") for r in rows)
    return ecos


@frappe.whitelist()
def reassign_approver(eco, approval_row, user):
    """Point a Pending approval row at another user."""
    require_roles(*ROLES)
    doc = frappe.get_doc("PLM ECO", eco)
    doc.check_permission("write")
    for row in doc.get("approvals"):
        if row.name == approval_row and row.decision == "Pending":
            if not user or row.approver_role not in frappe.get_roles(user):
                frappe.throw("The new approver must hold the role " + row.approver_role)
            # The row then waits for this user alone, so they must be able to act.
            if not frappe.db.get_value("User", user, "enabled"):
                frappe.throw("The new approver is disabled")
            if not set(eco_logic.DECIDER_ROLES) & set(frappe.get_roles(user)):
                frappe.throw("The new approver also needs one of these roles: "
                             + ", ".join(eco_logic.DECIDER_ROLES))
            if eco_logic.is_own_eco(user, doc.get("owner"), doc.get("requested_by")):
                frappe.throw("The creator or requester of an ECO cannot approve it")
            row.user = user
            frappe.flags.plm_approvals_by_server = True
            try:
                doc.save()
            finally:
                frappe.flags.plm_approvals_by_server = False
            return {"eco": eco, "row": approval_row, "user": user}
    frappe.throw("No such pending approval row")


@frappe.whitelist()
def card_aging_ecos(filters=None):
    require_roles(*ROLES)
    return {"value": len(persona.aging(_open_ecos(), now(), AGING_DAYS)), "fieldtype": "Int"}
