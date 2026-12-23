# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import require_roles

ROLES = ("PLM Viewer",)


@frappe.whitelist()
def search_parts(text=""):
    """Released revisions only, no cost or internal fields."""
    require_roles(*ROLES)
    filters = {"state": "Released"}
    if text:
        filters["part_number"] = ["like", "%" + text + "%"]
    return frappe.get_list("PLM Item Revision", filters=filters,
                           fields=["name", "part_number", "revision", "title", "released_on"],
                           order_by="released_on desc", limit=50)
