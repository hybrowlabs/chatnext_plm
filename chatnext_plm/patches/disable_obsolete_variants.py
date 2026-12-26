# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Disable again the Items of obsolete variants that a save of their template had enabled.

The hourly retry does it, so an Item with stock or open Work Orders stays enabled and says why.
"""

import frappe


def execute():
    revisions = frappe.get_all("Item", pluck="plm_item_revision", filters={
        "variant_of": ["is", "set"], "disabled": 0, "plm_lifecycle_state": "Obsolete",
        "plm_item_revision": ["is", "set"]})
    for name in revisions:
        if frappe.db.get_value("PLM Item Revision", name, "state") == "Obsolete":
            frappe.db.set_value("PLM Item Revision", name, {
                "sync_status": "Failed", "sync_attempts": 0,
                "sync_error": "Its Item was enabled again when the template was saved."}, update_modified=False)
