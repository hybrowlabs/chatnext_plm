# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Guards for the files behind document versions: usable at check-in, unchanged afterwards,
and earlier ones only for people who may change the document.

PLM Document is not submittable, so Frappe's own protection of attached files
does not apply to it.
"""

import hashlib
import os
import posixpath

import frappe
from frappe import _

from chatnext_plm import permissions
from chatnext_plm import permissions_matrix as pm

CHUNK = 64 * 1024


def _holders(file_url):
    """Documents that record *file_url* as a version."""
    if not file_url:
        return []
    return frappe.get_all("PLM Document Version",
                          filters={"file": file_url, "parenttype": "PLM Document"}, pluck="parent")


def _attached_to_holder(file_doc, holders):
    return file_doc.get("attached_to_doctype") == "PLM Document" and file_doc.get("attached_to_name") in holders


def _refuse():
    frappe.throw(_("This file is a version of a controlled document and cannot be changed or removed."))


def has_permission(doc, ptype=None, user=None):
    """Refuse an earlier version's file without write access to its document, as ``api.cad`` does.

    Uploaders keep their own files, as everywhere in Frappe.
    """
    user = user or frappe.session.user
    document, file_url = doc.get("attached_to_name"), doc.get("file_url")
    if doc.get("attached_to_doctype") != "PLM Document" or not document or doc.get("owner") == user:
        return True
    if file_url == frappe.db.get_value("PLM Document", document, "file"):
        return True
    if not frappe.get_all("PLM Document Version", limit=1, pluck="name", filters={
            "parent": document, "parenttype": "PLM Document", "file": file_url}):
        return True
    return bool(frappe.has_permission("PLM Document", "write", doc=document, user=user))


def query(user=None):
    """SQL condition for the File list: what ``has_permission`` and the record's own rule refuse stays out.

    Frappe filters File rows by DocType only, so a hidden record's file names would be listed.
    """
    user = user or frappe.session.user
    if user in permissions.BYPASS_USERS:
        return ""
    own = "`tabFile`.`owner` = %s" % frappe.db.escape(user)
    conditions = []
    for doctype in (pm.ITEM_REVISION, pm.BOM, pm.DOCUMENT, pm.ECO):
        visible = pm.query_condition(frappe.get_roles(user), doctype, escape=lambda v: frappe.db.escape(v))
        if visible:
            conditions.append(
                "(coalesce(`tabFile`.`attached_to_doctype`, '') != '{0}' or `tabFile`.`is_private` = 0 or {1}"
                " or exists (select 1 from `tab{0}` where `tab{0}`.`name` = `tabFile`.`attached_to_name`"
                " and {2}))".format(doctype, own, visible))
    if not frappe.has_permission("PLM Document", "write", user=user):
        conditions.append(
            "(coalesce(`tabFile`.`attached_to_doctype`, '') != 'PLM Document' or {0}"
            " or not exists (select 1 from `tabPLM Document Version` version"
            " join `tabPLM Document` document on document.`name` = version.`parent`"
            " where version.`parenttype` = 'PLM Document' and version.`parent` = `tabFile`.`attached_to_name`"
            " and version.`file` = `tabFile`.`file_url`"
            " and coalesce(document.`file`, '') != version.`file`))".format(own))
    return " and ".join(conditions)


class VersionFile:
    """Extends File where Frappe asks its own rule only, not the ``has_permission`` hooks."""

    def is_downloadable(self):
        return super().is_downloadable() and has_permission(self, "read")

    def validate_private_file_access(self):
        """A new File on a stored file's address would make the reader an owner of that file."""
        super().validate_private_file_access()
        if not self.get("file_url"):
            return
        # Frappe stores a full address of this site without the site and with one leading slash.
        path = self.get("file_url").removeprefix(frappe.utils.get_url())
        address = posixpath.normpath("/" + path.lstrip("/"))
        filters = {"file_url": address, "is_private": 1}
        if not self.is_new():
            filters["name"] = ["!=", self.get("name")]
        names = frappe.get_all("File", filters=filters, pluck="name")
        if names and not any(frappe.get_doc("File", name).is_downloadable() for name in names):
            frappe.throw(_("You do not have permission to access this file"), frappe.PermissionError)


@frappe.whitelist()
def zip_files(files: str):
    """Frappe's zip download of files, without those ``has_permission`` refuses."""
    from frappe.core.api import file as core

    names = [name for name in frappe.parse_json(files) if isinstance(name, str)]
    core.zip_files(frappe.as_json([name for name in names if has_permission(frappe.get_doc("File", name), "read")]))


def check_usable(document, file_url):
    """Refuse a check-in of a path with no File behind it, or one the caller cannot read.

    Frappe only logs a failed attach, so the version would be recorded without its file.
    """
    if not file_url or file_url.startswith(("http://", "https://")):
        return
    names = frappe.get_all("File", filters={"file_url": file_url}, pluck="name")
    files = [frappe.get_doc("File", name) for name in names]
    # Asking about a File the caller cannot read leaves a permission message, so ask last.
    if (any(f.owner == frappe.session.user or (f.attached_to_doctype == "PLM Document"
                                               and f.attached_to_name == document) for f in files)
            or any(f.has_permission("read") for f in files)):
        return
    frappe.throw(_("Attach a file that you uploaded or can open."))


def fingerprint(file_url):
    """``(sha256, size in bytes)`` of a stored file; ``(None, 0)`` for a link to somewhere else.

    Call ``check_usable`` first: this reads the file without a permission check.
    """
    if not (file_url or "").startswith(("/files/", "/private/files/")):
        return None, 0
    names = frappe.get_all("File", filters={"file_url": file_url}, pluck="name")
    if not names:
        return None, 0
    digest, size = hashlib.sha256(), 0
    for part in _parts(frappe.get_doc("File", names[0])):
        digest.update(part)
        size += len(part)
    return digest.hexdigest(), size


def _parts(file_doc):
    """The stored bytes, in chunks when they are on this server's disk."""
    path = file_doc.get_full_path()
    if os.path.isfile(path):
        with open(path, "rb") as handle:
            while part := handle.read(CHUNK):
                yield part
        return
    # No encodings: by default binary content is decoded as a code page and changed.
    content = file_doc.get_content(encodings=[])
    yield content.encode("utf-8") if isinstance(content, str) else content


def before_validate(doc, method=None):
    # Earlier than validate: Frappe moves the file on disk there when its privacy changes.
    before = doc.get_doc_before_save()
    if not before:
        return
    holders = _holders(before.get("file_url"))
    if not holders:
        return
    changed = any(doc.get(f) != before.get(f) for f in ("file_url", "is_private"))
    moved = _attached_to_holder(before, holders) and any(
        doc.get(f) != before.get(f) for f in ("attached_to_doctype", "attached_to_name"))
    if changed or moved:
        _refuse()


def on_trash(doc, method=None):
    holders = _holders(doc.get("file_url"))
    if not holders:
        return
    # A spare upload of the same content may go; the document's own copy and the last one may not.
    if _attached_to_holder(doc, holders) or not frappe.get_all(
            "File", filters={"file_url": doc.get("file_url"), "name": ["!=", doc.get("name")]}, pluck="name"):
        _refuse()
