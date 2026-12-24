# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import now, require_roles
from chatnext_plm.chatnext_plm.notifications import tell_holder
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
def get_unlinked_documents():
    """Current documents that no part revision links to, most recently changed first."""
    require_roles(*ROLES)
    linked = set(frappe.get_all("PLM Document Link", filters={"parenttype": "PLM Item Revision"},
                                pluck="document"))
    documents = frappe.get_list("PLM Document", filters={"state": ["!=", "Obsolete"]},
                                fields=["name", "title", "doc_type", "state"],
                                order_by="modified desc", limit_page_length=0)
    return [d for d in documents if d["name"] not in linked][:50]


@frappe.whitelist()
def force_release_lock(document):
    """Clear a check-out held by someone else (audited through track_changes)."""
    require_roles(*ROLES)
    doc = frappe.get_doc("PLM Document", document)
    doc.check_permission("write")
    if not doc.checked_out_by:
        frappe.throw("Document is not checked out")
    holder = doc.checked_out_by
    doc.add_comment("Info", "Check-out by %s released by document controller" % holder)
    doc.checked_out_by = None
    doc.checked_out_on = None
    doc.flags.plm_internal = True
    doc.save()
    tell_holder(doc.name, doc.title, holder)
    return {"document": document}


@frappe.whitelist()
def card_stale_checkouts(filters=None):
    require_roles(*ROLES)
    # 0 or unset turns the reminders off; the card still needs a threshold to count by.
    days = frappe.db.get_single_value("PLM Settings", "stale_checkout_days") or STALE_DAYS
    return {"value": len(persona.stale_checkouts(_held(), now(), days)), "fieldtype": "Int"}
