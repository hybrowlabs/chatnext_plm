# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Whitelisted API to adopt existing ERPNext Items and BOMs into PLM."""

import frappe
from frappe import _

from chatnext_plm.integration.guards import SYNC_FLAG
from chatnext_plm.logic import adoption
from chatnext_plm.permissions_matrix import ADMIN, MANAGER

ADOPT_FLAG = "plm_adopting"


@frappe.whitelist()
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
    for b in boms:
        b["items"] = [] if b.get("plm_bom") else frappe.get_all(
            "BOM Item", filters={"parent": b["name"]}, order_by="idx",
            fields=["item_code", "qty", "uom"])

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
    result = dict(adoption.summarize(plan), dry_run=dry_run, skipped_rows=plan["skipped"])
    if dry_run:
        return result

    frappe.flags[ADOPT_FLAG] = True
    frappe.flags[SYNC_FLAG] = True
    try:
        for rec in plan["revisions"]:
            # Frappe only accepts a new document in the workflow's first state,
            # so the adopted state is written after the insert.
            doc = frappe.get_doc(dict(rec, doctype="PLM Item Revision", state="Draft"))
            doc.insert(ignore_permissions=True)
            values = {"state": rec["state"]}
            if rec["state"] == "Released":
                values["released_on"] = frappe.utils.now_datetime()
            frappe.db.set_value("PLM Item Revision", doc.name, values, update_modified=False)
        for rec in plan["revisions"]:
            frappe.db.set_value("Item", rec["erpnext_item"], {
                "plm_item_revision": plan["links"]["Item"][rec["erpnext_item"]],
                "plm_revision_label": rec["revision"],
                "plm_lifecycle_state": rec["state"]}, update_modified=False)
        for rec in plan["boms"]:
            frappe.get_doc(dict(rec, doctype="PLM BOM")).insert(ignore_permissions=True)
        for erp, plm in plan["links"]["BOM"].items():
            item_revision = frappe.db.get_value("PLM BOM", plm, "item_revision")
            label = frappe.db.get_value("PLM Item Revision", item_revision, "revision")
            frappe.db.set_value("BOM", erp, {"plm_bom": plm, "plm_revision_label": label},
                                update_modified=False)
    finally:
        frappe.flags[ADOPT_FLAG] = False
        frappe.flags[SYNC_FLAG] = False
    return result
