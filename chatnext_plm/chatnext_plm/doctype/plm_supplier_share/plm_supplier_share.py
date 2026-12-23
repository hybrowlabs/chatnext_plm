# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
from frappe.model.document import Document


class PLMSupplierShare(Document):
    pass


def permission_query_conditions(user=None):
    """Suppliers see only their own share rows."""
    import frappe

    user = user or frappe.session.user
    roles = frappe.get_roles(user)
    if "PLM Supplier" in roles and not {"PLM Administrator", "PLM Manager", "System Manager"} & set(roles):
        return "`tabPLM Supplier Share`.`user` = %s" % frappe.db.escape(user)
    return ""
