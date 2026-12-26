# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Name the current BOM in the Subcontracting BOMs that earlier releases left on a replaced one.

A refusal is shown on the PLM BOM, and its retry tries again.
"""

import frappe

from chatnext_plm.integration import subcontracting_boms


def execute():
    named = frappe.get_all("Subcontracting BOM", filters={"is_active": 1}, pluck="finished_good_bom")
    items = named and frappe.get_all(
        "BOM", filters={"name": ["in", named], "plm_bom": ["is", "set"]}, pluck="item", distinct=True)
    for erp in items and frappe.get_all(
            "BOM", filters={"item": ["in", items], "docstatus": 1, "is_active": 1, "plm_bom": ["is", "set"]},
            fields=["name", "plm_bom"]):
        if not frappe.db.exists("PLM BOM", {"name": erp.plm_bom, "state": "Released", "erpnext_bom": erp.name}):
            continue
        errors = subcontracting_boms.move(erp.name)
        if errors:
            frappe.db.set_value("PLM BOM", erp.plm_bom, {
                "sync_status": "Failed", "sync_attempts": 0, "sync_error": "; ".join(errors)[:1000]},
                update_modified=False)
