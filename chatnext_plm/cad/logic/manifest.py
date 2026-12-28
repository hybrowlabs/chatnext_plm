# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The form of a check-in: its files, their links, and the order to store them in."""

import re
from graphlib import CycleError, TopologicalSorter

from chatnext_plm.cad.logic import copies
from chatnext_plm.cad.logic.copies import HASH, UPLOADED
from chatnext_plm.cad.logic.problem import Problem, _

SCHEMA = 1
KINDS = ("Component", "Drawing Model", "External")
LONGEST = 140  # the length of a Data field
UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def clean(sent):
    """Return (manifest, problems). The manifest can be used only when there is no problem."""
    files, comment = sent.get("files"), sent.get("comment")
    if type(sent.get("schema")) is not int or sent["schema"] != SCHEMA:
        return None, [Problem(_("This add-in sends a form of check-in that this site does not know."))]
    if not _all_dicts(files) or not files or not isinstance(comment, (str, type(None))):
        return None, [Problem(_("A check-in needs a list of files."))]
    entries, problems, seen = [], [], set()
    for values in files:
        entry, problem = _entry(values)
        if not problem and entry["cad_file"] in seen:
            problem = Problem(_("{0} is listed twice."), entry["file_name"])
        if problem:
            problems.append(problem)
            continue
        seen.add(entry["cad_file"])
        entries.append(entry)
    if not problems:  # one wrong file would make its parents look wrong too
        problems = _loop_problems(entries)
    return {"schema": SCHEMA, "comment": (comment or "").strip(), "files": entries}, problems


def request_problems(request_id):
    if isinstance(request_id, str) and UUID.fullmatch(request_id.lower()):
        return []
    return [Problem(_("A check-in needs a UUID as its request ID."))]


def version_problems(entries, library):
    """Every child needs a version, from this check-in or an earlier one. A library part has none."""
    ready = {entry["cad_file"] for entry in entries} | library
    return [
        Problem(_("{0} uses {1}. Check that file in as well, or name its stored version."),
                entry["file_name"], child["cad_file"])
        for entry in entries for child in entry["children"]
        if child["cad_file"] not in ready and not child["version"] and child["kind"] != "External"]


def leaves_first(entries):
    """Children before parents, because a link stores the version of the child."""
    by_name = {entry["cad_file"]: entry for entry in entries}
    return [by_name[name] for name in _sorter(by_name).static_order()]


def _sorter(by_name):
    # A part made inside an assembly points back at it with an External link. That is no loop.
    return TopologicalSorter({
        name: [child["cad_file"] for child in entry["children"]
               if child["cad_file"] in by_name and child["kind"] != "External"]
        for name, entry in by_name.items()})


def _loop_problems(entries):
    by_name = {entry["cad_file"]: entry for entry in entries}
    try:
        _sorter(by_name).prepare()
    except CycleError as e:
        names = sorted({by_name[name]["file_name"] for name in e.args[1]})
        return [Problem(_("A file cannot contain itself: {0}."), ", ".join(names))]
    return []


def _entry(values):
    """Return (entry, None) or (None, the first problem of this file)."""
    cad_file = values.get("cad_file")
    if not _is_name(cad_file):
        return None, Problem(_("Each file needs its CAD file number."))
    shown = values["file_name"] if _is_name(values.get("file_name")) else cad_file
    sha256 = values.get("sha256")
    sha256 = sha256.lower() if isinstance(sha256, str) else ""
    properties, children = values.get("properties") or {}, values.get("children") or []
    if not _is_count(values.get("base_version"), 0):
        return None, Problem(_("{0} needs the version it is based on."), shown)
    if not isinstance(values.get("file_url"), str) or not UPLOADED.fullmatch(values["file_url"]):
        return None, Problem(_("{0} must be uploaded as a private file first."), shown)
    if not HASH.fullmatch(sha256):
        return None, Problem(_("{0} needs its SHA-256."), shown)
    if not isinstance(values.get("item_revision"), (str, type(None))):
        return None, Problem(_("{0} names its part in a wrong way."), shown)
    if not isinstance(properties, dict) or not all(
            isinstance(value, (str, int, float, type(None))) for value in properties.values()):
        return None, Problem(_("{0} sends its properties in a wrong way."), shown)
    if not _all_dicts(children) or not all(_is_link(child) for child in children):
        return None, Problem(_("{0} lists a component in a wrong way."), shown)
    derived, problem = copies.clean(shown, values.get("derived") or [])
    if problem:
        return None, problem
    return {
        "cad_file": cad_file, "file_name": shown, "base_version": values["base_version"],
        "file_url": values["file_url"], "sha256": sha256,
        "keep_checked_out": bool(values.get("keep_checked_out")),
        "update_bom": bool(values.get("update_bom")),
        "item_revision": values.get("item_revision") or None,
        "properties": {name: "" if value is None else str(value) for name, value in properties.items()},
        "derived": derived,
        "children": [_link(child) for child in children],
    }, None


def _link(child):
    return {"cad_file": child["cad_file"], "configuration": child.get("configuration") or "",
            "qty": child.get("qty", 1), "version": child.get("version"), "kind": child["kind"],
            "excluded": bool(child.get("excluded"))}


def _is_link(child):
    configuration = child.get("configuration")
    return (_is_name(child.get("cad_file")) and child.get("kind") in KINDS
            and _is_count(child.get("qty", 1), 1)
            and (child.get("version") is None or _is_count(child["version"], 1))
            and (configuration is None or isinstance(configuration, str) and len(configuration) <= LONGEST))


def _is_name(value):
    return isinstance(value, str) and 0 < len(value) <= LONGEST


def _is_count(value, lowest):
    return type(value) is int and value >= lowest  # True is an int as well


def _all_dicts(value):
    return isinstance(value, list) and all(isinstance(each, dict) for each in value)
