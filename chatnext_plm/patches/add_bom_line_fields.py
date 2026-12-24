# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Add the BOM Item custom fields and give existing PLM BOM lines their id."""

import frappe

from chatnext_plm.install import ensure_custom_fields


def execute():
    ensure_custom_fields()
    for name in frappe.get_all("PLM BOM Line", filters={"bom_line_id": ["is", "not set"]},
                               pluck="name"):
        frappe.db.set_value("PLM BOM Line", name, "bom_line_id", frappe.generate_hash(length=10),
                            update_modified=False)
