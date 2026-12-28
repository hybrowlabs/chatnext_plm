# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What a CAD file record must be."""

from chatnext_plm.cad.logic import file_names
from chatnext_plm.cad.logic.problem import Problem, _


def problems(file):
    """Return a Problem for every fault of one PLM CAD File. An empty list means it is correct."""
    try:
        name = file_names.clean(file.get("file_name"))
    except file_names.FileNameError as e:
        return [e.problem]
    found = []
    real_type = file_names.cad_type(name)
    if not real_type:
        found.append(Problem(_("{0} is not a SolidWorks file."), name))
    elif real_type != file.get("cad_type"):
        found.append(Problem(_("{0} has the type {1}, not {2}."), name, real_type, file.get("cad_type")))
    if not file.get("document") and not file.get("is_library"):
        found.append(Problem(_("{0} needs a PLM Document."), name))
    return found + _configuration_problems(name, file)


def _configuration_problems(name, file):
    found, seen, defaults = [], set(), 0
    rows = file.get("configurations") or []
    for row in rows:
        configuration = row.get("configuration") or ""
        if bool(row.get("item_revision")) == bool(row.get("item")):
            found.append(Problem(
                _("Configuration {0} must name either a part revision or an Item."), configuration))
        if configuration.lower() in seen:
            found.append(Problem(_("Configuration {0} is listed twice."), configuration))
        seen.add(configuration.lower())
        defaults += bool(row.get("is_default"))
    if defaults > 1:
        found.append(Problem(_("Only one configuration can be the default.")))
    if file.get("is_library") and any(row.get("item_revision") for row in rows):
        found.append(Problem(_("Library part {0} must name Items, not part revisions."), name))
    return found
