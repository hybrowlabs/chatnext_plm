# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""doc_events handlers on ERPNext Item, BOM and Work Order (docs/03 section 6)."""

import frappe
from frappe import _

from chatnext_plm.logic import history
from chatnext_plm.logic.bom_types import is_manufacturing, key, preferred, takes_default
from chatnext_plm.logic import sync as plan
from chatnext_plm.logic.sync_queue import MAX_ATTEMPTS

SYNC_FLAG = "in_plm_sync"
#: The Item that item_before_rename allowed to be merged into the one with the part number.
MERGE_FLAG = "plm_merging_item"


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
    if frappe.flags.get(SYNC_FLAG):
        return  # sample data is being removed (chatnext_plm.samples)
    if doc.get("name") and doc.get("name") == frappe.flags.get(MERGE_FLAG):
        return  # a merge deletes the Item after its links have moved
    errors = plan.guard_item_delete(bool(doc.get("plm_item_revision")))
    if errors:
        frappe.throw(_(errors[0]), title=_("Controlled by PLM"))


def item_before_rename(doc, method=None, old=None, new=None, merge=False):
    revision = doc.get("plm_item_revision")
    part_number = revision and (frappe.db.get_value("PLM Item Revision", revision, "part_number") or revision)
    errors = plan.guard_item_rename(part_number, new)
    if errors:
        frappe.throw(_(errors[0]), title=_("Controlled by PLM"))
    if merge:
        frappe.flags[MERGE_FLAG] = old


def work_order_warning(doc, method=None):
    """Warn, never block, when the selected BOM belongs to a superseded PLM revision."""
    bom_no = doc.get("bom_no")
    plm_bom = bom_no and frappe.db.get_value("BOM", bom_no, "plm_bom")
    if not plm_bom:
        return
    bom = frappe.db.get_value("PLM BOM", plm_bom, ["state", "item_revision", "bom_type", "plant"], as_dict=True)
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
    candidates = frappe.get_all(
        "PLM BOM", filters={"item_revision": newer, "state": "Released"},
        fields=["bom_type", "plant", "erpnext_bom"])
    released = preferred([b for b in candidates if key(b) == key(bom)] or candidates)
    erp_bom = released and is_manufacturing(released.get("bom_type")) and released.get("erpnext_bom")
    if erp_bom:
        message += " " + _("Its BOM is {0}.").format(erp_bom)
    frappe.msgprint(message, title=_("Superseded BOM"), indicator="orange")


def _is_other_type(erp_bom):
    """True for the ERPNext BOM of a PLM BOM that is not a Manufacturing one."""
    plm_bom = erp_bom and frappe.db.get_value("BOM", erp_bom, "plm_bom")
    return bool(plm_bom) and not _plm_takes_default(plm_bom)


def _plm_takes_default(plm_bom):
    bom = frappe.db.get_value("PLM BOM", plm_bom, ["bom_type", "plant"], as_dict=True)
    return takes_default(bom or {})


def bom_refuse_default(doc, method=None):
    """Before ERPNext moves the default: only Manufacturing for all plants may take it."""
    plm_bom = doc.get("plm_bom")
    if plm_bom and doc.get("is_default") and not _plm_takes_default(plm_bom):
        doc.is_default = 0


def bom_drop_default(doc, method=None):
    """After ERPNext picked a default: it takes any active BOM when the item has
    none, and promotes another when the default is cancelled."""
    default = frappe.db.get_value("Item", doc.item, "default_bom")
    for name in {default, doc.name}:
        if not _is_other_type(name):
            continue
        frappe.db.set_value("BOM", name, "is_default", 0)
        if name == default:
            frappe.db.set_value("Item", doc.item, "default_bom", None)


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
    notifications._send(recipients=notifications.user_or_managers(owner),
                        subject="%s: %s" % (plm_bom, message),
                        message=notifications.linked(message, "PLM BOM", plm_bom),
                        reference_doctype="PLM BOM", reference_name=plm_bom)
