# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Keep one share per supplier and part, so that the unique key can be added.

The acknowledged share stays, else the oldest. The others can be restored from Deleted Document.
"""

import frappe


def execute():
    if not frappe.db.table_exists("PLM Supplier Share"):
        return
    seen = set()
    shares = frappe.get_all("PLM Supplier Share",
                            fields=["name", "user", "item_revision", "acknowledged", "creation"])
    for share in sorted(shares, key=lambda share: (not share.acknowledged, share.creation)):
        key = (share.user, share.item_revision)
        if key in seen:
            frappe.delete_doc("PLM Supplier Share", share.name, force=True, ignore_permissions=True)
        seen.add(key)
