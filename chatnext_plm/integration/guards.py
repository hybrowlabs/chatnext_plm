# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""doc_events handlers on ERPNext Item and BOM (docs/03 section 6)."""

import frappe
from frappe import _

from chatnext_plm.logic import sync as plan
from chatnext_plm.logic.sync_queue import MAX_ATTEMPTS

SYNC_FLAG = "in_plm_sync"


def item_validate(doc, method=None):
    """Block direct edits of PLM-controlled fields on a PLM-managed Item."""
    if doc.is_new():
        return
    # The stored link counts too: read_only does not stop a save from clearing it.
    before = doc.get_doc_before_save()
    if not (doc.get("plm_item_revision") or (before and before.get("plm_item_revision"))):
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
    # Attempts are marked used up so the hourly job leaves this to a manual retry.
    frappe.db.set_value("PLM BOM", effect["plm_bom"],
                        {"sync_status": effect["sync_status"], "sync_error": effect["sync_error"],
                         "sync_attempts": MAX_ATTEMPTS},
                        update_modified=False)
    frappe.log_error(title="PLM drift", message="%s: %s" % (doc.name, effect["sync_error"]))
    _notify_owner(effect["plm_bom"], effect["sync_error"])


def _notify_owner(plm_bom, message):
    owner = frappe.db.get_value("PLM BOM", plm_bom, "owner")
    if not owner or owner in ("Administrator", "Guest"):
        return
    try:
        frappe.sendmail(recipients=[owner], subject="%s: %s" % (plm_bom, message), message=message,
                        reference_doctype="PLM BOM", reference_name=plm_bom)
    except Exception:
        # A missing mail setup must not block the cancellation in ERPNext.
        frappe.log_error(title="PLM drift notification failed: %s" % plm_bom)
