# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Copies the mapped properties of a file to its part."""

import frappe
from chatnext_plm.chatnext_plm import part_classes

from chatnext_plm.cad.integration import part_access
from chatnext_plm.cad.logic import properties
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import translated

REVISION = "PLM Item Revision"
FIELDS = ("property_name", "target", "direction", "applies_to")


def mapping():
    settings = frappe.get_single("PLM CAD Settings")
    return [{field: row.get(field) for field in FIELDS} for row in settings.property_map or []]


def part_of(cad, item_revision=None):
    """The part a file stands for: the named one, or the one of its default configuration."""
    return item_revision or next(
        (row.item_revision for row in cad.configurations or [] if row.is_default), None)


def values_of(part):
    return {**part, "class_attributes": frappe.parse_json(part.get("class_attributes") or "{}")}


def copy(cad, entry):
    """Update the part of this file. Return a sentence for each property that does not match."""
    name = part_of(cad, entry["item_revision"])
    if not name or not entry["properties"]:
        return []  # a drawing has no part of its own
    part, rows = frappe.get_doc(REVISION, name, for_update=True), mapping()
    kind, detail = part_access.barrier(part) or (None, None)
    if kind == part_access.HIDDEN:
        return [translated(Problem(_("The properties of {0} are not copied or compared, because you may not "
                                     "see its part."), cad.file_name))]
    sent = entry["properties"]
    values, warnings = properties.to_plm(rows, cad.cad_type, sent)
    values, wrong = _with_attributes(part, values)
    warnings += wrong
    changed = {field: value for field, value in values.items() if _stored(part, field) != value}
    if changed and kind:
        warnings.append(_not_copied(cad.file_name, name, kind, detail))
    elif changed:
        for field, value in changed.items():
            part.set(field, frappe.as_json(value) if field == "class_attributes" else value)
        part.save()
    for title, found, wanted in properties.differing(rows, cad.cad_type, sent, values_of(part.as_dict())):
        warnings.append(Problem(_("{0}: {1} is “{2}” in the file and “{3}” in PLM. Correct the file."),
                                cad.file_name, title, found, wanted))
    return [translated(warning) for warning in warnings]


def _not_copied(file_name, part, kind, detail):
    if kind == part_access.STATE:
        return Problem(_("The properties of {0} are not copied, because part {1} is {2}."),
                       file_name, part, detail)
    if kind == part_access.READ_ONLY:
        return Problem(_("The properties of {0} are not copied, because you may not change part {1}."),
                       file_name, part)
    return Problem(_("The properties of {0} are not copied, because change {2} waits to release part {1} "
                     "as it is."), file_name, part, detail)


def _with_attributes(part, values):
    """Replace the single attribute targets by one value for the whole JSON field."""
    fields = {target: value for target, value in values.items()
              if not target.startswith(properties.ATTRIBUTES)}
    sent = {target.removeprefix(properties.ATTRIBUTES): value for target, value in values.items()
            if target not in fields}
    if not sent:
        return fields, []
    schema = part_classes.schema_of(part.part_class) if part.part_class else []
    typed, warnings = properties.typed(schema, sent)
    if typed:
        fields["class_attributes"] = {**_stored(part, "class_attributes"), **typed}
    return fields, warnings


def _stored(part, field):
    value = part.get(field)
    return frappe.parse_json(value or "{}") if field == "class_attributes" else value
