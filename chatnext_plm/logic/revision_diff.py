# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free comparison of two revision records and history ordering."""

from chatnext_plm.logic.revision import revision_key

COMPARE_FIELDS = (
    "title", "description", "item_group", "stock_uom", "state", "eco",
)


def diff_records(old, new, fields=COMPARE_FIELDS):
    """Return [{field, old, new}] for each field whose value differs.

    None and empty string are treated as equal so blank form values do not
    show up as changes.
    """
    changes = []
    for field in fields:
        a, b = old.get(field), new.get(field)
        if (a or "") != (b or ""):
            changes.append({"field": field, "old": a, "new": b})
    return changes


def diff_document_links(old_rows, new_rows):
    """Compare two lists of {document, usage} link rows.

    Returns {added, removed, changed}; ``changed`` lists documents whose usage
    changed.
    """
    old = {r["document"]: r.get("usage") for r in old_rows or []}
    new = {r["document"]: r.get("usage") for r in new_rows or []}
    return {
        "added": sorted(set(new) - set(old)),
        "removed": sorted(set(old) - set(new)),
        "changed": [
            {"document": d, "old": old[d], "new": new[d]}
            for d in sorted(set(old) & set(new)) if old[d] != new[d]
        ],
    }


def order_history(rows):
    """Sort revision rows (dicts with ``revision``) newest first."""
    return sorted(rows, key=lambda r: revision_key(r["revision"]), reverse=True)


def can_start_new_revision(source_state, sibling_states):
    """New revisions are made from a Released revision, one open draft at a time."""
    if source_state != "Released":
        return False, "A new revision can only be created from a Released revision."
    if any(s in ("Draft", "In Review") for s in sibling_states):
        return False, "This part already has a revision in Draft or In Review."
    return True, ""
