# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import datetime
import json

import frappe
from frappe import _

from chatnext_plm.api import engineer
from chatnext_plm.api.guard import (
    named,
    now,
    require_names,
    require_roles,
    session_user,
    today_date,
    whole_number,
)
from chatnext_plm.chatnext_plm import bom_data, notifications
from chatnext_plm.logic import eco_logic, eco_release, persona

ROLES = ("PLM Manager",)
AGING_DAYS = 5
#: How far back the schedule looks for changes that are done, unless asked for more.
SCHEDULE_DAYS = 90
UNDECIDED_STATES = (eco_logic.DRAFT, *persona.ECO_OPEN_STATES)


def _open_ecos():
    return frappe.get_list(
        "PLM ECO", filters={"state": ["in", list(persona.ECO_OPEN_STATES)]},
        fields=["name", "title", "state", "submitted_on", "modified"])


@frappe.whitelist()
def get_stuck_ecos(min_days=AGING_DAYS):
    require_roles(*ROLES)
    ecos = persona.aging(_open_ecos(), now(), whole_number(min_days))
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


@frappe.whitelist(methods=["POST"])
def reassign_approver(eco, approval_row, user):
    """Point a Pending approval row at another user."""
    require_roles(*ROLES)
    require_names(eco, approval_row)
    named(user)
    doc = frappe.get_doc("PLM ECO", eco)
    doc.check_permission("write")
    for row in doc.get("approvals"):
        if row.name == approval_row and row.decision == "Pending":
            if not user or row.approver_role not in frappe.get_roles(user):
                frappe.throw(_("The new approver must hold the role {0}").format(row.approver_role))
            # The row then waits for this user alone, so they must be able to act.
            if not frappe.db.get_value("User", user, "enabled"):
                frappe.throw(_("The new approver is disabled"))
            if not set(eco_logic.DECIDER_ROLES) & set(frappe.get_roles(user)):
                frappe.throw(_("The new approver also needs one of these roles: {0}").format(
                    ", ".join(eco_logic.DECIDER_ROLES)))
            if eco_logic.is_own_eco(user, doc.get("owner"), doc.get("requested_by")):
                frappe.throw(_("The creator or requester of an ECO cannot approve it"))
            row.user = user
            frappe.flags.plm_approvals_by_server = True
            try:
                doc.save()
            finally:
                frappe.flags.plm_approvals_by_server = False
            return {"eco": eco, "row": approval_row, "user": user}
    frappe.throw(_("No such pending approval row"))


@frappe.whitelist()
def card_aging_ecos(filters=None):
    require_roles(*ROLES)
    return {"value": len(persona.aging(_open_ecos(), now(), AGING_DAYS)), "fieldtype": "Int"}


def _names(users):
    """Full names, read in one query; a user without one shows as their id."""
    users = sorted({u for u in users if u})
    names = {u["name"]: u["full_name"] for u in frappe.get_all(
        "User", filters={"name": ["in", users]}, fields=["name", "full_name"])} if users else {}
    return {u: names.get(u) or u for u in users}


def _approval_rows(ecos):
    out = {}
    for row in frappe.get_all(
            "PLM ECO Approval", filters={"parent": ["in", ecos or [""]], "parenttype": "PLM ECO"},
            fields=["parent", "decision", "decided_on"]):
        out.setdefault(row["parent"], []).append(row)
    return out


def _without_change_order():
    """Submitted for review and on no open ECO, so only a Manager's release moves them."""
    open_ecos = [e["name"] for e in _open_ecos()]
    covered = set()
    for row in frappe.get_all(
            "PLM ECO Item", filters={"parent": ["in", open_ecos or [""]], "parenttype": "PLM ECO"},
            fields=["item_revision_to", "bom_to"]):
        covered.update((row.get("item_revision_to"), row.get("bom_to")))
    rows = []
    for doctype, fields in (("PLM Item Revision", ["title"]), ("PLM BOM", ["item_revision"])):
        for rec in frappe.get_list(doctype, filters={"state": "In Review"},
                                   fields=["name", "owner", *fields]):
            if rec["name"] not in covered:
                rows.append({"doctype": doctype, "name": rec["name"], "by": rec.get("owner"),
                             "title": rec.get("title") or rec.get("item_revision"),
                             "part": rec.get("item_revision") or rec["name"]})
    names = _names(r["by"] for r in rows)
    return [dict(r, by=names.get(r["by"])) for r in rows]


