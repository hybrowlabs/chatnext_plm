# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Record-level permission hooks driven by ``permissions_matrix``.

Frappe role permissions are per DocType. Read-only stakeholders must
additionally be limited to Released records, so list queries and single-record
checks both go through the same rules. External suppliers have no DocType read
on PLM records: ``chatnext_plm.api.supplier`` serves what is shared with them.
"""

import frappe

from chatnext_plm import extensions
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
    return pm.record_visible(_roles(user), doctype, doc.get("state"))


def _record(doc, doctype, ptype, user):
    if not (_allowed(doc, doctype, user) or ptype == "create" and doc.is_new()):
        return False
    user = user or frappe.session.user
    return user in BYPASS_USERS or extensions.allows(doc, ptype, user)


def item_revision_query(user=None):
    return _condition(pm.ITEM_REVISION, user)


def bom_query(user=None):
    return _condition(pm.BOM, user)


def document_query(user=None):
    return _condition(pm.DOCUMENT, user)


def eco_query(user=None):
    return _condition(pm.ECO, user)


def item_revision_has_permission(doc, ptype=None, user=None):
    return _record(doc, pm.ITEM_REVISION, ptype, user)


def bom_has_permission(doc, ptype=None, user=None):
    return _record(doc, pm.BOM, ptype, user)


def document_has_permission(doc, ptype=None, user=None):
    return _record(doc, pm.DOCUMENT, ptype, user)


def eco_has_permission(doc, ptype=None, user=None):
    return _record(doc, pm.ECO, ptype, user)
