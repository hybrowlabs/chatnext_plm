# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import (
    now,
    readable_refusals,
    require_names,
    require_roles,
    session_roles,
    session_user,
    today_date,
)
from chatnext_plm.chatnext_plm import approvals, bom_data, practice
from chatnext_plm.logic import bom as bom_logic
from chatnext_plm.logic import eco_logic, persona, revision_diff
from chatnext_plm.logic import impact as impact_logic

ROLES = ("PLM Approver", "PLM Quality Manager")
TERM_FIELDS = ("change_class", "effectivity_mode", "effective_from", "effective_to", "serial_from",
               "serial_to", "lot_from", "lot_to", "source_ecr")


def _waiting_ecos(user, roles):
    names = []
    ecos = frappe.get_list("PLM ECO", filters={"state": "In Approval"},
                           fields=["name", "title", "eco_type", "priority", "state", "submitted_on",
                                   "modified", "owner", "requested_by", "reason", "impact_summary",
                                   *TERM_FIELDS])
    approvals = {}
    for row in frappe.get_all(
            "PLM ECO Approval",
            filters={"parent": ["in", [e["name"] for e in ecos] or [""]], "parenttype": "PLM ECO"},
            fields=["parent", "approver_role", "user", "decision", "stage", "decided_on"]):
        approvals.setdefault(row["parent"], []).append(row)
    for eco in ecos:
        if not practice.may_decide(user, eco["name"], eco.pop("owner", None), eco.pop("requested_by", None)):
            continue
        rows = approvals.get(eco["name"], [])
        if persona.pending_rows_for(rows, user, roles):
            eco["asked_on"] = eco_logic.asked_on(eco, rows)
            eco["terms"] = eco_logic.signoff_terms(eco)
            names.append(eco)
    return names


def _may_compare(old, new):
    return bool(old and new and all(
        frappe.has_permission("PLM BOM", "read", doc=n) for n in (old, new)))


def _bom_rows(items):
    """One row per component of each BOM pair of the change the caller may read."""
    pairs = [(i.get("bom_from"), i.get("bom_to")) for i in items]
    pairs = [(old, new) for old, new in pairs if _may_compare(old, new)]
    rows = []
    for old, new in pairs:
        titles = bom_data.component_titles(
            [line for name in (old, new) for line in frappe.get_doc("PLM BOM", name).lines])
        for row in bom_logic.comparison_rows(bom_data.lines_of(old), bom_data.lines_of(new)):
            # The BOM is named only when the change has more than one.
            rows.append(dict(row, key="%s %s" % (new, row["component"]),
                             title=titles.get(row["component"]),
                             bom=new if len(pairs) > 1 else ""))
    return rows


def _part_fields(items):
    """{revision: its fields} of the replaced and new revisions that the caller may read."""
    names = {n for r in items if r.get("item_revision_from") and r.get("item_revision_to")
             for n in (r["item_revision_from"], r["item_revision_to"])}
    return {r["name"]: r for r in frappe.get_list(
        "PLM Item Revision", filters={"name": ["in", sorted(names)]}, limit_page_length=0,
        fields=["name", *revision_diff.COMPARE_FIELDS, *revision_diff.OBJECT_FIELDS])} if names else {}


def _field_changes(parts, old, new):
    """What differs in the part's own fields, a sentence each; parts comes from _part_fields."""
    return revision_diff.describe_changes(parts[old], parts[new]) if old in parts and new in parts else []


def _changes_by_eco(ecos):
    """{change: what each of its affected items changes}, short enough to read on a phone."""
    items = frappe.get_all(
        "PLM ECO Item", filters={"parent": ["in", ecos or [""]], "parenttype": "PLM ECO"},
        fields=["parent", "item_revision_from", "item_revision_to", "bom_from", "bom_to",
                "change_description"], order_by="parent, idx")
    pairs = {(r.get("bom_from"), r.get("bom_to")) for r in items}
    pairs = {pair for pair in pairs if _may_compare(*pair)}
    bom_lines = bom_data.lines_by_bom({name for pair in pairs for name in pair})
    parts = _part_fields(items)
    texts = {}
    for r in items:
        pair = [r.get("item_revision_from") or r.get("bom_from"),
                r.get("item_revision_to") or r.get("bom_to")]
        line = " → ".join(p for p in pair if p)
        lines = texts.setdefault(r["parent"], [])
        lines.append(": ".join(p for p in (line, r.get("change_description")) if p))
        old, new = r.get("item_revision_from"), r.get("item_revision_to")
        lines += _field_changes(parts, old, new)
        old, new = r.get("bom_from"), r.get("bom_to")
        if (old, new) in pairs:
            lines += bom_logic.describe_diff(bom_logic.diff_lines(bom_lines[old], bom_lines[new]))
    return {eco: "\n".join(lines) for eco, lines in texts.items()}


@frappe.whitelist()
def get_queue():
    require_roles(*ROLES)
    rows = persona.aging(_waiting_ecos(session_user(), session_roles()), now(), 0,
                         since_field="asked_on")
    # The Review panel of the approver's and quality home shows this text beside Approve.
    changes = _changes_by_eco([eco["name"] for eco in rows])
    for eco in rows:
        eco["changes"] = changes.get(eco["name"], "")
    return rows


