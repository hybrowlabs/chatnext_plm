# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Keep one share per supplier and part, so that the unique key can be added.

The acknowledged share stays, else the oldest. The others can be restored from Deleted Document.
"""

import frappe

from chatnext_plm.chatnext_plm.shares import delete_repeats


def execute():
    if frappe.db.table_exists("PLM Supplier Share"):
        delete_repeats(lambda share: (share.user, share.item_revision))
