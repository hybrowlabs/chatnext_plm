# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm import sync_jobs
from chatnext_plm.api import setup
from chatnext_plm.api.guard import require_roles, today_date
from chatnext_plm.logic import persona

ROLES = ("PLM Administrator",)


def _open_failures():
    """Latest log line of each record that is still Failed. The log is history: later
    attempts may have succeeded, and only a Failed record can be retried."""
    failed = {(doctype, name)
              for doctype in sync_jobs.SYNCED_DOCTYPES
              for name in frappe.get_all(doctype, filters={"sync_status": "Failed"}, pluck="name")}
    if not failed:
        return []
    rows = frappe.get_list(
        "PLM Sync Log",
        filters={"result": "Failed", "source": ["in", sorted({name for _, name in failed})]},
        fields=["name", "object_type", "source_doctype", "source", "message", "timestamp"],
        order_by="timestamp desc", limit=500)
    latest = {}
    for row in rows:
        key = (row.get("source_doctype"), row.get("source"))
        if key in failed:
            latest.setdefault(key, row)
    today = today_date()
    for row in latest.values():
        row["tried"] = persona.short_time(row.get("timestamp"), today)
    return list(latest.values())[:20]


@frappe.whitelist()
def get_health():
    require_roles(*ROLES)
    return {
        "sync_failures": _open_failures(),
        "failed_item_syncs": frappe.db.count("PLM Item Revision", {"sync_status": "Failed"}),
        "failed_bom_syncs": frappe.db.count("PLM BOM", {"sync_status": "Failed"}),
        "setup": setup._summary(),
    }


@frappe.whitelist()
def get_sync_log():
    """The latest attempts to reach ERPNext, newest first."""
    require_roles(*ROLES)
    rows = frappe.get_list(
        "PLM Sync Log",
        fields=["name", "object_type", "source_doctype", "source", "result", "message",
                "timestamp"],
        order_by="timestamp desc", limit=200)
    today = today_date()
    for row in rows:
        row["when"] = persona.short_time(row["timestamp"], today)
    return rows


@frappe.whitelist(methods=["POST"])
def retry_sync(doctype, name):
    """Same rules as the form action, attempts reset, run in the background."""
    require_roles(*ROLES)
    status = sync_jobs.retry_sync(doctype, name)
    return {"doctype": doctype, "name": name, "sync_status": status}
