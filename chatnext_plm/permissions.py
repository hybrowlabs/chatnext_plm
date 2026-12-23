# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Record-level permission hooks driven by ``permissions_matrix``.

Frappe role permissions are per DocType. Read-only stakeholders and external
suppliers must additionally be limited to Released (and for suppliers,
externally shared) records, so list queries and single-record checks both go
through the same rules.
"""

import frappe

from chatnext_plm import permissions_matrix as pm

BYPASS_USERS = ("Administrator",)


def _roles(user):
    return frappe.get_roles(user)


def _condition(doctype, user):
    user = user or frappe.session.user
    if user in BYPASS_USERS:
        return ""
    return pm.query_condition(_roles(user), doctype, escape=lambda v: frappe.db.escape(v))


def _allowed(doc, doctype, user):
    user = user or frappe.session.user
    if user in BYPASS_USERS:
        return True
    return pm.record_visible(_roles(user), doctype, doc.get("state"),
                             **{f: doc.get(f) for f, _v in _filter_fields(doctype)})


def _filter_fields(doctype):
    seen = set()
    for per_role in pm.EXTRA_FILTERS.values():
        for field, value in per_role.get(doctype, ()):
            if field not in seen:
                seen.add(field)
                yield field, value


def item_revision_query(user=None):
    return _condition(pm.ITEM_REVISION, user)


def bom_query(user=None):
    return _condition(pm.BOM, user)


def document_query(user=None):
    return _condition(pm.DOCUMENT, user)


def eco_query(user=None):
    return _condition(pm.ECO, user)


def item_revision_has_permission(doc, ptype=None, user=None):
    return _allowed(doc, pm.ITEM_REVISION, user) or ptype == "create" and doc.is_new()


def bom_has_permission(doc, ptype=None, user=None):
    return _allowed(doc, pm.BOM, user) or ptype == "create" and doc.is_new()


def document_has_permission(doc, ptype=None, user=None):
    return _allowed(doc, pm.DOCUMENT, user) or ptype == "create" and doc.is_new()


def eco_has_permission(doc, ptype=None, user=None):
    return _allowed(doc, pm.ECO, user) or ptype == "create" and doc.is_new()
