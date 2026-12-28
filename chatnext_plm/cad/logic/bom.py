# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Merges the components of a SolidWorks assembly into the lines of a BOM."""

import json

from chatnext_plm.cad.logic.problem import Problem, _

SOURCE = "solidworks"
DECIMALS = 9  # as the database keeps them; 3 * 0.7 is not exactly 2.1


def merge(lines, uses, quantity=1):
    """Return (kept, added, warnings).

    `kept` maps the position of each line that stays to its new values. A line that a person
    added stays as it is. `quantity` is how many assemblies the BOM makes.
    """
    wanted, kept, seen = _wanted(uses, quantity), {}, set()
    for position, line in enumerate(lines):
        key = _key(line)
        # A copy of a SolidWorks line, made in the browser, has the same key. It counts as added by hand.
        if key is None or key in seen:
            kept[position] = {}
        elif key in wanted:
            kept[position] = wanted.pop(key)
        seen.add(key)
    by_hand = {(line.get("component_type"), line.get("component")) for position, line in enumerate(lines)
               if position in kept and not kept[position]}
    used = {(values["component_type"], values["component"])
            for values in [*wanted.values(), *kept.values()] if values}
    warnings = [Problem(_("{0} is on the BOM twice: added by hand, and from SolidWorks."), component)
                for _type, component in sorted(by_hand & used)]
    added = [{**values, "line_metadata_json": json.dumps({"source": SOURCE, "cad_key": key})}
             for key, values in wanted.items()]
    return kept, added, warnings


def differs(lines, kept, added):
    """Whether a merge changes anything. A save that changes nothing would still move the date."""
    return bool(added) or len(kept) < len(lines) or any(
        lines[position].get(field) != value for position, values in kept.items()
        for field, value in values.items())


def _wanted(uses, quantity):
    """One line per file and configuration, with the instances counted."""
    wanted = {}
    for use in uses:
        key = f"{use['cad_file']}|{use['configuration']}"
        line = wanted.setdefault(
            key, {"component_type": use["component_type"], "component": use["component"], "qty": 0})
        line["qty"] = round(line["qty"] + use["qty"] * quantity, DECIMALS)
    return wanted


def _key(line):
    text = line.get("line_metadata_json")
    try:
        stored = json.loads(text) if isinstance(text, str) else text
    except ValueError:
        return None
    if not isinstance(stored, dict) or stored.get("source") != SOURCE:
        return None
    return stored.get("cad_key")
