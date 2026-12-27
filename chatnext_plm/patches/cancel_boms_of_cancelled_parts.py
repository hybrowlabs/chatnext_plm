# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Cancel the open BOMs of revisions that were cancelled before the revision did this itself."""

import frappe

from chatnext_plm.chatnext_plm import bom_data


def execute():
    for name in frappe.get_all("PLM Item Revision", filters={"state": "Cancelled"}, pluck="name"):
        bom_data.cancel_open_boms(name)
