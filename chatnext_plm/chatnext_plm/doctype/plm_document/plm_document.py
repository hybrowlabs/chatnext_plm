# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from chatnext_plm.chatnext_plm.notifications import tell_document_replaced, tell_holder
from chatnext_plm.integration import cad_files, item_files, version_files
from chatnext_plm.logic import document_control as dc
from chatnext_plm.logic.revision import changed_fields

MANAGER_ROLES = {"PLM Manager", "PLM Administrator", "System Manager"}
RELEASE_ROLES = {"PLM Manager", "PLM Document Controller", "PLM Administrator", "System Manager"}
LOCK_ROLES = MANAGER_ROLES | {"PLM Document Controller"}  # may end another's check-out
# Fields only the lifecycle methods below may change.
PROTECTED = ("state", "checked_out_by", "checked_out_on", "version", "file", "supersedes")
VERSION_FIELDS = ("version", "file", "checked_in_by", "comment", "cad_summary",
                  "sha256", "file_size_bytes")


def _is_manager(user=None):
    return bool(MANAGER_ROLES & set(frappe.get_roles(user)))


def _version_rows(doc):
    return [tuple(row.get(f) or None for f in VERSION_FIELDS) for row in doc.get("versions") or []]


class PLMDocument(Document):
    def validate(self):
        if self.name and not self.doc_number:
            self.doc_number = self.name
        if self.is_new():
            # New documents always start as unlocked Drafts without versions.
            self.state = "Draft"
            self.checked_out_by = None
            self.checked_out_on = None
            self.version = 0
            self.file = None
            self.versions = []
            if not self.flags.plm_internal:
                self.supersedes = None  # only Revise links a successor
            return
        self._guard_changes()

    def _guard_changes(self):
        before = self.get_doc_before_save()
        if not before or self.flags.plm_internal:
            return
        for field in changed_fields(before, self, PROTECTED):
            frappe.throw(_("{0} can only be changed through document control actions.").format(
                self.meta.get_label(field)))
        if _version_rows(before) != _version_rows(self):
            frappe.throw(_("Versions can only be changed by checking in."))
        if before.state == "Draft":
            return
        for field in ("doc_number", "title", "doc_type", "description"):
            if (before.get(field) or None) != (self.get(field) or None):
                frappe.throw(_("A {0} document is read-only.").format(before.state))
        # Suppliers see Released documents, so exposing one is a release decision.
        if bool(before.external_visible) != bool(self.external_visible) and not (
                RELEASE_ROLES & set(frappe.get_roles())):
            frappe.throw(_("Only a PLM Document Controller or PLM Manager can change who sees "
                           "a {0} document.").format(before.state), frappe.PermissionError)

    def on_trash(self):
        if self.state != "Draft" or self.versions:
            frappe.throw(_("Only Draft documents without versions can be deleted; make it Obsolete instead."))

    # ---- lifecycle actions (called from the form or whitelisted API) ----
    def _load_stored(self):
        """Read the record again, locked, before an action looks at it.

        A form call builds ``self`` from what the browser sent, and the actions skip
        ``_guard_changes``, so anything altered there would be stored.
        """
        self.flags.for_update = True
        self.reload()
        self.flags.for_update = False
        # reload keeps keys that are not columns; this one would turn the save into an insert.
        self.__dict__.pop("__islocal", None)

    def _save_internal(self):
        self.flags.plm_internal = True
        self.save()

    @frappe.whitelist(methods=["POST"])
    def check_out(self):
        self._load_stored()
        self.check_permission("write")
        try:
            self.checked_out_by = dc.check_out(self.state, self.checked_out_by, frappe.session.user)
        except dc.DocumentControlError as e:
            frappe.throw(_(str(e)))
        self.checked_out_on = now_datetime()
        self._save_internal()
        return self.checked_out_by

    @frappe.whitelist(methods=["POST"])
    def check_in(self, file_url=None, comment=None):
        self._load_stored()
        self.check_permission("write")
        now = now_datetime()
        try:
            row, holder = dc.check_in(
                self.state, self.checked_out_by, frappe.session.user,
                [{"version": v.version} for v in self.versions],
                file_url, comment, now, is_manager=_is_manager())
        except dc.DocumentControlError as e:
            frappe.throw(_(str(e)))
        previous = self.checked_out_by
        version_files.check_usable(self.name, file_url)
        row["sha256"], row["file_size_bytes"] = version_files.fingerprint(file_url)
        row["cad_summary"] = cad_files.summary_json(self.name, file_url, row["checked_in_by"])
        self.append("versions", row)
        self.version = row["version"]
        self.file = row["file"]
        self.checked_out_by = holder or None
        self.checked_out_on = None
        self._save_internal()
        tell_holder(self.name, self.get("title"), previous)
        return row["version"]

    @frappe.whitelist(methods=["POST"])
    def undo_check_out(self):
        self._load_stored()
        self.check_permission("write")
        previous = self.checked_out_by
        try:
            dc.undo_check_out(previous, frappe.session.user,
                              bool(LOCK_ROLES & set(frappe.get_roles())))
        except dc.DocumentControlError as e:
            frappe.throw(_(str(e)))
        self.checked_out_by = None
        self.checked_out_on = None
        self._save_internal()
        tell_holder(self.name, self.get("title"), previous)

    @frappe.whitelist(methods=["POST"])
    def release(self):
        self._load_stored()
        self.check_permission("write")
        if not (RELEASE_ROLES & set(frappe.get_roles())):
            frappe.throw(_("Only a PLM Document Controller or PLM Manager can release documents."), frappe.PermissionError)
        try:
            dc.validate_release(self.state, self.checked_out_by,
                                [{"version": v.version} for v in self.versions])
        except dc.DocumentControlError as e:
            frappe.throw(_(str(e)))
        self.state = "Released"
        self._save_internal()
        item_files.queue_for_document(self.name)
        if self.get("supersedes"):
            frappe.get_doc("PLM Document", self.supersedes).add_comment(
                "Info", _("Superseded by {0}, now Released.").format(self.name))
            tell_document_replaced(self.name)

    @frappe.whitelist(methods=["POST"])
    def revise(self):
        """Start a Draft successor of a Released document and return its name."""
        self._load_stored()  # its lock also holds off a second Revise
        self.check_permission("write")
        frappe.has_permission("PLM Document", "create", throw=True)
        if self.state != "Released":
            frappe.throw(_("Only Released documents can be revised."))
        successor = frappe.db.get_value(
            "PLM Document", {"supersedes": self.name, "state": ["!=", "Obsolete"]}, "name",
            for_update=True)
        if successor:
            frappe.throw(_("{0} already revises this document.").format(successor))
        doc = frappe.new_doc("PLM Document")
        doc.update({field: self.get(field) for field in ("title", "doc_type", "description")})
        doc.supersedes = self.name
        doc.flags.plm_internal = True
        doc.insert()
        return doc.name

    @frappe.whitelist(methods=["POST"])
    def make_obsolete(self):
        self._load_stored()
        self.check_permission("write")
        if not (RELEASE_ROLES & set(frappe.get_roles())):
            frappe.throw(_("Only a PLM Document Controller or PLM Manager can obsolete documents."), frappe.PermissionError)
        try:
            dc.validate_obsolete(self.state, self.checked_out_by)
        except dc.DocumentControlError as e:
            frappe.throw(_(str(e)))
        self.state = "Obsolete"
        self._save_internal()
        item_files.queue_for_document(self.name)
