# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Subcontracting BOMs that still name the replaced BOM of a part.

A Subcontracting Order takes the BOM that the active Subcontracting BOM of its part names, not the
default BOM. ERPNext does not change that name when the part gets a new BOM.
"""

import frappe
from frappe import _

from chatnext_plm.integration import parent_boms

DOCTYPE = "Subcontracting BOM"
SAVEPOINT = "plm_subcontracting_bom"


def move(erp_bom):
    """Name the new BOM in each of them. Returns why ERPNext refused, if it did."""
    errors = []
    older = parent_boms.older(erp_bom)
    for name in older and frappe.get_all(
            DOCTYPE, filters={"finished_good_bom": ["in", older], "is_active": 1}, pluck="name"):
        frappe.db.savepoint(SAVEPOINT)
        try:
            doc = frappe.get_doc(DOCTYPE, name)
            doc.finished_good_bom = erp_bom
            doc.save(ignore_permissions=True)
        except frappe.ValidationError as error:
            frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - rolls back to the savepoint only
            errors.append(_("The Subcontracting BOM {0} still names a replaced BOM: {1}").format(
                name, frappe.utils.strip_html(str(error))))
    return errors