def _waiting_change_requests():
    """Submitted requests the caller may decide, and approved ones that no ECO answers yet."""
    rows = []
    for rec in frappe.get_list(
            "PLM ECR", filters={"state": ["in", ["Submitted", "Approved"]]},
            fields=["name", "title", "severity", "state", "owner", "linked_eco"]):
        if rec["state"] == "Submitted" and rec.get("owner") != session_user():
            rows.append(dict(rec, next="To decide"))
        elif rec["state"] == "Approved" and not rec.get("linked_eco"):
            rows.append(dict(rec, next="Approved, needs a change order"))
    names = _names(r.get("owner") for r in rows)
    return [dict(r, by=names.get(r.get("owner"))) for r in rows]


@frappe.whitelist()
def get_request(name):
    """One change request, with the workflow actions the caller may take on it now."""
    require_roles(*engineer.READERS)
    from frappe.model.workflow import get_transitions

    require_names(name)
    doc = frappe.get_doc("PLM ECR", name)
    doc.check_permission("read")
    own = doc.owner == session_user()
    fields = ("name", "title", "state", "severity", "source_type", "source_ref_doctype",
              "source_ref_name", "problem_statement", "proposed_solution", "linked_eco")
    return dict({f: doc.get(f) for f in fields},
                by=_names([doc.owner]).get(doc.owner),
                actions=[t["action"] for t in get_transitions(doc)
                         if t.get("allow_self_approval") or not own])


@frappe.whitelist()
def get_today():
    """What only a Manager can move."""
    require_roles(*ROLES)
    ready = frappe.get_list("PLM ECO", filters={"state": eco_logic.APPROVED},
                            fields=["name", "title", "state", "effective_date"])
    approvals = _approval_rows([e["name"] for e in ready])
    today = today_date()
    for eco in ready:
        eco["effective"] = persona.short_date(eco.get("effective_date"), today)
        rows = approvals.get(eco["name"], [])
        eco["approvals"] = len(rows)
        eco["approved"] = len([r for r in rows if r.get("decision") == eco_logic.DECIDED_APPROVED])
    failed = sum(len(frappe.get_list(doctype, filters={"sync_status": "Failed"}, pluck="name"))
                 for doctype in ("PLM Item Revision", "PLM BOM"))
    return {
        "ready": ready,
        "in_review": _without_change_order(),
        "change_requests": _waiting_change_requests(),
        "counts": {"ready": len(ready), "stuck": len(persona.aging(_open_ecos(), now(), AGING_DAYS)),
                   "failed_syncs": failed},
    }


def _refused_components(plan):
    """BOMs the release would refuse: a component is not Released by then, or ERPNext does not take the Item."""
    problems = []
    for bom, state in plan["boms"].items():
        if state != "Released":
            continue
        lines = frappe.get_all("PLM BOM Line", filters={"parent": bom, "parenttype": "PLM BOM"},
                               fields=["component_type", "component"])
        problems += [_("{0}: ERPNext does not accept Item {1} on a BOM ({2})").format(bom, code, why)
                     for code, why in sorted(bom_data.refused_items(lines).items())]
        for line in lines:
            if line.get("component_type") != "PLM Item Revision":
                continue
            component = line["component"]
            after = plan["revisions"].get(component) or frappe.db.get_value(
                "PLM Item Revision", component, "state")
            if after != "Released":
                problems.append(_("{0}: component {1} is not Released").format(bom, component))
    return problems


@frappe.whitelist()
def get_release_preview(eco):
    """What releasing this ECO will change, and what would stop it. Changes nothing.

    Release itself is the ECO's **Release** workflow action.
    """
    require_roles(*ROLES)
    require_names(eco)
    doc = frappe.get_doc("PLM ECO", eco)
    doc.check_permission("read")
    rows, plan = doc._release_plan(lock=False)
    released = doc.state == eco_logic.RELEASED
    changes = _released_changes(doc, rows) if released else eco_release.planned_changes(plan, frappe.db.get_value)

    approvals = [r.as_dict() for r in doc.approvals]
    items = [r.as_dict() for r in doc.affected_items]
    needs_impact = bool(frappe.db.get_value("PLM ECO Type", doc.eco_type, "requires_impact_analysis"))
    analysed = bool((doc.impact_summary or "").strip())
    checks = [{"check": "approvals", "ok": eco_logic.approval_status(approvals) == "approved"}]
    if needs_impact:
        checks.append({"check": "impact", "ok": analysed})
    # Advice only: release does not wait for the planner.
    asked = notifications.planners_asked(doc.name)
    checks.append({"check": "stock_decision", "asked": asked,
                   "ok": not eco_logic.stock_undecided(items)})
    blockers = eco_logic.release_blockers(
        doc.state, approvals, items, requires_impact=needs_impact, impact_summary=doc.impact_summary)
    blockers += plan["errors"] + _refused_components(plan)
    due = str(doc.get("effective_date") or "")
    return {"eco": doc.name, "title": doc.title, "state": doc.state, "changes": changes,
            "checks": checks, "can_ask_planners": _needs_planners(doc) and not asked, "blockers": blockers, "can_release": not blockers,
            # Set only when releasing now would apply the change before its date.
            "early_for": due if due > now().strftime("%Y-%m-%d") else None}