def _document_changes(old, new):
    """Documents the new revision adds, drops or uses differently, if the caller may read them."""
    if not new or not all(frappe.has_permission("PLM Item Revision", "read", doc=n)
                          for n in (old, new) if n):
        return []

    def links(revision):
        return revision and frappe.get_all(
            "PLM Document Link", filters={"parent": revision, "parenttype": "PLM Item Revision"},
            fields=["document", "usage"])

    diff = revision_diff.diff_document_links(links(old), links(new))
    changed = [(n, "added") for n in diff["added"]] + [(n, "removed") for n in diff["removed"]]
    changed += [(c["document"], "usage changed") for c in diff["changed"]]
    if not changed:
        return []
    readable = {d["name"]: d for d in frappe.get_list(
        "PLM Document", filters={"name": ["in", [n for n, _ in changed]]},
        fields=["name", "title", "doc_type", "state", "version", "file"])}
    return [dict(readable[name], change=change) for name, change in changed if name in readable]


def _models(items):
    """The CAD files of the changed parts, at the new revision if there is one, that the caller may read."""
    names = list(dict.fromkeys(i.get("item_revision_to") or i.get("item_revision_from") for i in items))
    names = [n for n in names if n and frappe.has_permission("PLM Item Revision", "read", doc=n)]
    links = frappe.get_all(
        "PLM Document Link", filters={"parent": ["in", names or [""]], "parenttype": "PLM Item Revision"},
        fields=["parent", "document"])
    readable = {d["name"]: d for d in frappe.get_list(
        "PLM Document", filters={"name": ["in", [r["document"] for r in links] or [""]]},
        fields=["name", "title", "file"])}
    owners = {}  # a document of several parts is offered once
    for name in names:
        for r in links:
            if r["parent"] == name and r["document"] in readable:
                owners.setdefault(r["document"], name)
    return [dict(readable[d], title="%s · %s" % (name, readable[d]["title"])) for d, name in owners.items()]


@frappe.whitelist()
def get_eco_review(eco):
    """ECO, affected items with their differences, approvals. Read-only."""
    require_roles(*ROLES)
    require_names(eco)
    doc = frappe.get_doc("PLM ECO", eco)
    doc.check_permission("read")
    items = [r.as_dict() for r in doc.get("affected_items")]
    parts = _part_fields(items)
    for item in items:
        item["fields"] = "\n".join(_field_changes(parts, item.get("item_revision_from"), item.get("item_revision_to")))
        item["documents"] = _document_changes(item.get("item_revision_from"), item.get("item_revision_to"))
    asked = approvals.of_change(doc.name)
    user = session_user()
    can_decide = (doc.state == "In Approval"
                  and practice.may_decide(user, doc.name, doc.get("owner"), doc.get("requested_by"))
                  and bool(persona.pending_rows_for(asked, user, session_roles())))
    return {
        "eco": dict({k: doc.get(k) for k in ("name", "title", "eco_type", "reason", "priority", "state",
                                              "impact_summary", "effective_date", "is_sample")},
                    terms=eco_logic.signoff_terms(doc),
                    effective=persona.short_date(doc.get("effective_date"), today_date()),
                    raised_by=_full_name(doc.get("requested_by") or doc.get("owner"))),
        "items": items,
        "documents": _models(items),
        "bom_rows": _bom_rows(items),
        "impact": impact_logic.impact_table(doc.get("impact_json")),
        "approvals": asked,
        "can_decide": can_decide,
        "practice": doc.state == "In Approval" and practice.allows(doc.name),
    }


def _full_name(user):
    return (user and frappe.db.get_value("User", user, "full_name")) or user


@frappe.whitelist()
def get_decisions():
    """What the caller decided before, newest first.

    Returning a rejected change to Draft replaces its approval rows, so that round
    is only in the change's timeline.
    """
    require_roles(*ROLES)
    rows = frappe.get_all(
        "PLM ECO Approval",
        filters={"parenttype": "PLM ECO", "user": session_user(), "decision": ["in", list(persona.DECISIONS)]},
        fields=["name", "parent", "decision", "comment", "decided_on"], order_by="decided_on desc")
    ecos = {e["name"]: e for e in frappe.get_list(
        "PLM ECO", filters={"name": ["in", [r["parent"] for r in rows] or [""]]},
        fields=["name", "title", "state"], limit_page_length=0)}
    rows = sorted(rows, key=lambda r: str(r.get("decided_on") or ""), reverse=True)
    today = today_date()
    return [{"decided": persona.short_date(r.get("decided_on"), today), "row": r.get("name"), "eco": r["parent"], "title": ecos[r["parent"]]["title"], "state": ecos[r["parent"]]["state"],
             "decision": r["decision"], "comment": r.get("comment"), "decided_on": r.get("decided_on")}
            for r in rows if r["parent"] in ecos][:100]


@frappe.whitelist(methods=["POST"])
def decide(eco, decision, comment=None):
    """Record the caller's decision on their own pending approval row."""
    require_roles(*ROLES)
    require_names(eco)
    with readable_refusals():
        persona.validate_decision(decision, comment)
    user, roles = session_user(), session_roles()
    doc = frappe.get_doc("PLM ECO", eco)
    if doc.state != "In Approval":
        frappe.throw(frappe._("ECO is not in approval"))
    is_practice = practice.check_decision(doc)
    rows = [r.as_dict() for r in doc.get("approvals")]
    with readable_refusals():
        updated = persona.apply_decision(rows, user, roles, decision, comment, now())
    for row, new in zip(doc.get("approvals"), updated):
        if row.decision != new["decision"]:
            row.decision, row.comment = new["decision"], new["comment"]
            row.decided_on, row.user = new["decided_on"], new["user"]
            row.practice = int(is_practice)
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
    rows = persona.aging(_waiting_ecos(session_user(), session_roles()), now(), 0,
                         since_field="asked_on")
    return {"value": rows[0]["days_waiting"] if rows else 0, "fieldtype": "Int"}
