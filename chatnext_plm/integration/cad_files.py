# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Read checked-in CAD files without widening anyone's file access."""

import json
import os

import frappe
from frappe import _

from chatnext_plm import extensions
from chatnext_plm.api.guard import require_names
from chatnext_plm.integration import download_log, file_response
from chatnext_plm.logic import cad


def size_limit():
    return cad.size_limit(frappe.db.get_single_value("PLM Settings", "cad_max_file_mb"))


def check_size(size):
    limit = size_limit()
    if size > limit:
        raise cad.CadError("The file is larger than the {0} MB limit.".format(limit // (1024 * 1024)))


def version_row(document, version=None):
    """The document and one of its versions. An earlier version is work history and also needs write access."""
    require_names(document)
    doc = frappe.get_doc("PLM Document", document)
    doc.check_permission("read")
    try:
        wanted = int(version) if version else int(doc.version or 0)
    except (TypeError, ValueError):
        frappe.throw(_("The document has no such version."))
    if wanted != int(doc.version or 0):
        doc.check_permission("write")
    row = next((v for v in doc.versions if int(v.version) == wanted), None)
    if not row:
        frappe.throw(_("The document has no such version."))
    return doc, row


def version_file(document, file_url, checked_in_by):
    """The File record of a version's file, within the size limit of the viewer."""
    file_doc = own_file(document, file_url, checked_in_by)
    check_size(file_doc.file_size or 0)
    return file_doc


def own_file(document, file_url, checked_in_by):
    """The File record of a version's file, of any size.

    Check-in accepts any file URL, so the URL alone proves nothing. The file
    must be attached to this document, have been uploaded by the person who
    checked it in, or be readable by the caller.
    """
    names = frappe.get_all("File", filters={"file_url": file_url}, pluck="name")
    files = [frappe.get_doc("File", name) for name in names]

    def ours(file_doc):
        return file_doc.owner == checked_in_by or (
            file_doc.attached_to_doctype == "PLM Document" and file_doc.attached_to_name == document)

    # Asking about a File the caller cannot read leaves a permission message, so ask last.
    file_doc = (next((f for f in files if ours(f)), None)
                or next((f for f in files if f.has_permission("read")), None))
    if not file_doc:
        frappe.throw(_("You are not permitted to read this file."), frappe.PermissionError)
    return file_doc


def stored(file_doc):
    """Size of a File and its content, piece by piece."""
    path = file_doc.get_full_path()
    if not os.path.isfile(path):
        frappe.throw(_("The file is not stored on this server."))
    return os.path.getsize(path), file_response.read(open(path, "rb"))


def read_version_file(document, file_url, checked_in_by):
    """Content of a version's file as bytes."""
    return content_of(version_file(document, file_url, checked_in_by))


def content_of(file_doc):
    # No encodings: by default binary STL is decoded as a code page and corrupted.
    content = file_doc.get_content(encodings=[])
    return content.encode("utf-8") if isinstance(content, str) else content


def preview(document, row, address, share=None):
    """The preview of a version row the caller has been allowed to see.

    ``address`` is where the browser renderers fetch the file from.
    """
    try:
        original = read_version_file(document, row.file, row.checked_in_by)
        # Everything shown comes from the transformed bytes, the parsed geometry included.
        data = extensions.transform_download(document, row.file, original)
        found = cad.parse(row.file, data, extensions.cad_parsers())
    except cad.CadError as e:
        frappe.throw(_(str(e)))
    # The drawing renderer only pans and zooms, so 3D faces stay in the rotating viewer.
    if found["summary"]["format"] == "DXF" and not found["geometry"]["triangles"]:
        found["drawing"] = cad.drawing_text(data)
        # The whole file leaves the server.
        download_log.record(document, row.version, row.file, len(data), share=share,
                            watermarked=data != original)
    if found["summary"]["format"] in ("STL", "STEP", "GLB"):
        found["model"] = address
    return found


def summary_json(document, file_url, checked_in_by):
    """Parsed summary to store on a new version, or None. Never blocks check-in."""
    try:
        extra = extensions.cad_parsers()
        if not cad.format_of(file_url, extra):
            return None
        data = read_version_file(document, file_url, checked_in_by)
        summary = cad.parse(file_url, data, extra)["summary"]
        # Every reader of the document sees all version rows, so names taken from
        # inside the file are left to get_preview, which checks access per version.
        for key in ("parts", "assembly", "source_name"):
            summary.pop(key, None)
        return json.dumps(summary)
    except cad.CadError as e:
        return json.dumps({"error": str(e)})
    except Exception:
        frappe.log_error(title="CAD summary failed")
        return None
