# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Rules for PLM CAD Settings and its property map."""

import re

from chatnext_plm.cad.logic.problem import Problem, _

TO_PLM = "CAD to PLM"
TO_CAD = "PLM to CAD"
EVERY_TYPE = "All"

# Part revision fields an engineer may fill from the model.
FROM_CAD = ("title", "material_spec", "finish", "mass_kg")
# PLM decides these. A different value in the file is corrected there, never in PLM.
OWNED_BY_PLM = ("part_number", "revision")
CLASS_ATTRIBUTE = re.compile(r"class_attributes\.\S.*")
VERSION = re.compile(r"\d+\.\d+\.\d+")

DEFAULT_MAP = [
    {"property_name": name, "target": target, "direction": direction, "applies_to": EVERY_TYPE}
    for name, target, direction in (
        ("PartNo", "part_number", TO_CAD),
        ("Revision", "revision", TO_CAD),
        ("Description", "title", TO_PLM),
        ("Material", "material_spec", TO_PLM),
        ("Finish", "finish", TO_PLM),
        ("Weight", "mass_kg", TO_PLM),
    )
]


def problems(settings):
    """Return a Problem for every fault. An empty list means the settings are correct."""
    found = []
    if (settings.get("max_file_mb") or 0) < 1:
        found.append(Problem(_("Largest native file must be at least 1 MB.")))
    if not VERSION.fullmatch(settings.get("lowest_addin_version") or ""):
        found.append(Problem(_("Lowest add-in version must look like 1.0.0.")))
    return found + map_problems(settings.get("property_map") or [])


def map_problems(rows):
    found, earlier = [], []
    for row in rows:
        name, target = (row.get("property_name") or "").strip(), row.get("target") or ""
        if not name:
            found.append(Problem(_("Each mapped property needs a name.")))
            continue
        if target in OWNED_BY_PLM:
            if row.get("direction") != TO_CAD:
                found.append(Problem(
                    _("PLM owns {0}, so {1} can only be copied from PLM to CAD."), target, name))
        elif target not in FROM_CAD and not CLASS_ATTRIBUTE.fullmatch(target):
            found.append(Problem(_("{0}: {1} cannot be mapped."), name, target))
        same_files = [other for other in earlier if _overlap(row, other)]
        if any(other.get("property_name").strip().lower() == name.lower() for other in same_files):
            found.append(Problem(_("{0} is mapped twice for the same files."), name))
        if row.get("direction") == TO_PLM and any(
                other.get("target") == target and other.get("direction") == TO_PLM for other in same_files):
            found.append(Problem(_("{0} is filled from two properties of the same files."), target))
        earlier.append(row)
    return found


def _overlap(row, other):
    types = row.get("applies_to"), other.get("applies_to")
    return EVERY_TYPE in types or types[0] == types[1]
