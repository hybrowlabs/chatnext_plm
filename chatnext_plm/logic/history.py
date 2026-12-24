# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Keeps restricted values out of the change history (framework-free).

Frappe returns a record's Version rows to anyone who can read the record,
without applying field permission levels.
"""

import json

#: doctype -> fields whose old and new values are never written to Version.
PRIVATE_FIELDS = {"PLM ECO": ("impact_summary", "impact_json")}


def without_private_changes(doctype, data):
    """Return a Version's ``data`` JSON without changes of private fields."""
    private = PRIVATE_FIELDS.get(doctype)
    if not private or not data:
        return data
    parsed = json.loads(data)
    parsed["changed"] = [c for c in parsed.get("changed") or [] if c[0] not in private]
    return json.dumps(parsed)
