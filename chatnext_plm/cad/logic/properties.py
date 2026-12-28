# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Copies mapped properties between a SolidWorks file and its part."""

import re

from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.logic.settings import EVERY_TYPE, TO_CAD, TO_PLM

LONGEST = 140  # the length of a Data field
ATTRIBUTES = "class_attributes."
DECIMALS, HEAVIEST = 9, 1e12  # what a Float column can store
# A comma is not accepted: "12,4" and "1,250" mean different things in different countries.
WEIGHT = re.compile(r"(\d+(?:\.\d+)?(?:e[+-]?\d+)?)\s*([a-z]*)", re.IGNORECASE)
# The add-in sends kilograms. A typed property may name another unit.
KILOGRAMS = {"": 1, "kg": 1, "g": 0.001, "t": 1000, "lb": 0.45359237, "oz": 0.45359237 / 16}

# SolidWorks stores a "Yes or No" property as one of these words.
CHECKS = {"yes": 1, "no": 0, "1": 1, "0": 0}


def to_plm(mapping, cad_type, sent):
    """Return (values by target, warnings). An empty property leaves PLM as it is."""
    values, warnings, sent = {}, [], _by_name(sent)
    for row in _rows(mapping, cad_type, TO_PLM):
        name, target = row["property_name"], row["target"]
        text = sent.get(_key(name), "")
        if not text:
            continue
        value = _kilograms(text) if target == "mass_kg" else text
        if value is None:
            warnings.append(Problem(
                _("{0} is not copied to PLM: {1} is not a clear weight. Write it like 12.4 kg."), name, text))
        elif len(text) > LONGEST:
            warnings.append(Problem(
                _("{0} is not copied to PLM, because it is longer than {1} characters."), name, LONGEST))
        else:
            values[target] = value
    return values, warnings


def typed(schema, sent):
    """Give class attributes the type of their class. Return (values, warnings)."""
    rows, values, warnings = {row["attribute_name"]: row for row in schema}, {}, []
    for name, text in sent.items():
        row = rows.get(name)
        value = _attribute(row, text) if row else None
        if not row:
            warnings.append(Problem(_("{0} is not copied to PLM, because the class of the part "
                                      "does not have it."), name))
        elif value is None:
            warnings.append(Problem(_("{0} is not copied to PLM: {1} does not fit there."), name, text))
        else:
            values[name] = value
    return values, warnings


def to_cad(mapping, cad_type, part):
    """The properties that the file must have, as text."""
    return {row["property_name"]: _text(_value(part, row["target"]))
            for row in _rows(mapping, cad_type, TO_CAD)}


def differing(mapping, cad_type, sent, part):
    """(name, value in the file, value in PLM) for each property the file has wrong."""
    sent = _by_name(sent)
    return [(name, sent.get(_key(name), ""), wanted)
            for name, wanted in to_cad(mapping, cad_type, part).items() if sent.get(_key(name), "") != wanted]


def _rows(mapping, cad_type, direction):
    return [row for row in mapping
            if row["direction"] == direction and row["applies_to"] in (EVERY_TYPE, cad_type)]


def _value(part, target):
    if target.startswith(ATTRIBUTES):
        return (part.get("class_attributes") or {}).get(target.removeprefix(ATTRIBUTES))
    return part.get(target)


def _attribute(row, text):
    kind = row["attribute_type"] or "Data"
    if kind == "Check":
        return CHECKS.get(text.lower())
    if kind == "Int":
        return int(text) if re.fullmatch(r"[+-]?[0-9]{1,18}", text) else None
    if kind == "Float":
        return float(text) if re.fullmatch(r"[+-]?[0-9]{1,18}(\.[0-9]+)?", text) else None
    if kind == "Select":
        options = [line.strip() for line in (row["options"] or "").splitlines()]
        return text if text in options else None
    return text


def _kilograms(text):
    found = WEIGHT.fullmatch(text)
    factor = KILOGRAMS.get(found[2].lower()) if found else None
    # Rounded as it is stored, or the same weight would count as a change next time.
    weight = round(float(found[1]) * factor, DECIMALS) if factor else HEAVIEST
    return weight if weight < HEAVIEST else None


def _by_name(sent):
    return {_key(name): str(value).strip() for name, value in sent.items()}


def _key(name):
    return name.strip().lower()


def _text(value):
    return "" if value is None else str(value).strip()
