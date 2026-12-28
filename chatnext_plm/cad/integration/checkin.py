# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Stores one check-in: every file, link and property, or an exception."""

import frappe

from chatnext_plm.cad.integration import bom, checkout, copies, links, part_properties
from chatnext_plm.cad.logic import copies as copy_rules
from chatnext_plm.cad.logic import file_names, locks, manifest
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import refuse

DOCUMENT, FILE, LOCK = "PLM Document", "PLM CAD File", "PLM CAD Checkout"
MB = 1024 * 1024


def commit(data):
    """The caller owns the savepoint and undoes everything when this raises."""
    entries, title = data["files"], frappe._("Cannot check in")
    cads = _readable(entries)
    limit = frappe.get_single("PLM CAD Settings").max_file_mb
    refuse(_file_problems(entries, cads, limit) + links.problems(entries, cads), title)
    documents = _locked(cads[entry["cad_file"]].document for entry in entries)
    refuse(_lock_problems(entries, cads, documents), title)
    versions, boms, warnings = {}, {}, []
    for entry in manifest.leaves_first(entries):
        cad = cads[entry["cad_file"]]
        versions[cad.name] = _store(cad, documents[cad.document], entry, data["comment"])
        warnings += part_properties.copy(cad, entry)
        warnings += copies.store(cad, entry.get("derived", []), versions[cad.name])
        boms[cad.name], found = bom.update(cad, entry, cads)
        warnings += found
    # Links come last, because a part can refer back to the assembly that contains it.
    links.write(entries, cads, versions)
    return {"versions": versions, "boms": {name: value for name, value in boms.items() if value},
            "warnings": warnings + links.outdated(versions)}


def _readable(entries):
    names = {name for entry in entries
             for name in (entry["cad_file"], *(child["cad_file"] for child in entry["children"]))}
    return {name: checkout.readable_file(name) for name in sorted(names)}


def _file_problems(entries, cads, limit):
    found = []
    for entry in entries:
        cad = cads[entry["cad_file"]]
        if cad.is_library:
            found.append(Problem(_("{0} is a library part. It cannot be checked in."), cad.file_name))
            continue
        if file_names.cad_type(entry["file_url"]) != cad.cad_type:
            found.append(Problem(_("The upload for {0} is another kind of file."), cad.file_name))
        found += copy_rules.problems(cad.file_name, cad.cad_type, entry.get("derived", []))
        urls = [entry["file_url"], *(copy["file_url"] for copy in entry.get("derived", []))]
        if any(_size(url) > limit * MB for url in urls):
            found.append(Problem(_("{0} is larger than {1} MB."), cad.file_name, limit))
        parts = [row.item_revision for row in cad.configurations or []]
        if entry["item_revision"] and entry["item_revision"] not in parts:
            found.append(Problem(_("{0} is not a part of {1}."), entry["item_revision"], cad.file_name))
    return found


def _size(file_url):
    return frappe.db.get_value("File", {"file_url": file_url}, "file_size") or 0


def _locked(names):
    """In one fixed order, so that two check-ins with the same files do not block each other."""
    return {name: frappe.get_doc(DOCUMENT, name, for_update=True) for name in sorted(names)}


def _lock_problems(entries, cads, documents):
    found = []
    for entry in entries:
        cad = cads[entry["cad_file"]]
        document = documents[cad.document]
        holder = document.checked_out_by
        problem = locks.check_in_problem({
            "file_name": cad.file_name, "state": document.state, "version": document.version or 0,
            "held_by": holder, "holder": checkout.person(holder),
            "computer": checkout.stored_place(document.name, holder).get("computer"),
        }, frappe.session.user, entry["base_version"])
        found += [problem] if problem else []
    return found


def _store(cad, document, entry, comment):
    place = checkout.stored_place(document.name, document.checked_out_by)
    version = document.check_in(entry["file_url"], comment)
    if document.versions[-1].sha256 != entry["sha256"]:
        refuse([Problem(_("{0} was damaged during upload. Try again."), cad.file_name)],
               frappe._("Cannot check in"))
    if entry["keep_checked_out"]:
        document.check_out()
        if place:  # the check-in ended the old check-out, and its place with it
            checkout.remember(document.name, place)
    return version
