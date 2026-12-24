# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import now, require_roles
from chatnext_plm.chatnext_plm.notifications import tell_holder
from chatnext_plm.logic import open_work, persona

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
def get_unconfirmed_shares():
    """Released parts a supplier has been given and not yet confirmed, longest waiting first."""
    require_roles(*ROLES)
    shares = frappe.get_list("PLM Supplier Share", filters={"acknowledged": 0},
                             fields=["name", "user", "item_revision", "shared_on"],
                             limit_page_length=0)
    parts = {r["name"]: r for r in frappe.get_list(
        "PLM Item Revision",
        filters={"name": ["in", [s["item_revision"] for s in shares]], "state": "Released"},
        fields=["name", "part_number", "revision"], limit_page_length=0)}
    rows = [dict(s, part_number=parts[s["item_revision"]]["part_number"],
                 revision=parts[s["item_revision"]]["revision"])
            for s in shares if s["item_revision"] in parts]
    return persona.aging(rows, now(), 0, since_field="shared_on")


@frappe.whitelist()
def force_release_lock(document):
    """Clear a check-out held by someone else (audited through track_changes)."""
    require_roles(*ROLES)
    doc = frappe.get_doc("PLM Document", document)
    doc.check_permission("write")
    if not doc.checked_out_by:
        frappe.throw(frappe._("Document is not checked out"))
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


@frappe.whitelist()
def get_documents_to_release():
    """Drafts with a checked-in version that nobody holds, longest untouched first."""
    require_roles(*ROLES)
    return frappe.get_list(
        "PLM Document",
        filters={"state": "Draft", "version": [">", 0], "checked_out_by": ["is", "not set"]},
        fields=["name", "title", "doc_type", "version", "file", "modified"],
        order_by="modified asc", limit_page_length=0)


def _revisions(filters):
    return frappe.get_list(
        "PLM Item Revision", filters=filters,
        fields=["name", "part_number", "revision", "title", "state", "released_on"],
        limit_page_length=0)


def _shares():
    return frappe.get_list(
        "PLM Supplier Share",
        fields=["name", "user", "item_revision", "shared_on", "acknowledged", "acknowledged_on"],
        order_by="shared_on desc", limit_page_length=0)


@frappe.whitelist()
def get_shares():
    """Every share with its part and whether the supplier has confirmed it."""
    require_roles(*ROLES)
    shares = _shares()
    parts = {r["name"]: r for r in _revisions(
        {"name": ["in", [s["item_revision"] for s in shares]]})}
    return [dict(s, **{f: parts[s["item_revision"]].get(f)
                       for f in ("part_number", "revision", "title", "state")})
            for s in shares if s["item_revision"] in parts]


@frappe.whitelist()
def get_outdated_shares():
    """Suppliers who have a replaced revision and not yet the current one."""
    require_roles(*ROLES)
    shares = _shares()
    numbers = [r["part_number"] for r in _revisions(
        {"name": ["in", [s["item_revision"] for s in shares]]})]
    rows = open_work.outdated_share_rows(shares, _revisions({"part_number": ["in", numbers]}))
    return [dict(r, row="%s %s" % (r["user"], r["part_number"])) for r in rows]


@frappe.whitelist()
def release(document):
    """Release a Draft document; the controller checks permission, versions and check-out."""
    require_roles(*ROLES)
    frappe.get_doc("PLM Document", document).release()
    return {"document": document}


@frappe.whitelist()
def share(item_revision, user, notes=None):
    """Give a supplier a Released revision. Inserting checks create permission and the rest."""
    require_roles(*ROLES)
    if frappe.db.get_value("PLM Item Revision", item_revision, "state") != "Released":
        frappe.throw(frappe._("Only a Released revision can be shared"))
    doc = frappe.new_doc("PLM Supplier Share")
    doc.update({"item_revision": item_revision, "user": user, "notes": notes})
    doc.insert()
    return {"share": doc.name}
