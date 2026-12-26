# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Practice mode: one person tries both sides of a change, on sample records only.

It lets the author of a change decide on it. It gives no roles, and it is the only exception to the rule
that nobody approves their own change. Every check reads the stored records, never what a request sent."""

import frappe
from frappe import _

from chatnext_plm.demo.synthetic import MARK
from chatnext_plm.logic import eco_logic

REVISION, BOM = "PLM Item Revision", "PLM BOM"


def enabled():
    return bool(int(frappe.db.get_single_value("PLM Settings", "practice_mode") or 0))


def allows(eco):
    """Whether the author of this change may decide on it."""
    return bool(eco) and enabled() and only_samples(eco)


def allows_new(item_revision):
    """Whether the author of a new change for this revision could decide on it."""
    return enabled() and _sample_parts({item_revision}, set())


def may_decide(user, eco, *authors):
    return not eco_logic.is_own_eco(user, *authors) or allows(eco)


def check_decision(doc):
    """Refuse a decision by the author, unless it is practice. Returns whether it is."""
    user, authors = frappe.session.user, (doc.get("owner"), doc.get("requested_by"))
    if user not in authors:
        return False
    if allows(doc.name):
        return True
    if eco_logic.is_own_eco(user, *authors):
        if enabled():
            frappe.throw(_("You cannot approve or reject your own ECO. Practice mode is only for changes "
                           "in which every record is sample data."))
        frappe.throw(_("You cannot approve or reject your own ECO"))
    return False


def only_samples(eco):
    """Whether the change, all it releases and all that uses those parts is sample data."""
    change = frappe.db.get_value("PLM ECO", eco, [MARK, "source_ecr"], as_dict=True)
    if not change or not change[MARK] or change["source_ecr"]:  # a change request is never a sample
        return False
    rows = frappe.get_all("PLM ECO Item", filters={"parent": eco, "parenttype": "PLM ECO"},
                          fields=["item_revision_from", "item_revision_to", "bom_from", "bom_to"])
    named = {row.get(field) for row in rows for field in ("item_revision_from", "item_revision_to")} - {None, ""}
    boms = {row.get(field) for row in rows for field in ("bom_from", "bom_to")} - {None, ""}
    return bool(named) and _sample_parts(named, boms)


def _sample_parts(named, boms):
    """Whether these revisions and BOMs, and all that a release of them touches, are sample data."""
    if not _all_marked(REVISION, named):
        return False
    # The release retires the older revisions and BOMs, and the sync changes the one Item of a part.
    parts = set(frappe.get_all(REVISION, filters={"name": _in(named)}, pluck="part_number"))
    # A Cancelled revision stays as it is, so it only counts when the change names it.
    revisions = named | set(frappe.get_all(REVISION, pluck="name", filters={
        "part_number": _in(parts), "state": ["!=", "Cancelled"]}))
    boms = boms | set(frappe.get_all(BOM, filters={"item_revision": _in(revisions)}, pluck="name"))
    return (_all_marked(REVISION, revisions) and _all_marked(BOM, boms)
            and _all_marked("PLM Document", _documents(revisions))
            and sample_lines(_lines({"parent": _in(boms)}))
            and not _used_by_company(revisions))


def _in(names):
    return ["in", sorted(names) or [""]]


def _all_marked(doctype, names):
    names = set(names)
    marked = frappe.get_all(doctype, filters={"name": _in(names), MARK: 1}, pluck="name")
    return set(marked) == names


def _documents(revisions):
    return frappe.get_all("PLM Document Link", pluck="document", filters={
        "parent": _in(revisions), "parenttype": REVISION})


def _lines(filters):
    return frappe.get_all("PLM BOM Line", filters=dict(filters, parenttype=BOM),
                          fields=["parent", "component_type", "component"])


def sample_lines(lines):
    """Whether every line is a sample part. An ERPNext Item on a line belongs to the company."""
    return (all((line.get("component_type") or REVISION) == REVISION for line in lines)
            and _all_marked(REVISION, {line.get("component") for line in lines}))


def _used_by_company(revisions):
    """A company BOM, in PLM or in ERPNext, that would get the changed part."""
    items = set(frappe.get_all(REVISION, pluck="erpnext_item", filters={
        "name": _in(revisions), "erpnext_item": ["is", "set"]}))
    users = {line["parent"] for line in _lines({"component": _in(revisions | items)})}
    if not _all_marked(BOM, users):
        return True
    ours = frappe.get_all(BOM, filters={MARK: 1, "erpnext_bom": ["is", "set"]}, pluck="erpnext_bom")
    used = frappe.get_all("BOM Item", pluck="parent", filters={
        "item_code": _in(items), "parenttype": "BOM", "docstatus": ["<", 2]})
    return bool(set(used) - set(ours))


def starts_as_sample(doc):
    """Whether a new record gets the sample mark: in practice mode, when it only follows from samples."""
    if not enabled():
        return False
    if doc.doctype == REVISION:
        # The part number too, so that no other part gets the mark by naming a sample.
        return bool(doc.get("previous_revision") and frappe.db.exists(REVISION, {
            "name": doc.previous_revision, "part_number": doc.get("part_number"), MARK: 1}))
    if doc.doctype == BOM:
        return bool(doc.get("lines")) and _all_marked(REVISION, {doc.get("item_revision")}) and sample_lines(doc.lines)
    if doc.doctype == "PLM ECO":
        parts = {row.get(field) for row in doc.get("affected_items") or []
                 for field in ("item_revision_from", "item_revision_to")} - {None, ""}
        return bool(parts) and not doc.get("source_ecr") and _all_marked(REVISION, parts)
    return False
