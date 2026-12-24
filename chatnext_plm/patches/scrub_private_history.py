# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Remove private values written to the change history before they were withheld."""

import json

import frappe

from chatnext_plm.logic import history


def execute():
    for doctype, private in history.PRIVATE_FIELDS.items():
        for row in frappe.get_all("Version", filters={"ref_doctype": doctype},
                                  fields=["name", "data"]):
            changed = json.loads(row.data or "{}").get("changed") or []
            if any(change[0] in private for change in changed):
                frappe.db.set_value("Version", row.name, "data",
                                    history.without_private_changes(doctype, row.data),
                                    update_modified=False)
