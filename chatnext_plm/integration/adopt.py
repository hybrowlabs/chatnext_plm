# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Whitelisted API to adopt existing ERPNext Items and BOMs into PLM."""

import frappe
from frappe import _

from chatnext_plm.integration.guards import SYNC_FLAG
from chatnext_plm.logic import adoption
from chatnext_plm.permissions_matrix import ADMIN, MANAGER

ADOPT_FLAG = "plm_adopting"
SAVEPOINT = "plm_adopt_record"


def _refusal(create, rec):
    """Create a record and return None, or undo only its own writes and return why it was refused."""
    messages = frappe.get_message_log()
    frappe.db.savepoint(SAVEPOINT)
    try:
        create(rec)
    except (frappe.ValidationError, frappe.NameError, frappe.db.DataError) as error:
        frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - rolls back to the savepoint only
        frappe.local.message_log = messages  # the reason is listed with the skipped records instead
        return frappe.utils.strip_html(str(error)) or type(error).__name__


def _adopt_part(rec):
    # Frappe only accepts a new document in the workflow's first state,
    # so the adopted state is written after the insert.
    doc = frappe.get_doc(dict(rec, doctype="PLM Item Revision", state="Draft"))
    doc.insert(ignore_permissions=True)
    values = {"state": rec["state"]}
    if rec["state"] == "Released":
        values["released_on"] = frappe.utils.now_datetime()
    frappe.db.set_value("PLM Item Revision", doc.name, values, update_modified=False)
    frappe.db.set_value("Item", rec["erpnext_item"], {
        "plm_item_revision": doc.name, "plm_revision_label": rec["revision"],
        "plm_lifecycle_state": rec["state"]}, update_modified=False)


def _adopt_bom(rec):
    doc = frappe.get_doc(dict(rec, doctype="PLM BOM"))
    doc.insert(ignore_permissions=True)
    label = frappe.db.get_value("PLM Item Revision", rec["item_revision"], "revision")
    frappe.db.set_value("BOM", rec["erpnext_bom"], {"plm_bom": doc.name, "plm_revision_label": label},
                        update_modified=False)


def _adopt(records, create, doctype, source):
    """Create every record PLM accepts. Returns the skipped rows of the others."""
    refused = []
    for rec in records:
        reason = _refusal(create, rec)
        if reason:
            refused.append({"doctype": doctype, "name": rec[source], "reason": reason})
    return refused


@frappe.whitelist(methods=["POST"])
def adopt_existing(dry_run=1, item_group=None, limit=500):
    """Preview (default) or perform adoption. PLM Manager / Administrator only."""
    if not ({MANAGER, ADMIN, "System Manager"} & set(frappe.get_roles())):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    dry_run = int(dry_run)
    limit = min(int(limit), 2000)

    # Every matching Item is read so that a repeat run can move past the
    # ones already adopted; ``limit`` caps the new revisions per run.
    filters = {"item_group": item_group} if item_group else {}
    items = frappe.get_all("Item", filters=filters, order_by="name",
                           fields=["item_code", "item_name", "description", "item_group", "stock_uom",
                                   "disabled", "has_variants", "variant_of", "plm_item_revision"])
    codes = [i["item_code"] for i in items]
    boms = frappe.get_all("BOM", filters={"item": ["in", codes], "docstatus": 1},
                          fields=["name", "item", "quantity", "is_active", "is_default",
                                  "docstatus", "plm_bom"]) if codes else []
    lines = {}
    for line in frappe.get_all(
            "BOM Item", order_by="idx", fields=["parent", "item_code", "qty", "uom"],
            filters={"parent": ["in", [b["name"] for b in boms if not b.get("plm_bom")] or [""]],
                     "parenttype": "BOM"}):
        lines.setdefault(line["parent"], []).append(line)
    for b in boms:
        b["items"] = lines.get(b["name"], [])

    # Components may already be managed even when they are outside ``item_group``.
    wanted = sorted({*codes, *(l["item_code"] for b in boms for l in b["items"])})
    revisions = frappe.get_all(
        "PLM Item Revision", filters={"erpnext_item": ["in", wanted]},
        fields=["name", "erpnext_item", "state"]) if wanted else []
    # A Released revision wins over drafts and obsolete ones.
    linked = {r.erpnext_item: r.name
              for r in sorted(revisions, key=lambda r: (r.state == "Released", r.name))}
    plan = adoption.plan_adoption(
        items, boms, linked_items=linked, limit=limit,
        existing_parts=frappe.get_all("PLM Item Revision", pluck="part_number"),
        revisions_with_bom=frappe.get_all("PLM BOM", pluck="item_revision"))
    if dry_run:
        return dict(adoption.summarize(plan), dry_run=dry_run, skipped_rows=plan["skipped"])

    frappe.flags[ADOPT_FLAG] = True
    frappe.flags[SYNC_FLAG] = True
    try:
        parts = _adopt(plan["revisions"], _adopt_part, "Item", "erpnext_item")
        boms = _adopt(plan["boms"], _adopt_bom, "BOM", "erpnext_bom")
    finally:
        frappe.flags[ADOPT_FLAG] = False
        frappe.flags[SYNC_FLAG] = False
    # What PLM refused comes first: the report on the form is cut after some rows.
    skipped = parts + boms + plan["skipped"]
    return {"revisions": len(plan["revisions"]) - len(parts), "boms": len(plan["boms"]) - len(boms),
            "skipped": len(skipped), "dry_run": dry_run, "skipped_rows": skipped}
