# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.logic import eco_history


def execute(filters=None):
    filters = frappe.parse_json(filters) if filters else {}
    cond = {}
    for key in ("state", "eco_type", "requested_by"):
        if filters.get(key):
            cond[key] = filters[key]
    if filters.get("from_date") and filters.get("to_date"):
        cond["creation"] = ["between", [filters["from_date"], filters["to_date"]]]
    ecos = frappe.get_list(
        "PLM ECO", filters=cond,
        fields=["name", "title", "eco_type", "state", "requested_by", "creation", "released_on"])
    names = [e["name"] for e in ecos]
    approvals = frappe.get_all(
        "PLM ECO Approval", filters={"parent": ["in", names or [""]], "parenttype": "PLM ECO"},
        fields=["parent", "approver_role", "user", "decision", "comment", "decided_on"]) if names else []
    return eco_history.columns(), eco_history.build_rows(ecos, approvals, filters.get("decision"))
