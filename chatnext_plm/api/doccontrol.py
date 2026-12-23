# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import now, require_roles
from chatnext_plm.logic import persona

ROLES = ("PLM Document Controller",)
STALE_DAYS = 7


def _held():
    return frappe.get_list("PLM Document", filters={"checked_out_by": ["is", "set"]},
                           fields=["name", "title", "checked_out_by", "checked_out_on"])


@frappe.whitelist()
def get_checkouts():
    require_roles(*ROLES)
    return persona.aging(_held(), now(), 0, since_field="checked_out_on")


@frappe.whitelist()
def force_release_lock(document):
    """Clear a check-out held by someone else (audited through track_changes)."""
    require_roles(*ROLES)
    doc = frappe.get_doc("PLM Document", document)
    doc.check_permission("write")
    if not doc.checked_out_by:
        frappe.throw("Document is not checked out")
    doc.add_comment("Info", "Check-out by %s released by document controller" % doc.checked_out_by)
    doc.checked_out_by = None
    doc.checked_out_on = None
    doc.flags.plm_internal = True
    doc.save()
    return {"document": document}


@frappe.whitelist()
def card_stale_checkouts(filters=None):
    require_roles(*ROLES)
    # 0 or unset turns the reminders off; the card still needs a threshold to count by.
    days = frappe.db.get_single_value("PLM Settings", "stale_checkout_days") or STALE_DAYS
    return {"value": len(persona.stale_checkouts(_held(), now(), days)), "fieldtype": "Int"}