def _needs_planners(doc):
    return doc.state == eco_logic.APPROVED and eco_logic.stock_undecided(doc.affected_items)


@frappe.whitelist(methods=["POST"])
def ask_planners(eco):
    """Ask the planners for the stock decisions an approved change still lacks.

    Asking again while the question is open does nothing.
    """
    require_roles(*ROLES)
    require_names(eco)
    doc = frappe.get_doc("PLM ECO", eco)
    doc.check_permission("read")
    if not _needs_planners(doc):
        frappe.throw(_("This change does not wait for a stock decision"))
    if notifications.planners_asked(eco):
        return
    if not notifications.ask_planners(eco):
        frappe.throw(_("There is no planner who may read this change"))
    # Frappe skips a user who already has any open assignment on the record.
    if not notifications.planners_asked(eco):
        frappe.throw(_("Not asked: every planner already has another open assignment on this change"))
    return {"eco": eco}


def _released_changes(doc, rows):
    """What the release did, with where each record stands in ERPNext.

    A change released before ``release_changes`` was recorded lists its own records,
    with their old state left blank.
    """
    changes = json.loads(doc.get("release_changes") or "[]") or [
        {"doctype": doctype, "name": row[field], "now": "",
         "after": frappe.db.get_value(doctype, row[field], "state")}
        for doctype, fields in (("PLM Item Revision", ("item_revision_to", "item_revision_from")),
                                ("PLM BOM", ("bom_to", "bom_from")))
        for row in rows for field in fields if row.get(field)]
    for change in changes:
        change["sync_status"] = frappe.db.get_value(change["doctype"], change["name"], "sync_status")
        change["sync_error"] = frappe.db.get_value(change["doctype"], change["name"], "sync_error")
    return changes


@frappe.whitelist()
def get_approvers(eco, approval_row):
    """Users a pending approval can be given to, for ``reassign_approver``."""
    require_roles(*ROLES)
    require_names(eco, approval_row)
    doc = frappe.get_doc("PLM ECO", eco)
    doc.check_permission("read")
    row = next((r for r in doc.get("approvals")
                if r.name == approval_row and r.decision == eco_logic.PENDING), None)
    if not row:
        frappe.throw(_("No such pending approval row"))
    holders = notifications.users_by_role([row.approver_role, *eco_logic.DECIDER_ROLES])
    users = _eligible(holders, row.approver_role, row.get("user"), doc.get("owner"),
                      doc.get("requested_by"))
    return [{"user": u, "full_name": name} for u, name in _by_name(users, _names(users))]


def _eligible(holders, role, current, owner, requested_by):
    """Everyone a pending approval of ``role`` can be moved to; ``holders`` lists users by role."""
    deciders = {u for r in eco_logic.DECIDER_ROLES for u in holders.get(r, [])}
    return [u for u in holders.get(role, [])
            if u in deciders and u != current and not eco_logic.is_own_eco(u, owner, requested_by)]


def _by_name(users, names):
    return sorted(((u, names[u]) for u in users), key=lambda pair: pair[1])


@frappe.whitelist()
def get_pending_approvals():
    """The approvals that were asked too long ago, each with who could take it."""
    require_roles(*ROLES)
    ecos = [e for e in _open_ecos() if e["state"] == eco_logic.IN_APPROVAL]
    approvals = {e["name"]: [] for e in ecos}
    for row in frappe.get_all(
            "PLM ECO Approval",
            filters={"parent": ["in", list(approvals) or [""]], "parenttype": "PLM ECO"},
            fields=["name", "parent", "approver_role", "user", "decision", "stage", "decided_on"]):
        approvals[row["parent"]].append(row)
    asked = [dict(e, asked_on=eco_logic.asked_on(e, approvals[e["name"]])) for e in ecos]
    stuck = {e["name"]: e for e in persona.aging(asked, now(), AGING_DAYS, since_field="asked_on")}
    authors = {e["name"]: e for e in frappe.get_all(
        "PLM ECO", filters={"name": ["in", list(stuck) or [""]]},
        fields=["name", "owner", "requested_by"])}
    pending = [row for name in stuck for row in eco_logic.current_rows(approvals[name])]
    holders = notifications.users_by_role(
        [*(r["approver_role"] for r in pending), *eco_logic.DECIDER_ROLES])
    names = _names([*(r.get("user") for r in pending), *(u for users in holders.values() for u in users)])
    rows = []
    for row in pending:
        eco, author = row["parent"], authors.get(row["parent"], {})
        users = _eligible(holders, row["approver_role"], row.get("user"), author.get("owner"),
                          author.get("requested_by"))
        current = row.get("user")
        rows.append({
            "eco": eco, "row": row["name"], "title": stuck[eco]["title"],
            "days_waiting": stuck[eco]["days_waiting"], "role": row["approver_role"],
            "waiting_on": names.get(current, row["approver_role"]),
            "approvers": [{"eco": eco, "row": row["name"], "user": u, "full_name": name}
                          for u, name in _by_name(users, names)]})
    return sorted(rows, key=lambda r: -r["days_waiting"])


