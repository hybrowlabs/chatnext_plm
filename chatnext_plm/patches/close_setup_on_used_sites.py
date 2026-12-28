# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The guided setup (#787) and its checklist (#788) are for new sites. Do not offer them where PLM is already in use."""

import frappe

IN_USE = ("PLM Item Revision", "PLM ECO", "PLM Document")


def execute():
    if any(frappe.get_all(doctype, limit=1) for doctype in IN_USE):
        for field in ("setup_closed", "checklist_closed"):
            frappe.db.set_single_value("PLM Settings", field, 1)
