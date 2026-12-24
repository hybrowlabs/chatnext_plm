# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Give parts synced before the upgrade their released documents on the Item."""

import frappe

from chatnext_plm.integration import item_files


def execute():
    if frappe.db.get_single_value("PLM Settings", "enable_release_sync") == 0:
        return
    items = frappe.get_all("PLM Item Revision", pluck="erpnext_item",
                           filters={"state": "Released", "erpnext_item": ["is", "set"]})
    for item in sorted(set(items)):
        item_files.refresh(item)
