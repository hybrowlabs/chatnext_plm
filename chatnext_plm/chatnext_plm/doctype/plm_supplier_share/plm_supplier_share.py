# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
from frappe.model.document import Document


class PLMSupplierShare(Document):
    def validate(self):
        """read_only is a form hint only. Acknowledging is done by the supplier API, which
        writes directly, so a save never changes it except to reset it."""
        import frappe
        import frappe.utils

        before = self.get_doc_before_save()
        # Anyone else would see nothing. Checked when the user is set, so an old share
        # of someone who has since lost the role can still be edited.
        if (not before or before.user != self.user) and "PLM Supplier" not in frappe.get_roles(self.user):
            frappe.throw(frappe._("{0} does not have the PLM Supplier role").format(self.user))
        unchanged = before and (before.user, before.item_revision) == (self.user, self.item_revision)
        # The supplier is told now, and nobody would be told at a later release.
        if not unchanged and frappe.db.get_value("PLM Item Revision", self.item_revision, "state") != "Released":
            frappe.throw(frappe._("Only a Released revision can be shared"))
        # One record per supplier and part, or the acknowledgements would disagree.
        if not unchanged and frappe.db.exists("PLM Supplier Share", {
                "user": self.user, "item_revision": self.item_revision, "name": ["!=", self.name]}):
            self._refuse_second_share()
        if unchanged:
            self.acknowledged, self.acknowledged_on = before.acknowledged, before.acknowledged_on
            self.shared_on = before.shared_on
        else:
            self.acknowledged, self.acknowledged_on = 0, None
            self.shared_on = frappe.utils.today()

    def _refuse_second_share(self):
        import frappe

        frappe.throw(frappe._("{0} is already shared with {1}").format(self.item_revision, self.user))

    def show_unique_validation_message(self, e):
        """Two people shared at the same moment, so only the unique key saw the second share."""
        self._refuse_second_share()


def on_doctype_update():
    """validate cannot see a share that another request is saving at the same moment."""
    import frappe

    frappe.db.add_unique("PLM Supplier Share", ["user", "item_revision"])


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
