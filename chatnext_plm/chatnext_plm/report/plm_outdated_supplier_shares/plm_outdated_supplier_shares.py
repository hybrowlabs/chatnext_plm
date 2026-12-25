# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Suppliers who were given an earlier revision and not the current one."""
import frappe

from chatnext_plm.chatnext_plm.notifications import active_suppliers
from chatnext_plm.logic import open_work

COLUMNS = (
    ("user", "Supplier User", "Link", "User", 200),
    ("part_number", "Part Number", "Data", None, 130),
    ("title", "Title", "Data", None, 220),
    ("shared_revision", "They Were Given", "Link", "PLM Item Revision", 160),
    ("confirmed", "Had Confirmed", "Check", None, 110),
    ("current_revision", "Current Revision", "Link", "PLM Item Revision", 160),
    ("released_on", "Released On", "Datetime", None, 160),
)


def execute(filters=None):
    columns = [dict(fieldname=f, label=l, fieldtype=t, options=o, width=w) for f, l, t, o, w in COLUMNS]
    active = active_suppliers()
    shares = [s for s in frappe.get_list(
        "PLM Supplier Share", fields=["user", "item_revision", "acknowledged"], limit_page_length=0)
        if s["user"] in active]
    shared = sorted({s["item_revision"] for s in shares})
    # get_list: a part the caller may not open is left out, as on the shares page.
    parts = frappe.get_list(
        "PLM Item Revision", filters={"name": ["in", shared or [""]]}, pluck="part_number",
        limit_page_length=0)
    revisions = frappe.get_list(
        "PLM Item Revision", filters={"part_number": ["in", sorted(set(parts)) or [""]]},
        fields=["name", "part_number", "revision", "title", "state", "released_on"],
        limit_page_length=0)
    return columns, open_work.outdated_share_rows(shares, revisions)
