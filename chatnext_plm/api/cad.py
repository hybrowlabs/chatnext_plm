# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""CAD preview and download for PLM Document versions. Access follows the document."""
import os
from urllib.parse import urlencode

import frappe
from frappe import _

from chatnext_plm import extensions
from chatnext_plm import permissions_matrix as pm
from chatnext_plm.api.guard import require_roles
from chatnext_plm.integration import cad_files, download_log, file_response
from chatnext_plm.logic import cad


@frappe.whitelist()
def get_preview(document, version=None):
    """Summary and display geometry of a version (default: the current one).

    Flat DXF files also return their source as `drawing`. For STL, STEP and GLB
    files `model` is the address of `download_model`, for the browser renderers.

    Earlier versions are work history, so they also need write access.
    """
    require_roles(*pm.ROLES)
    doc, row = cad_files.version_row(document, version)
    address = "/api/method/chatnext_plm.api.cad.download_model?" + urlencode(
        {"document": doc.name, "version": int(row.version)})
    return cad_files.preview(doc.name, row, address)


@frappe.whitelist()
def download_model(document, version=None):
    """A version's CAD file as a chunked binary download, recorded in the download log."""
    require_roles(*pm.ROLES)
    doc, row = cad_files.version_row(document, version)
    if not cad.format_of(row.file, extensions.cad_parsers()):
        frappe.throw(_("This is not a CAD file."))
    size, chunks, watermarked = _content(doc, row)
    download_log.record(doc.name, row.version, row.file, size, watermarked=watermarked)
    return file_response.attachment(os.path.basename(row.file), size, chunks)


def _content(doc, row):
    """Size, chunks and whether a transformer changed the file to send. Only a hooked transformer needs it in memory."""
    try:
        if extensions.handlers("plm_document_download_transformers"):
            data = cad_files.read_version_file(doc.name, row.file, row.checked_in_by)
            sent = extensions.transform_download(doc.name, row.file, data)
            return len(sent), file_response.pieces(sent), sent != data
        size, chunks = cad_files.stored(cad_files.version_file(doc.name, row.file, row.checked_in_by))
        cad_files.check_size(size)
    except cad.CadError as e:
        frappe.throw(_(str(e)))
    return size, chunks, False
