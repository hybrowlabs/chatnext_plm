# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api import engineer
from chatnext_plm.api.guard import require_names, require_roles, session_user, today_date
from chatnext_plm.logic import notify, persona

CHANGES_SHOWN = 200
NOTIFICATIONS_SHOWN = 100
# What a message can be about; the page leaves out those of other apps.
NOTIFIED = ("PLM ECO", "PLM ECR", "PLM Item Revision", "PLM BOM", "PLM Document",
            "PLM Supplier Share")


@frappe.whitelist()
def get_my_home():
    """Route of the caller's persona home page (highest priority role)."""
    return persona.home_route_for(frappe.get_roles())


def get_home_page(user):
    """Hook: the page Frappe opens after sign-in, by our priority and not by the order of the roles.

    With this hook set, Frappe skips ``website_user_home_page``, so other users get that here.
    """
    others = frappe.get_hooks("website_user_home_page")
    return persona.home_route_for(frappe.get_roles(user)) or (others[-1] if others else None)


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


def my_notifications(**filters):
    """The filters of the caller's own messages about PLM records."""
    return dict(filters, for_user=session_user(), document_type=["in", NOTIFIED])


@frappe.whitelist()
def get_notifications():
    """The caller's own messages about PLM records, the newest first."""
    rows = frappe.get_all(
        "Notification Log", filters=my_notifications(),
        fields=["name", "subject", "document_type", "document_name", "read", "creation"],
        order_by="creation desc", limit=NOTIFICATIONS_SHOWN)
    names = {doctype: [r["document_name"] for r in rows if r["document_type"] == doctype]
             for doctype in ("PLM ECO", "PLM BOM")}
    states = _values("PLM ECO", names["PLM ECO"], "state")
    revisions = _values("PLM BOM", names["PLM BOM"], "item_revision")
    roles, today = frappe.get_roles(), today_date()
    out = []
    for row in rows:
        doctype, name = row["document_type"], row["document_name"]
        if doctype == "PLM BOM":  # shown on its part's page
            doctype, name = "PLM Item Revision", revisions.get(name)
        out.append({"name": row["name"], "text": notify.plain(row["subject"]),
                    "unread": not row["read"], "when": persona.short_time(row["creation"], today),
                    "route": persona.record_route(roles, doctype, name, states.get(name))})
    return out


def _values(doctype, names, field):
    if not names:
        return {}
    return {r["name"]: r[field] for r in frappe.get_all(
        doctype, filters={"name": ["in", names]}, fields=["name", field])}


@frappe.whitelist(methods=["POST"])
def mark_notifications_read(name=None):
    """Mark one of the caller's messages as read, or without a name all of them."""
    filters = my_notifications(read=0)
    if name is not None:
        require_names(name)
        filters["name"] = name
    frappe.db.set_value("Notification Log", filters, "read", 1, update_modified=False)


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
    today = today_date()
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
