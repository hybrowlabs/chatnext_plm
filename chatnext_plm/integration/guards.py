# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""doc_events handlers on ERPNext Item and BOM (docs/03 section 6)."""

import frappe
from frappe import _

from chatnext_plm.logic import sync as plan

SYNC_FLAG = "in_plm_sync"


def item_validate(doc, method=None):
    """Block direct edits of PLM-controlled fields on a PLM-managed Item."""
    if doc.is_new() or not doc.get("plm_item_revision"):
        return
    changed = [f for f in plan.PLM_CONTROLLED_ITEM_FIELDS if doc.has_value_changed(f)]
    errors = plan.guard_item_edit(changed, True, from_sync=bool(frappe.flags.get(SYNC_FLAG)))
    if errors:
        frappe.throw("<br>".join(_(e) for e in errors), title=_("Controlled by PLM"))


def item_on_trash(doc, method=None):
    errors = plan.guard_item_delete(bool(doc.get("plm_item_revision")))
    if errors:
        frappe.throw(_(errors[0]), title=_("Controlled by PLM"))


def bom_on_cancel(doc, method=None):
    """Record drift on the PLM BOM when its ERPNext BOM is cancelled elsewhere."""
    effect = plan.bom_cancel_effect(doc.get("plm_bom"))
    if not effect or frappe.flags.get(SYNC_FLAG):
        return
    frappe.db.set_value("PLM BOM", effect["plm_bom"],
                        {"sync_status": effect["sync_status"], "sync_error": effect["sync_error"]},
                        update_modified=False)
    frappe.log_error(title="PLM drift", message="%s: %s" % (doc.name, effect["sync_error"]))
