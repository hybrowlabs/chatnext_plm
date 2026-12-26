# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Links between the stored versions of CAD files."""

import frappe

from chatnext_plm.cad.integration import status
from chatnext_plm.cad.logic import manifest
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import translated

DOCUMENT, REFERENCE = "PLM Document", "PLM CAD Reference"


def problems(entries, cads):
    """What is wrong with the links of a check-in, before anything is stored."""
    found = manifest.version_problems(entries, {name for name, cad in cads.items() if cad.is_library})
    sent = {entry["cad_file"] for entry in entries}
    for entry in entries:
        for child in entry["children"]:
            problem = _problem(entry, child, cads[child["cad_file"]], child["cad_file"] in sent)
            found += [problem] if problem else []
    return found


def write(entries, cads, versions):
    """One link per component and configuration, also for one that is not on the bill of materials."""
    for entry in entries:
        parent = cads[entry["cad_file"]]
        uses = {(child["cad_file"], child["configuration"], child["kind"]): child
                for child in entry["children"]}
        for (name, configuration, kind), child in uses.items():
            link = frappe.get_doc({
                "doctype": REFERENCE, "kind": kind, "configuration": configuration,
                "parent_file": parent.name, "parent_document": parent.document,
                "parent_version": versions[parent.name], "child_file": name,
                "child_document": cads[name].document,
                "child_version": versions.get(name) or child["version"] or 0})
            link.insert(ignore_permissions=True)  # no role writes links


def outdated(names):
    """A sentence for each drawing that is now older than its model. Drawings are often left out."""
    drawings = frappe.get_all(REFERENCE, pluck="parent_file", filters={
        "child_file": ["in", list(names)], "kind": "Drawing Model"})
    return [translated(Problem(_("{0} is older than its model. Open it and check it in again."), name))
            for name in status.outdated_drawings({*names, *drawings})]


def _problem(entry, child, cad, is_sent):
    if child["version"] and not is_sent and not cad.is_library:
        latest = frappe.db.get_value(DOCUMENT, cad.document, "version") or 0
        if child["version"] > latest:
            return Problem(_("{0} has no version {1} in PLM."), cad.file_name, child["version"])
    known = {row.configuration.lower() for row in cad.configurations or []}
    if child["kind"] == "Component" and child["configuration"].lower() not in known:
        return Problem(_("{0} uses configuration {1} of {2}, which is not in PLM yet. Add it first."),
                       entry["file_name"], child["configuration"], cad.file_name)
    return None
