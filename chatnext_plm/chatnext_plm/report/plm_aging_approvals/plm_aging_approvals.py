# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import frappe
from frappe.utils import now_datetime

from chatnext_plm.logic import open_work

COLUMNS = (
    ("eco", "ECO", "Link", "PLM ECO", 140),
    ("title", "Title", "Data", None, 220),
    ("eco_type", "Type", "Link", "PLM ECO Type", 120),
    ("priority", "Priority", "Data", None, 90),
    ("approver_role", "Waiting On Role", "Link", "Role", 170),
    ("user", "Assigned To", "Link", "User", 160),
    ("submitted_on", "Submitted On", "Datetime", None, 160),
    ("days_waiting", "Days Waiting", "Int", None, 110),
)


def execute(filters=None):
    filters = frappe.parse_json(filters) if filters else {}
    ecos = frappe.get_list(
        "PLM ECO", filters={"state": "In Approval"},
        fields=["name", "title", "eco_type", "priority", "state", "submitted_on", "modified"])
    approvals = frappe.get_all(
        "PLM ECO Approval",
        filters={"parent": ["in", [e["name"] for e in ecos] or [""]], "parenttype": "PLM ECO"},
        fields=["parent", "approver_role", "user", "decision", "stage", "decided_on"])
    columns = [dict(fieldname=f, label=l, fieldtype=t, options=o, width=w) for f, l, t, o, w in COLUMNS]
    rows = open_work.aging_approval_rows(
        ecos, approvals, now_datetime(), int(filters.get("min_days") or 0))
    return columns, rows
