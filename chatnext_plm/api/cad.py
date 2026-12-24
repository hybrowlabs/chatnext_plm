# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""CAD preview and download for PLM Document versions. Access follows the document."""
import os
import unicodedata
from urllib.parse import quote, urlencode

import frappe
from frappe import _

from chatnext_plm import extensions
from chatnext_plm import permissions_matrix as pm
from chatnext_plm.api.guard import require_roles
from chatnext_plm.integration import cad_files
from chatnext_plm.logic import cad

CHUNK = 64 * 1024


@frappe.whitelist()
def get_preview(document, version=None):
    """Summary and display geometry of a version (default: the current one).

    Flat DXF files also return their source as `drawing`. For STL, STEP and GLB
    files `model` is the address of `download_model`, for the browser renderers.

    Earlier versions are work history, so they also need write access.
    """
    require_roles(*pm.ROLES)
    doc, row = _version(document, version)
    try:
        data = cad_files.read_version_file(doc.name, row.file, row.checked_in_by)
        # Everything shown comes from the transformed bytes, the parsed geometry included.
        data = extensions.transform_download(doc.name, row.file, data)
        preview = cad.parse(row.file, data, extensions.cad_parsers())
    except cad.CadError as e:
        frappe.throw(_(str(e)))
    # The drawing renderer only pans and zooms, so 3D faces stay in the rotating viewer.
    if preview["summary"]["format"] == "DXF" and not preview["geometry"]["triangles"]:
        preview["drawing"] = cad.drawing_text(data)
        _log(doc, row, len(data))  # the whole file leaves the server
    if preview["summary"]["format"] in ("STL", "STEP", "GLB"):
        preview["model"] = "/api/method/chatnext_plm.api.cad.download_model?" + urlencode(
            {"document": doc.name, "version": int(row.version)})
    return preview


@frappe.whitelist()
def download_model(document, version=None):
    """A version's CAD file as a chunked binary download, recorded in the download log."""
    require_roles(*pm.ROLES)
    from werkzeug.wrappers import Response

    doc, row = _version(document, version)
    if not cad.format_of(row.file, extensions.cad_parsers()):
        frappe.throw(_("This is not a CAD file."))
    size, chunks = _content(doc, row)
    _log(doc, row, size)

    response = Response(chunks, mimetype="application/octet-stream", direct_passthrough=True)
    response.headers["Content-Length"] = str(size)
    response.headers.add("Content-Disposition", "attachment", **_filename(os.path.basename(row.file)))
    response.headers.add("Cache-Control", "private, no-store")
    response.headers.add("X-Content-Type-Options", "nosniff")
    return response


def _content(doc, row):
    """Size and chunks of the file to send. Only a hooked transformer needs it in memory."""
    try:
        if extensions.handlers("plm_document_download_transformers"):
            data = cad_files.read_version_file(doc.name, row.file, row.checked_in_by)
            data = extensions.transform_download(doc.name, row.file, data)
            return len(data), (data[i:i + CHUNK] for i in range(0, len(data), CHUNK))
        path = cad_files.version_file(doc.name, row.file, row.checked_in_by).get_full_path()
        if not os.path.isfile(path):
            frappe.throw(_("The file is not stored on this server."))
        size = os.path.getsize(path)
        cad_files.check_size(size)
    except cad.CadError as e:
        frappe.throw(_(str(e)))
    return size, _read_chunks(open(path, "rb"))


def _read_chunks(handle):
    # Runs after the request has ended, so it must not touch frappe.
    with handle:
        while part := handle.read(CHUNK):
            yield part


def _version(document, version):
    doc = frappe.get_doc("PLM Document", document)
    doc.check_permission("read")
    try:
        wanted = int(version) if version else int(doc.version or 0)
    except ValueError:
        frappe.throw(_("The document has no such version."))
    if wanted != int(doc.version or 0):
        doc.check_permission("write")
    row = next((v for v in doc.versions if int(v.version) == wanted), None)
    if not row:
        frappe.throw(_("The document has no such version."))
    return doc, row


def _filename(name):
    """Content-Disposition parameters. Headers carry Latin-1 at most, so other names
    also go percent-encoded in ``filename*`` (RFC 5987)."""
    if name.isascii():
        return {"filename": name}
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return {"filename": plain, "filename*": "UTF-8''" + quote(name)}


def _log(doc, row, size):
    frappe.get_doc({
        "doctype": "PLM Document Download Log", "document": doc.name, "version": int(row.version),
        "file": row.file, "file_size": size, "user": frappe.session.user,
        "downloaded_on": frappe.utils.now_datetime(),
    }).insert(ignore_permissions=True)
    frappe.local.flags.commit = True  # a GET request is otherwise rolled back
