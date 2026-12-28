# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""An obsolete part that ERPNext still needs for its stock or orders is not ordered again (docs/03 section 3)."""

from html import escape

import frappe
from frappe import _

from chatnext_plm.logic.numbers import quantity

LEVEL, QTY = "warehouse_reorder_level", "warehouse_reorder_qty"


def stop(item):
    """Set the reorder levels of an Item to 0, and return a comment that names the old ones, or None.

    The rows stay: ERPNext gives a variant without rows the levels of its template.
    """
    if not item.get("reorder_levels") and item.get("variant_of"):
        for row in frappe.get_doc("Item", item.variant_of).get("reorder_levels") or []:
            item.append("reorder_levels", {field: row.get(field) for field in (
                "warehouse_group", "warehouse", "material_request_type", LEVEL, QTY)})
    old = []
    for row in item.get("reorder_levels") or []:
        if row.get(LEVEL) or row.get(QTY):
            old.append(_("{0}: level {1}, quantity {2}, {3}").format(
                escape(row.get("warehouse") or ""), quantity(row.get(LEVEL) or 0), quantity(row.get(QTY) or 0),
                _(row.get("material_request_type") or "")))
            row.update({LEVEL: 0, QTY: 0})
    if not old:
        return None
    return "<br>".join([_("This part is obsolete in PLM, so its reorder levels were set to 0. They were:"), *old])