#: Badge theme and Calendar colour of each change state; any other state is blue.
STATE_COLOURS = {
    "Draft": ("gray", "blue"), "Submitted": ("amber", "orange"), "In Approval": ("amber", "orange"),
    "Approved": ("green", "green"), "Released": ("green", "green"), "Rejected": ("red", "pink"),
    "Cancelled": ("gray", "blue"),
}


def _dated_changes(filters=None, order_by="submitted_on", limit=None, or_filters=None):
    """The changes the caller may read, with the dates a table, Gantt or calendar needs."""
    ecos = frappe.get_list(
        "PLM ECO", filters=filters, or_filters=or_filters,
        fields=["name", "title", "state", "owner", "requested_by", "submitted_on",
                "effective_date", "released_on"],
        order_by=order_by, limit_page_length=limit)
    approvals = _approval_rows([e["name"] for e in ecos])
    names = _names(e.get("requested_by") or e.get("owner") for e in ecos)
    today = today_date()
    for eco in ecos:
        decided = [r["decided_on"] for r in approvals.get(eco["name"], []) if r.get("decided_on")]
        eco["decided_on"] = max(decided) if decided else None
        eco["requested_by_name"] = names.get(eco.get("requested_by") or eco.get("owner"))
        # The day it was decided or takes effect; an open change without a date has none.
        landed = eco["decided_on"] if eco["state"] == "Rejected" else (
            eco.get("effective_date") or eco.get("released_on") or eco["decided_on"])
        # A cancelled change never takes effect, so it stands on no chart.
        dropped = eco["state"] == eco_logic.CANCELLED
        eco["lands_on"] = str(landed)[:10] if landed and not dropped else None
        eco["starts_on"] = (
            str(eco["submitted_on"])[:10] if eco.get("submitted_on") and not dropped else None)
        eco["submitted"] = persona.short_date(eco.get("submitted_on"), today)
        eco["landed"] = persona.short_date(eco["lands_on"], today)
        eco["theme"], eco["color"] = STATE_COLOURS.get(eco["state"], ("blue", "blue"))
    return ecos


@frappe.whitelist()
def get_schedule(days=SCHEDULE_DAYS):
    """Every open change, and those decided or effective in the last ``days`` days (0: all)."""
    require_roles(*ROLES)
    days = max(whole_number(days), 0)
    wanted = {"state": ["!=", eco_logic.CANCELLED]}
    if not days:
        return _dated_changes(wanted)
    since = str(today_date() - datetime.timedelta(days=days))
    # A change is saved when it is decided or released, so ``modified`` misses none of them; it
    # also moves for other reasons, so the dates of the change have the last word: the one it
    # landed on, or its release if that came after its effective date.
    changes = _dated_changes(wanted, or_filters={
        "state": ["in", UNDECIDED_STATES], "modified": [">=", since],
        "effective_date": [">=", since]})
    return [c for c in changes
            if c["state"] in UNDECIDED_STATES or (c["lands_on"] or "") >= since
            or str(c.get("released_on") or "") >= since]


@frappe.whitelist()
def get_recent_syncs():
    """The latest records that reached ERPNext, newest first."""
    require_roles(*ROLES)
    rows = frappe.get_list(
        "PLM Sync Log", filters={"result": "Success"},
        fields=["name", "object_type", "source_doctype", "source", "target_doctype", "target",
                "timestamp"],
        order_by="timestamp desc", limit_page_length=10)
    today = today_date()
    for row in rows:
        row["when"] = persona.short_time(row.get("timestamp"), today)
    return rows


@frappe.whitelist()
def get_release_sync(eco=None):
    """ERPNext sync of what an ECO released; without one, everything that failed.

    Retry a row with ``chatnext_plm.sync_jobs.retry_sync``.
    """
    require_roles(*ROLES)
    filters = {"sync_status": "Failed"}
    if named(eco):
        filters = {"eco": eco}
    return [dict(row, doctype=doctype)
            for doctype in ("PLM Item Revision", "PLM BOM")
            for row in frappe.get_list(doctype, filters=filters,
                                       fields=["name", "state", "sync_status", "sync_error"])]
