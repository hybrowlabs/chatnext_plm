# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
from datetime import date

import frappe

from chatnext_plm.api import engineer
from chatnext_plm.api.guard import require_roles
from chatnext_plm.logic import persona

CHANGES_SHOWN = 200


@frappe.whitelist()
def get_my_home():
    """Route of the caller's persona home page (highest priority role)."""
    return persona.home_route_for(frappe.get_roles())


def has_desk_app_permission():
    """Whether to offer the Desk app: portal users land on their Studio page instead."""
    return frappe.db.get_value("User", frappe.session.user, "user_type") != "Website User"


@frappe.whitelist()
def get_navigation():
    """The menu shown on every persona page, limited to what the caller may open."""
    lists = [doctype for _, doctype in persona.NAV_LISTS
             if has_desk_app_permission() and frappe.has_permission(doctype, "read")]
    return persona.navigation(frappe.get_roles(), lists)


@frappe.whitelist()
def get_user_name():
    """The caller's own name, shown at the head of the side bar."""
    return {"full_name": frappe.db.get_value("User", frappe.session.user, "full_name")}


@frappe.whitelist()
def get_changes():
    """The change orders the caller may read, the most recently changed first."""
    require_roles(*engineer.READERS)
    changes = frappe.get_list(
        "PLM ECO",
        fields=["name", "title", "state", "owner", "requested_by", "submitted_on",
                "effective_date", "released_on"],
        order_by="modified desc", limit=CHANGES_SHOWN)
    users = [change["requested_by"] or change["owner"] for change in changes]
    names = _full_names(users)
    today = date.fromisoformat(frappe.utils.nowdate())
    for change, user in zip(changes, users):
        change["raised_by"] = names.get(user) or user
        change["submitted"] = persona.short_date(change["submitted_on"], today)
        change["due"] = persona.short_date(
            change["released_on"] or change["effective_date"], today)
    return changes


@frappe.whitelist()
def get_requests():
    """The change requests the caller may read, the most recently changed first."""
    require_roles(*engineer.READERS)
    # The change page also shows these, so a role that reads none gets none, not an error.
    if not frappe.has_permission("PLM ECR", "read"):
        return []
    requests = frappe.get_list(
        "PLM ECR", fields=["name", "title", "state", "severity", "linked_eco", "owner"],
        order_by="modified desc", limit=CHANGES_SHOWN)
    names = _full_names([request["owner"] for request in requests])
    for request in requests:
        request["raised_by"] = names.get(request["owner"]) or request["owner"]
    return requests


def _full_names(users):
    return {u["name"]: u["full_name"] for u in frappe.get_all(
        "User", filters={"name": ["in", users or [""]]}, fields=["name", "full_name"])}


@frappe.whitelist()
def get_library_documents():
    """The documents the caller may read, the most recently changed first."""
    require_roles(*engineer.READERS)
    if not frappe.has_permission("PLM Document", "read"):
        return []
    documents = frappe.get_list(
        "PLM Document", fields=["name", "title", "version", "state", "checked_out_by", "file"],
        order_by="modified desc", limit=CHANGES_SHOWN)
    names = _full_names([d["checked_out_by"] for d in documents if d["checked_out_by"]])
    # The document page checks files in and out, and serves only these roles.
    can_open = persona.has_any_role(frappe.get_roles(), engineer.ROLES + persona.SUPERVISORS)
    # A desk user who may edit keeps the form for what the app page does not offer them.
    on_desk = (not can_open and has_desk_app_permission()
               and frappe.has_permission("PLM Document", "write"))
    for document in documents:
        holder = document["checked_out_by"]
        document["held_by"] = (names.get(holder) or holder) if holder else "Nobody"
        document["can_open"] = can_open
        document["can_edit_on_desk"] = bool(on_desk)
    return documents
