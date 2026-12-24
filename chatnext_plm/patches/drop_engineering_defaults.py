# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Before #322 every synced BOM became the default; take that back from non-Manufacturing ones.

An Item left without a default stays so until a Manufacturing BOM is chosen or released.
"""

import frappe

from chatnext_plm.integration import guards


def execute():
    for erp in frappe.get_all("BOM", filters={"plm_bom": ["is", "set"], "docstatus": 1, "is_default": 1},
                              fields=["name", "item"]):
        guards.bom_drop_default(erp)
