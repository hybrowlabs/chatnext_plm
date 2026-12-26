# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Who may see the CAD records.

A CAD record names a PLM Document, so it is as visible as that document. `permissions.py` decides
that, with its own rules and those of the site. This module asks and never repeats them.
"""

import frappe

DOCUMENT = "PLM Document"
LINKS = {
    "PLM CAD File": ("document",),
    "PLM CAD Checkout": ("document",),
    "PLM CAD Reference": ("parent_document", "child_document"),
}
# These roles see the check-ins of every engineer.
SUPERVISORS = {"PLM Manager", "PLM Administrator", "System Manager"}
NOTHING = "1=0"


def may_read(doc, ptype=None, user=None, **kwargs):
    """has_permission hook: every linked document must be readable."""
    user = user or frappe.session.user
    if user == "Administrator":
        return True
    documents = [doc.get(field) for field in LINKS[doc.doctype]]
    return all(frappe.has_permission(DOCUMENT, "read", name, user=user) for name in documents if name)


def may_read_checkin(doc, ptype=None, user=None, **kwargs):
    """has_permission hook: a manifest lists files, so only its owner and supervisors see it."""
    user = user or frappe.session.user
    return doc.owner == user or _supervises(user)


def file_query(user=None, **kwargs):
    return _documents_condition("PLM CAD File", user)


def checkout_query(user=None, **kwargs):
    return _documents_condition("PLM CAD Checkout", user)


def reference_query(user=None, **kwargs):
    return _documents_condition("PLM CAD Reference", user)


def checkin_query(user=None, **kwargs):
    user = user or frappe.session.user
    return "" if _supervises(user) else f"`tabPLM CAD Check-in`.`owner` = {frappe.db.escape(user)}"


def _supervises(user):
    return user == "Administrator" or bool(SUPERVISORS & set(frappe.get_roles(user)))


def _documents_condition(doctype, user):
    user = user or frappe.session.user
    if user == "Administrator":
        return ""
    try:
        documents = frappe.qb.get_query(
            DOCUMENT, fields=["name"], user=user, ignore_permissions=False).get_sql()
    except frappe.PermissionError:
        return NOTHING
    columns = [f"`tab{doctype}`.`{field}`" for field in LINKS[doctype]]
    return " and ".join(f"(ifnull({column}, '') = '' or {column} in ({documents}))" for column in columns)
