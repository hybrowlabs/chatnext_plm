# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What a check-in would do with each local file. Writes nothing."""

import frappe

from chatnext_plm.cad.integration import part_properties, status
from chatnext_plm.cad.logic import file_names, plan, properties
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import translated

REVISION = "PLM Item Revision"


def files(sent):
    known = status.rows(sent)
    children = _child_problems(sent)
    mapping = part_properties.mapping()
    parts = _parts(known, mapping)
    answer = []
    for entry, row in zip(sent, known, strict=True):
        action, choices, problems = plan.action(entry, row, frappe.session.user)
        problems = _name_problems(entry) or problems + children[entry["file_name"]]
        part = parts.get(_default_part(row))
        answer.append({
            "file_name": entry["file_name"], "cad_file": row.get("cad_file"),
            "action": "refused" if problems else action, "choices": [] if problems else choices,
            "problems": [translated(problem) for problem in problems],
            "properties": _to_write(mapping, row, entry, part) if part else {}})
    return answer


def _name_problems(entry):
    try:
        file_names.clean(entry["file_name"])
    except file_names.FileNameError as e:
        return [Problem("{0}: {1}", entry["file_name"], e.problem)]
    return []


def _child_problems(sent):
    """By parent: the components that are not sent, and that the check-in would refuse."""
    here = {entry["file_name"].lower() for entry in sent}
    wanted = {entry["file_name"]: sorted({child["file_name"] for child in entry.get("children") or []
                                          if child["file_name"].lower() not in here}) for entry in sent}
    names = sorted({name for each in wanted.values() for name in each})
    known = {row["file_name"]: row for row in status.rows([{"file_name": name} for name in names])}
    return {parent: [problem for name in each if (problem := _child_problem(parent, known[name]))]
            for parent, each in wanted.items()}


def _child_problem(parent, child):
    if not child["known"]:
        return Problem(_("{0} uses {1}, which is not in PLM yet. Add it as well."), parent, child["file_name"])
    if not child["readable"]:
        return Problem(_("{0} uses {1}, which you may not see in PLM."), parent, child["file_name"])
    return None


def _parts(known, mapping):
    names = {_default_part(row) for row in known} - {None}
    if not names:
        return {}
    fields = {row["target"].partition(".")[0] for row in mapping} | {"name"}
    parts = frappe.get_list(REVISION, filters={"name": ["in", list(names)]}, fields=sorted(fields), limit=0)
    return {part.name: part_properties.values_of(part) for part in parts}


def _default_part(row):
    return next((each["item_revision"] for each in row.get("configurations") or [] if each["is_default"]), None)


def _to_write(mapping, row, entry, part):
    return {name: wanted for name, _found, wanted in properties.differing(
        mapping, row["cad_type"], entry.get("properties") or {}, part)}
