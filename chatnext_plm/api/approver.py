# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import now, require_roles, session_roles, session_user
from chatnext_plm.chatnext_plm import bom_data
from chatnext_plm.logic import bom as bom_logic
from chatnext_plm.logic import eco_logic, persona

ROLES = ("PLM Approver", "PLM Quality Manager")


def _waiting_ecos(user, roles):
    names = []
    for eco in frappe.get_list("PLM ECO", filters={"state": "In Approval"},
                               fields=["name", "title", "eco_type", "priority", "state", "submitted_on", "modified", "owner",
                                       "requested_by",
                                       "reason", "impact_summary"]):
        if eco_logic.is_own_eco(user, eco.pop("owner", None), eco.pop("requested_by", None)):
            continue
        rows = frappe.get_all(
            "PLM ECO Approval", filters={"parent": eco["name"], "parenttype": "PLM ECO"},
            fields=["approver_role", "user", "decision"])
        if persona.pending_rows_for(rows, user, roles):
            names.append(eco)
    return names


def _bom_changes(old, new):
    """Line differences of two BOMs, if the caller may read both."""
    if not (old and new and all(frappe.has_permission("PLM BOM", "read", doc=n) for n in (old, new))):
        return []
    return bom_logic.describe_diff(
        bom_logic.diff_lines(bom_data.lines_of(old), bom_data.lines_of(new)))


def _changes(eco):
    """What each affected item changes, short enough to read on a phone."""
    lines = []
    for r in frappe.get_all(
            "PLM ECO Item", filters={"parent": eco, "parenttype": "PLM ECO"},
            fields=["item_revision_from", "item_revision_to", "bom_from", "bom_to",
                    "change_description"]):
        pair = [r.get("item_revision_from") or r.get("bom_from"),
                r.get("item_revision_to") or r.get("bom_to")]
        line = " → ".join(p for p in pair if p)
        lines.append(": ".join(p for p in (line, r.get("change_description")) if p))
        lines.extend(_bom_changes(r.get("bom_from"), r.get("bom_to")))
    return "\n".join(lines)


@frappe.whitelist()
def get_queue():
    require_roles(*ROLES)
    rows = persona.aging(_waiting_ecos(session_user(), session_roles()), now(), 0)
    for eco in rows:
        eco["changes"] = _changes(eco["name"])
    return rows


@frappe.whitelist()
def get_eco_review(eco):
    """ECO, affected items, impact summary for review. Read-only."""
    require_roles(*ROLES)
    doc = frappe.get_doc("PLM ECO", eco)
    doc.check_permission("read")
    return {
        "eco": {k: doc.get(k) for k in ("name", "title", "eco_type", "reason", "priority", "state",
                                         "impact_summary", "effective_date")},
        "items": [r.as_dict() for r in doc.get("affected_items")],
    }


@frappe.whitelist()
def decide(eco, decision, comment=None):
    """Record the caller's decision on their own pending approval row."""
    require_roles(*ROLES)
    persona.validate_decision(decision, comment)
    user, roles = session_user(), session_roles()
    doc = frappe.get_doc("PLM ECO", eco)
    if doc.state != "In Approval":
        frappe.throw("ECO is not in approval")
    if eco_logic.is_own_eco(user, doc.get("owner"), doc.get("requested_by")):
        frappe.throw("You cannot approve or reject your own ECO")
    rows = [r.as_dict() for r in doc.get("approvals")]
    updated = persona.apply_decision(rows, user, roles, decision, comment, now())
    for row, new in zip(doc.get("approvals"), updated):
        if row.decision != new["decision"]:
            row.decision, row.comment = new["decision"], new["comment"]
            row.decided_on, row.user = new["decided_on"], new["user"]
    status = eco_logic.approval_status(updated)
    doc.state = {"approved": eco_logic.APPROVED, "rejected": eco_logic.REJECTED}.get(status, doc.state)
    doc.flags.ignore_permissions = True  # only the caller's own approval row changed
    frappe.flags.plm_approvals_by_server = True
    try:
        doc.save()
    finally:
        frappe.flags.plm_approvals_by_server = False
    return {"eco": eco, "decision": decision, "state": doc.state}


@frappe.whitelist()
def card_waiting_for_me(filters=None):
    require_roles(*ROLES)
    return {"value": len(_waiting_ecos(session_user(), session_roles())), "fieldtype": "Int"}


@frappe.whitelist()
def card_oldest_waiting_days(filters=None):
    require_roles(*ROLES)
    rows = persona.aging(_waiting_ecos(session_user(), session_roles()), now(), 0)
    return {"value": rows[0]["days_waiting"] if rows else 0, "fieldtype": "Int"}
