# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Release -> ERPNext sync triggers.

Release in PLM is committed first; the sync runs afterwards in a background
job (``enqueue_after_commit``) so a failed sync never rolls back an approval
(docs/03 section 8). Everything is idempotent, so a repeated trigger is safe.
"""

import frappe

from chatnext_plm.logic import sync as plan
from chatnext_plm.logic import sync_queue

REVISION = "PLM Item Revision"
BOM = "PLM BOM"


def queue_release_sync(items=(), boms=(), obsolete=()):
    """Mark objects Queued and run the batch in the background."""
    items, boms, obsolete = list(items), list(boms), list(obsolete)
    if frappe.db.get_single_value("PLM Settings", "enable_release_sync") == 0:
        return  # PLM Settings: release sync switched off; a Manager can sync from the form later
    boms += [name for name in _waiting_boms(items) if name not in boms]
    for doctype, names in ((REVISION, items + obsolete), (BOM, boms)):
        for name in names:
            # A new event gets all its retries, whatever the record used up before.
            frappe.db.set_value(doctype, name, {"sync_status": "Queued", "sync_attempts": 0, "sync_error": ""},
                                update_modified=False)
    if items or boms or obsolete:
        frappe.enqueue("chatnext_plm.integration.triggers.run_release_batch", items=items, boms=boms,
                       obsolete=obsolete, enqueue_after_commit=True)


def _waiting_boms(revisions):
    """BOMs released before their revision had an Item. Their own retries may have ended."""
    if not revisions:
        return []
    return frappe.get_all(BOM, filters={
        "item_revision": ["in", revisions], "state": "Released",
        "sync_status": ["in", list(sync_queue.RETRYABLE)]}, pluck="name")


def _existing(doctype, names):
    return [name for name in names if frappe.db.exists(doctype, name)]


def run_release_batch(items=(), boms=(), obsolete=()):
    """Items (templates before variants), BOMs children-first, then obsoletions. Never raises."""
    from chatnext_plm import sync_jobs

    frappe.set_user("Administrator")
    # Sample data can be removed while this waits in the queue, or while it runs.
    items, obsolete = _existing(REVISION, items), _existing(REVISION, obsolete)
    # A variant's Item needs its template's Item; the sort is stable otherwise.
    for name in sorted(items, key=lambda n: bool(frappe.db.get_value(REVISION, n, "variant_of"))):
        sync_jobs.run_one(REVISION, name)
    boms = _existing(BOM, boms)
    if boms:
        docs = [frappe.get_doc(BOM, n).as_dict() for n in boms]
        try:
            order = plan.sync_order(docs)
        except ValueError:
            order = list(boms)
        order = _retire_last(order, {doc["name"]: doc for doc in docs})
        for name in order:
            sync_jobs.run_one(BOM, name)
    for name in obsolete:
        sync_jobs.run_one(REVISION, name)


def _retire_last(order, docs):
    """The new BOMs first, then the retired ones from the top down.

    A retired BOM stays active while an active one names it. The new BOMs would take it as the default
    of its Item, so that ends before they are made.
    """
    from chatnext_plm.integration import service

    retired = [name for name in order if docs[name].get("state") == "Obsolete"]
    for name in retired:
        erp = docs[name].get("erpnext_bom")
        item = erp and frappe.db.get_value("BOM", {"name": erp, "docstatus": 1}, "item")
        if item:
            service.drop_default(erp, item)
    return [name for name in order if name not in retired] + retired[::-1]


def on_eco_release(eco):
    """``chatnext_plm_on_eco_release`` hook: queue the sync for an ECO's items."""
    rows = [r.as_dict() for r in eco.affected_items]
    jobs = plan.release_jobs(rows)
    # A "BOM from" picked by hand may never have been released, so there is nothing to sync.
    replacing = {r.get("bom_to") for r in rows}
    jobs["boms"] = [name for name in jobs["boms"] if name in replacing
                    or frappe.db.get_value(BOM, name, "state") == "Obsolete"]
    queue_release_sync(**jobs)


def on_state_change(doc, method=None):
    """doc_events ``on_update`` for PLM Item Revision / PLM BOM saved via the form/workflow."""
    if frappe.flags.get("plm_adopting") or frappe.flags.get("in_plm_sync"):
        return  # adoption links existing ERPNext records; sync writes must not re-trigger
    before = doc.get_doc_before_save()
    action = plan.state_change_action(before.get("state") if before else None, doc.get("state"))
    if action == "sync":
        if doc.doctype == REVISION:
            queue_release_sync(items=[doc.name])
        else:
            parent = frappe.db.get_value(REVISION, doc.item_revision, ["erpnext_item", "state"], as_dict=True)
            # An unreleased parent syncs when it is released, and takes this BOM along.
            missing = not parent.erpnext_item and parent.state == "Released"
            queue_release_sync(items=[doc.item_revision] if missing else [], boms=[doc.name])
    elif action == "obsolete":
        if doc.doctype == REVISION:
            queue_release_sync(obsolete=[doc.name])
        elif doc.get("erpnext_bom"):
            queue_release_sync(boms=[doc.name])
