# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Read checked-in CAD files without widening anyone's file access."""

import json

import frappe
from frappe import _

from chatnext_plm import extensions
from chatnext_plm.logic import cad


def read_version_file(document, file_url, checked_in_by):
    """Content of a version's file as bytes.

    Check-in accepts any file URL, so the URL alone proves nothing. The file
    must be attached to this document, have been uploaded by the person who
    checked it in, or be readable by the caller.
    """
    names = frappe.get_all("File", filters={"file_url": file_url}, pluck="name")
    for name in names:
        file_doc = frappe.get_doc("File", name)
        attached = (file_doc.attached_to_doctype == "PLM Document"
                    and file_doc.attached_to_name == document)
        if attached or file_doc.owner == checked_in_by or file_doc.has_permission("read"):
            if (file_doc.file_size or 0) > cad.MAX_BYTES:
                raise cad.CadError("The file is too large to parse.")
            # No encodings: by default binary STL is decoded as a code page and corrupted.
            content = file_doc.get_content(encodings=[])
            return content.encode("utf-8") if isinstance(content, str) else content
    frappe.throw(_("You are not permitted to read this file."), frappe.PermissionError)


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
