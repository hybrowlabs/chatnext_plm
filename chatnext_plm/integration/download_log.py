# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Record each controlled file that leaves the server."""

import frappe


def record(document, version, file, size, share=None, watermarked=False):
    """``watermarked``: a download transformer changed the bytes that were sent."""
    frappe.get_doc({
        "doctype": "PLM Document Download Log", "document": document, "version": int(version or 0),
        "file": file, "file_size": size, "user": frappe.session.user,
        "downloaded_on": frappe.utils.now_datetime(), "share": share,
        "ip_address": getattr(frappe.local, "request_ip", None), "watermarked": int(watermarked),
    }).insert(ignore_permissions=True)
    frappe.local.flags.commit = True  # a GET request is otherwise rolled back
