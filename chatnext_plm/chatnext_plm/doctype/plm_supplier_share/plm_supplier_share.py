# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
from frappe.model.document import Document


class PLMSupplierShare(Document):
    pass


def _own_rows_only(user):
    """The user to limit to, or None for staff who see every share."""
    import frappe

    user = user or frappe.session.user
    roles = set(frappe.get_roles(user))
    staff = {"PLM Administrator", "PLM Manager", "System Manager"}
    return user if "PLM Supplier" in roles and not staff & roles else None


def permission_query_conditions(user=None):
    """Suppliers see only their own share rows."""
    import frappe

    limited = _own_rows_only(user)
    return "`tabPLM Supplier Share`.`user` = %s" % frappe.db.escape(limited) if limited else ""


def has_permission(doc, ptype=None, user=None):
    """The same rule for single records, which list conditions do not cover."""
    limited = _own_rows_only(user)
    return not limited or doc.get("user") == limited
