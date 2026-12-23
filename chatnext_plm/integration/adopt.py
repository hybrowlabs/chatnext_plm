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

    filters = {"item_group": item_group} if item_group else {}
    items = frappe.get_all("Item", filters=filters, limit=limit, order_by="name",
                           fields=["item_code", "item_name", "description", "item_group", "stock_uom",
                                   "disabled", "has_variants", "variant_of", "plm_item_revision"])
    codes = [i["item_code"] for i in items]
    boms = []
    for b in frappe.get_all("BOM", filters={"item": ["in", codes], "docstatus": 1}, limit=limit,
                            fields=["name", "item", "quantity", "is_active", "docstatus", "plm_bom"]):
        b["items"] = frappe.get_all("BOM Item", filters={"parent": b["name"]}, order_by="idx",
                                    fields=["item_code", "qty", "uom", "scrap"])
        boms.append(b)
    linked = {r.erpnext_item: r.name for r in frappe.get_all(
        "PLM Item Revision", filters={"erpnext_item": ["in", codes]}, fields=["name", "erpnext_item"])}
    plan = adoption.plan_adoption(items, boms, linked_items=linked)
    result = dict(adoption.summarize(plan), dry_run=dry_run, skipped_rows=plan["skipped"])
    if dry_run:
        return result

    frappe.flags[ADOPT_FLAG] = True
    frappe.flags[SYNC_FLAG] = True
    try:
        for rec in plan["revisions"]:
            frappe.get_doc(dict(rec, doctype="PLM Item Revision")).insert(ignore_permissions=True)
        for code, rev in plan["links"]["Item"].items():
            frappe.db.set_value("Item", code, {"plm_item_revision": rev, "plm_revision_label": "A",
                                               "plm_lifecycle_state": "Released"}, update_modified=False)
        for rec in plan["boms"]:
            frappe.get_doc(dict(rec, doctype="PLM BOM")).insert(ignore_permissions=True)
        for erp, plm in plan["links"]["BOM"].items():
            frappe.db.set_value("BOM", erp, {"plm_bom": plm, "plm_revision_label": "A"}, update_modified=False)
    finally:
        frappe.flags[ADOPT_FLAG] = False
        frappe.flags[SYNC_FLAG] = False
    return result
