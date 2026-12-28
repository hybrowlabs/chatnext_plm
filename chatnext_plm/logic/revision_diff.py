# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free comparison of two revision records and history ordering."""

import json

from chatnext_plm.logic.part_class import parse_object
from chatnext_plm.logic.revision import revision_key

#: Field and label of what a comparison covers: all that is entered on a part, except what
#: belongs to the one revision (iteration) or only numbers it (revision scheme).
COMPARE_FIELDS = {
    "title": "Title", "description": "Description", "item_group": "Item Group", "stock_uom": "Stock Uom",
    "part_class": "Part Class", "lifecycle_phase": "Lifecycle Phase", "source_type": "Source Type",
    "company": "Company", "mass_kg": "Mass (kg)", "material_spec": "Material Specification",
    "finish": "Finish", "is_template": "Is Template", "variant_of": "Variant Of (template part number)",
    "attributes": "Attributes", "state": "State", "eco": "ECO",
}
#: Fields that hold one JSON object; each name in it is compared on its own.
OBJECT_FIELDS = {"class_attributes": "Class Attributes", "attribute_values": "Attribute Values",
                 "metadata_json": "Metadata"}
#: These differ between any two revisions, so they tell an approver nothing.
LIFECYCLE_FIELDS = ("state", "eco")


def diff_records(old, new):
    """Return [{field, label, old, new}] for each value that differs.

    None and empty string are treated as equal so blank form values do not
    show up as changes. In an object field the label is the name of the value.
    """
    changes = []
    for field, label in COMPARE_FIELDS.items():
        a, b = old.get(field), new.get(field)
        if (a or "") != (b or ""):
            changes.append({"field": field, "label": label, "old": a, "new": b})
    for field, label in OBJECT_FIELDS.items():
        a, b = _values(old.get(field), label), _values(new.get(field), label)
        changes += [{"field": field, "label": name, "old": a.get(name), "new": b.get(name)}
                    for name in dict.fromkeys([*a, *b]) if a.get(name) != b.get(name)]
    return changes


def _values(stored, label):
    """{name: value} of an object field without the blank ones; other content is one value."""
    try:
        found = parse_object(stored)
    except ValueError:
        found = {label: stored}
    return {name: json.dumps(value, sort_keys=True) if isinstance(value, (dict, list)) else value
            for name, value in found.items() if value not in (None, "")}


def describe_changes(old, new):
    """What an approver reads about the part's own fields, a sentence each."""
    return ["Changed Description" if change["field"] == "description" else
            "Changed %s: %s → %s" % (change["label"], _as_text(change["old"]), _as_text(change["new"]))
            for change in diff_records(old, new) if change["field"] not in LIFECYCLE_FIELDS]


def _as_text(value):
    if isinstance(value, float):
        return "%.15g" % value
    return "none" if value in (None, "") else str(value)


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
