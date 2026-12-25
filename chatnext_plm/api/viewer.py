# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import plain_text, require_roles, with_release_dates

ROLES = ("PLM Viewer",)


@frappe.whitelist()
def search_parts(text=""):
    """Released revisions only, no cost or internal fields."""
    require_roles(*ROLES)
    text = plain_text(text)
    like = ["like", "%" + text + "%"]
    return with_release_dates(frappe.get_list(
        "PLM Item Revision", filters={"state": "Released"},
        or_filters={"part_number": like, "title": like} if text else None,
        fields=["name", "part_number", "revision", "title", "state", "stock_uom", "released_on"],
        order_by="released_on desc", limit=50))
