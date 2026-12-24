# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Give versions checked in before the upgrade their SHA-256 and size."""

import frappe

from chatnext_plm.integration import version_files


def execute():
    rows = frappe.get_all("PLM Document Version", filters={"parenttype": "PLM Document"},
                          fields=["name", "file", "sha256"])
    for row in rows:
        if row.sha256:
            continue
        try:
            digest, size = version_files.fingerprint(row.file)
        except Exception:  # one lost file must not stop the upgrade
            frappe.log_error(title="Could not hash document version {0}".format(row.name))
            continue
        if digest:
            frappe.db.set_value("PLM Document Version", row.name,
                                {"sha256": digest, "file_size_bytes": size}, update_modified=False)
