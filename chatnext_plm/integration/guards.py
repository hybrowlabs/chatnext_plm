# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""doc_events handlers on ERPNext Item, BOM and Work Order (docs/03 section 6)."""

import frappe
from frappe import _

from chatnext_plm.logic import history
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


def version_before_insert(doc, method=None):
    doc.data = history.without_private_changes(doc.ref_doctype, doc.data)


def item_on_trash(doc, method=None):
    errors = plan.guard_item_delete(bool(doc.get("plm_item_revision")))
    if errors:
        frappe.throw(_(errors[0]), title=_("Controlled by PLM"))


def work_order_warning(doc, method=None):
    """Warn, never block, when the selected BOM belongs to a superseded PLM revision."""
    bom_no = doc.get("bom_no")
    plm_bom = bom_no and frappe.db.get_value("BOM", bom_no, "plm_bom")
    if not plm_bom:
        return
    bom = frappe.db.get_value("PLM BOM", plm_bom, ["state", "item_revision"], as_dict=True)
    if not bom:
        return
    revision = frappe.db.get_value("PLM Item Revision", bom.item_revision,
                                   ["state", "part_number"], as_dict=True)
    if not revision or "Obsolete" not in (bom.state, revision.state):
        return
    newer = frappe.db.get_value(
        "PLM Item Revision", {"part_number": revision.part_number, "state": "Released"}, "name")
    if not newer:
        return
    message = _("{0} is superseded: revision {1} is now released.").format(bom_no, newer)
    erp_bom = frappe.db.get_value("PLM BOM", {"item_revision": newer, "state": "Released"}, "erpnext_bom")
    if erp_bom:
        message += " " + _("Its BOM is {0}.").format(erp_bom)
    frappe.msgprint(message, title=_("Superseded BOM"), indicator="orange")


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
    from chatnext_plm.chatnext_plm import notifications

    # A missing mail setup must not block, or interrupt, the cancellation in ERPNext.
    notifications._send(recipients=[owner], subject="%s: %s" % (plm_bom, message),
                        message=notifications.linked(message, "PLM BOM", plm_bom),
                        reference_doctype="PLM BOM", reference_name=plm_bom)
