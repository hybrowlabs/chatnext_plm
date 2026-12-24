# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
from frappe.model.document import Document


class PLMSupplierShare(Document):
    def validate(self):
        """read_only is a form hint only. Acknowledging is done by the supplier API, which
        writes directly, so a save never changes it except to reset it."""
        import frappe.utils

        before = self.get_doc_before_save()
        if before and (before.user, before.item_revision) == (self.user, self.item_revision):
            self.acknowledged, self.acknowledged_on = before.acknowledged, before.acknowledged_on
            self.shared_on = before.shared_on
        else:
            self.acknowledged, self.acknowledged_on = 0, None
            self.shared_on = frappe.utils.today()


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
