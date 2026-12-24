# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Attribute schema of a part class and the values a part gives for it (framework-free)."""

import json

TYPES = ("Data", "Int", "Float", "Check", "Select")


def inherited_schema(chain):
    """One row per attribute name. ``chain`` lists each class's rows, root class first;
    a row of a child class replaces the inherited row of the same name."""
    schema = {}
    for rows in chain:
        for row in rows:
            schema[row["attribute_name"]] = row
    return list(schema.values())


def options_of(row):
    return [line.strip() for line in (row.get("options") or "").splitlines() if line.strip()]


def parse_object(value):
    """A JSON object from a JSON field; blank is empty."""
    if not value:
        return {}
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, dict):
        raise ValueError("not a JSON object")
    return value


def schema_errors(rows):
    """What is wrong with the attribute rows of one class."""
    errors, seen = [], set()
    for row in rows:
        name = (row.get("attribute_name") or "").strip()
        if name in seen:
            errors.append(("Attribute {0} is listed twice", name))
        seen.add(name)
        if row.get("attribute_type") == "Select" and not options_of(row):
            errors.append(("Attribute {0} needs options", name))
    return errors


def value_errors(schema, values):
    """Values that are not in the schema or are of the wrong type."""
    known = {row["attribute_name"]: row for row in schema}
    errors = []
    for name, value in values.items():
        row = known.get(name)
        if not row:
            errors.append(("{0} is not an attribute of the part class", name))
        elif not _blank(value) and not _fits(row, value):
            errors.append(("{0}: the value does not match the attribute type", name))
    return errors


def missing_required(schema, values):
    return [row["attribute_name"] for row in schema
            if row.get("reqd") and _blank(values.get(row["attribute_name"]))]


def _blank(value):
    return value is None or value == ""


def _fits(row, value):
    kind = row.get("attribute_type") or "Data"
    if kind == "Check":
        return value in (0, 1)
    if kind == "Int":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "Float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "Select":
        return value in options_of(row)
    return isinstance(value, str)
