# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import now, require_roles
from chatnext_plm.chatnext_plm.notifications import users_by_role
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
            fields=["parent", "approver_role", "user", "decision"]):
        if (row.get("decision") or "Pending") == "Pending":
            pending.setdefault(row["parent"], []).append(row.get("user") or row.get("approver_role"))
    for eco in ecos:
        if eco["state"] == "Approved":
            eco["waiting_on"] = "release"
        else:
            eco["waiting_on"] = ", ".join(pending.get(eco["name"], [])) if eco["state"] == "In Approval" else ""
    return ecos


@frappe.whitelist()
def get_release_lists():
    """Changes to release now, and changes still waiting for decisions."""
    require_roles(*ROLES)
    ecos = frappe.get_list(
        "PLM ECO", filters={"state": ["in", list(persona.ECO_OPEN_STATES)]},
        fields=["name", "title", "state", "eco_type", "priority", "effective_date", "submitted_on"],
        order_by="submitted_on asc", limit_page_length=0)
    return {"ready": [e for e in ecos if e["state"] == "Approved"],
            "in_review": [e for e in ecos if e["state"] != "Approved"]}


def _eco(name):
    doc = frappe.get_doc("PLM ECO", name)
    doc.check_permission("read")
    return doc


@frappe.whitelist()
def get_release_preview(eco):
    """What releasing would change, and why it would be refused."""
    require_roles(*ROLES)
    doc = _eco(eco)
    problems, plan = doc.release_check()
    return {
        "eco": doc.name, "state": doc.state, "effective_date": doc.get("effective_date"),
        "impact_summary": doc.get("impact_summary"), "problems": problems,
        "revisions": [{"name": n, "new_state": s} for n, s in plan["revisions"].items()],
        "boms": [{"release": r.bom_to, "replaces": r.bom_from if r.bom_from != r.bom_to else None}
                 for r in doc.get("affected_items") if r.bom_to],
    }


@frappe.whitelist()
def get_eligible_approvers(eco, approval_row):
    """Users a Pending row can be given to: they hold its role, may decide, and did not
    create or request the change."""
    require_roles(*ROLES)
    doc = _eco(eco)
    row = next((r for r in doc.get("approvals")
                if r.name == approval_row and r.decision == "Pending"), None)
    if not row:
        frappe.throw("No such pending approval row")
    holders = users_by_role([row.approver_role, *eco_logic.DECIDER_ROLES])
    deciders = {u for role in eco_logic.DECIDER_ROLES for u in holders.get(role, [])}
    return [{"user": u, "full_name": frappe.db.get_value("User", u, "full_name")}
            for u in sorted(set(holders[row.approver_role]) & deciders)
            if u != row.user and not eco_logic.is_own_eco(u, doc.get("owner"), doc.get("requested_by"))]


def _day(value):
    return str(value)[:10] if value else None


@frappe.whitelist()
def get_schedule():
    """Changes with a start and end day, for the Table, Gantt and Calendar views.

    Starts at submission (creation while a Draft); ends at release, else the effective
    date, else is open.
    """
    require_roles(*ROLES)
    ecos = frappe.get_list(
        "PLM ECO",
        fields=["name", "title", "state", "eco_type", "priority", "creation", "submitted_on",
                "released_on", "effective_date"],
        order_by="modified desc", limit_page_length=500)
    for eco in ecos:
        eco["start"] = _day(eco.get("submitted_on") or eco.get("creation"))
        eco["end"] = _day(eco.get("released_on") or eco.get("effective_date"))
    return ecos


@frappe.whitelist()
def get_release_sync(eco):
    """Where each released revision and BOM of a change stands in ERPNext.

    Retry a failed one with admin.retry_sync, which managers may call.
    """
    require_roles(*ROLES)
    rows = _eco(eco).get("affected_items")
    out = []
    for doctype, field, target in (("PLM Item Revision", "item_revision_to", "erpnext_item"),
                                   ("PLM BOM", "bom_to", "erpnext_bom")):
        for name in [r.get(field) for r in rows if r.get(field)]:
            found = frappe.db.get_value(
                doctype, name, ["sync_status", "sync_error", target], as_dict=True) or {}
            out.append({"doctype": doctype, "name": name, "sync_status": found.get("sync_status"),
                        "sync_error": found.get("sync_error"), "target": found.get(target),
                        "can_retry": found.get("sync_status") == "Failed"})
    return out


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
