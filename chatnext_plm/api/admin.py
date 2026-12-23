# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm import sync_jobs
from chatnext_plm.api.guard import require_roles

ROLES = ("PLM Administrator",)


@frappe.whitelist()
def get_health():
    require_roles(*ROLES)
    return {
        "sync_failures": frappe.get_list(
            "PLM Sync Log", filters={"result": "Failed"},
            fields=["name", "object_type", "source_doctype", "source", "message", "timestamp"],
            order_by="timestamp desc", limit=20),
        "failed_item_syncs": frappe.db.count("PLM Item Revision", {"sync_status": "Failed"}),
        "failed_bom_syncs": frappe.db.count("PLM BOM", {"sync_status": "Failed"}),
    }


@frappe.whitelist()
def retry_sync(doctype, name):
    """Same rules as the form action: Failed only, attempts reset, run in the background."""
    require_roles(*ROLES)
    status = sync_jobs.retry_sync(doctype, name)
    return {"doctype": doctype, "name": name, "sync_status": status}
