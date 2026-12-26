# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Removes files that the add-in uploaded and no check-in used."""

import frappe
from frappe.utils import add_to_date, now_datetime

# The add-in starts the name of every upload with this. Nothing else is ever touched.
PREFIX = "chatnext-plm-cad-"
HOURS = 24


def delete_unused():
    """Daily: a check-in that was cancelled or refused leaves its uploads behind."""
    old = frappe.get_all("File", fields=["name", "file_url"], filters={
        "file_name": ["like", PREFIX + "%"], "attached_to_doctype": ["is", "not set"],
        "attached_to_name": ["is", "not set"], "is_private": 1,
        "creation": ["<", add_to_date(now_datetime(), hours=-HOURS)]})
    if not old:
        return
    used = _waiting() | set(frappe.get_all(
        "PLM Document Version", pluck="file", filters={"file": ["in", [file.file_url for file in old]]}))
    for file in old:
        if file.file_url not in used:
            frappe.delete_doc("File", file.name, ignore_permissions=True, delete_permanently=True)


def _waiting():
    """Files of the check-ins that have not run yet."""
    found = set()
    for text in frappe.get_all("PLM CAD Check-in", pluck="manifest", filters={"status": "Queued"}):
        for entry in frappe.parse_json(text or "{}").get("files", []):
            found |= {entry["file_url"], *(copy["file_url"] for copy in entry.get("derived", []))}
    return found
