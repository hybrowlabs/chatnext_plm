# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Conversion between stored Item Revision field values and logic-layer values."""

import json


def parse_attributes(text):
    """Small Text (one attribute per line) -> list of unique-order-kept names."""
    out = []
    for line in (text or "").splitlines():
        name = line.strip()
        if name:
            out.append(name)
    return out


def parse_attribute_values(value):
    """JSON field value (dict or JSON string) -> {attribute: value}."""
    if not value:
        return {}
    if isinstance(value, dict):
        return dict(value)
    data = json.loads(value)
    if not isinstance(data, dict):
        raise ValueError("attribute values must be a JSON object")
    return data


def variant_view(rev):
    """Dict view of a revision record (mapping or doc) for ``logic.variants``."""
    get = rev.get
    return {
        "name": get("name"),
        "part_number": get("part_number"),
        "state": get("state"),
        "is_template": bool(get("is_template")),
        "variant_of": get("variant_of") or None,
        "attributes": parse_attributes(get("attributes")),
        "attribute_values": parse_attribute_values(get("attribute_values")),
    }
