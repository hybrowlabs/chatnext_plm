# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""CAD preview for PLM Document versions. Access follows the document."""
import base64

import frappe
from frappe import _

from chatnext_plm import extensions
from chatnext_plm import permissions_matrix as pm
from chatnext_plm.api.guard import require_roles
from chatnext_plm.integration.cad_files import read_version_file
from chatnext_plm.logic import cad


@frappe.whitelist()
def get_preview(document, version=None):
    """Summary and display geometry of a version (default: the current one).

    Flat DXF files also return their source as `drawing`, and STL, STEP and GLB
    files their content as base64 `model`, for the browser renderers.

    Earlier versions are work history, so they also need write access.
    """
    require_roles(*pm.ROLES)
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
    try:
        data = read_version_file(doc.name, row.file, row.checked_in_by)
        # Everything shown comes from the transformed bytes, the parsed geometry included.
        data = extensions.transform_download(doc.name, row.file, data)
        preview = cad.parse(row.file, data, extensions.cad_parsers())
    except cad.CadError as e:
        frappe.throw(_(str(e)))
    # The drawing renderer only pans and zooms, so 3D faces stay in the rotating viewer.
    if preview["summary"]["format"] == "DXF" and not preview["geometry"]["triangles"]:
        preview["drawing"] = cad.drawing_text(data)
    if preview["summary"]["format"] in ("STL", "STEP", "GLB"):
        preview["model"] = base64.b64encode(data).decode("ascii")
    return preview
