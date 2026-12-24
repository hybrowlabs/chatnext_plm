# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Supplier API. Suppliers only ever see Released revisions shared with them."""
import frappe

from chatnext_plm.api.guard import now, require_roles, session_user
from chatnext_plm.logic import persona

ROLES = ("PLM Supplier",)


def _shares(user):
    return frappe.get_all(
        "PLM Supplier Share", filters={"user": user},
        fields=["name", "user", "item_revision", "acknowledged", "acknowledged_on", "shared_on"])


def _download_path(url):
    """Only files stored on this site are offered; anything else could be any link."""
    return url if (url or "").startswith(("/files/", "/private/files/")) else None


@frappe.whitelist()
def get_shared_parts():
    require_roles(*ROLES)
    user = session_user()
    shares = _shares(user)
    revs = frappe.get_all(
        "PLM Item Revision", filters={"name": ["in", [s["item_revision"] for s in shares] or [""]]},
        fields=["name", "part_number", "revision", "title", "state", "released_on"])
    allowed = persona.shared_released(revs, shares, user)
    for r in allowed:
        mine = [s for s in shares if s["item_revision"] == r["name"]]
        share = min(mine, key=lambda s: bool(s["acknowledged"]))  # an open one first
        r["share"], r["acknowledged"] = share["name"], share["acknowledged"]
        confirmed = share.get("acknowledged_on") if share["acknowledged"] else None
        r["confirmed_on"] = str(confirmed)[:10] if confirmed else None
        r["previous_revision"] = persona.previous_confirmed_revision(r, revs, shares, user)
        links = frappe.get_all(
            "PLM Document Link", filters={"parent": r["name"], "parenttype": "PLM Item Revision"},
            pluck="document")
        # Only Released documents flagged external_visible reach a supplier.
        r["documents"] = [
            {"document": d["name"], "title": d.get("title") or d["name"],
             "file": _download_path(d.get("file"))}
            for d in frappe.get_all(
                "PLM Document",
                filters={"name": ["in", links or [""]], "state": "Released", "external_visible": 1},
                fields=["name", "title", "file"])]
    return allowed


@frappe.whitelist()
def acknowledge(share):
    require_roles(*ROLES)
    user = session_user()
    row = frappe.db.get_value("PLM Supplier Share", share, ["name", "user", "acknowledged"], as_dict=True)
    if not row or not persona.can_supplier_acknowledge(row, user):
        frappe.throw("Not permitted", frappe.PermissionError)
    frappe.db.set_value("PLM Supplier Share", share, {"acknowledged": 1, "acknowledged_on": now()})
    return {"share": share}


@frappe.whitelist()
def supplier_users(doctype, txt, searchfield, start, page_len, filters):
    """Link search for whoever may create a share: enabled users with the supplier role."""
    require_roles("PLM Document Controller")  # with managers, the roles that create shares
    holders = frappe.get_all(
        "Has Role", filters={"role": "PLM Supplier", "parenttype": "User"}, pluck="parent")
    users = frappe.get_all(
        "User", filters={"name": ["in", holders or [""]], "enabled": 1},
        fields=["name", "full_name"], order_by="name")
    wanted = (txt or "").lower()
    found = [[u["name"], u.get("full_name")] for u in users
             if wanted in (u["name"] + " " + (u.get("full_name") or "")).lower()]
    return found[int(start):int(start) + int(page_len)]
