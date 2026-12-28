# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Collects what PLM knows about a list of local files, in a fixed number of queries."""

import frappe

from chatnext_plm.cad.logic import file_names, status

DOCUMENT, REVISION, FILE = "PLM Document", "PLM Item Revision", "PLM CAD File"


def rows(sent):
    """One row per sent file, in the same order."""
    keys = [_key(entry.get("file_name")) for entry in sent]
    known = _files({key for key in keys if key})
    return [status.row(entry.get("file_name"), entry.get("sha256"), known.get(key), frappe.session.user)
            for entry, key in zip(sent, keys, strict=True)]


def outdated_drawings(names):
    """File names of the drawings, among these CAD files, that are older than their model."""
    drawings = [file for file in _all(FILE, "name", names, ["name", "file_name", "cad_type", "document"])
                if file.cad_type == "Drawing"]
    documents = _by_name(_readable(DOCUMENT, [file.document for file in drawings], ["version"]))
    drawings = [file for file in drawings if file.document in documents]
    old = _outdated(drawings, documents)
    return sorted(file.file_name for file in drawings if file.name in old)


def _key(name):
    """A name PLM would refuse is a name PLM does not know."""
    try:
        return file_names.key(file_names.clean(name))
    except file_names.FileNameError:
        return None


def _files(keys):
    files = _all(FILE, "file_key", keys,
                 ["name", "file_name", "file_key", "cad_type", "is_library", "document"])
    names = [file.document for file in files if file.document]
    # get_list leaves out every document this user may not read.
    documents = _by_name(_readable(DOCUMENT, names, ["title", "state", "version", "checked_out_by",
                                                     "checked_out_on"]))
    versions = _grouped("parent", _all("PLM Document Version", "parent", documents,
                                       ["parent", "version", "sha256"]))
    locks = _grouped("document", _all("PLM CAD Checkout", "document", documents,
                                      ["document", "user", "computer", "folder"]))
    holders = {user.name: user.full_name for user in _all(
        "User", "name", {document.checked_out_by for document in documents.values()} - {None, ""},
        ["name", "full_name"])}
    configurations = _configurations([file.name for file in files])
    old = _outdated([file for file in files if file.cad_type == "Drawing" and file.document in documents],
                    documents)
    found = {}
    for file in files:
        document = documents.get(file.document)
        found[file.file_key] = {
            **file, "document": document, "versions": versions.get(file.document, []),
            "lock": next(iter(locks.get(file.document, [])), None),
            "holder": document and holders.get(document.checked_out_by),
            "configurations": configurations.get(file.name, []), "outdated": file.name in old}
    return found


def _configurations(files):
    lines = _all("PLM CAD Configuration", "parent", files,
                 ["parent", "configuration", "is_default", "item_revision", "item"], order_by="idx")
    parts = _by_name(_readable(REVISION, {line.item_revision for line in lines if line.item_revision},
                               ["part_number", "revision", "state"]))
    found = {}
    for line in lines:
        part = parts.get(line.item_revision) or {}
        found.setdefault(line.parent, []).append({
            "configuration": line.configuration, "is_default": bool(line.is_default), "item": line.item,
            "item_revision": part.get("name"), "part_number": part.get("part_number"),
            "revision": part.get("revision"), "part_state": part.get("state")})
    return found


def _outdated(drawings, documents):
    """Names of the drawings whose model has changed since they were checked in."""
    links = [link for link in _all("PLM CAD Reference", "parent_document",
                                   [drawing.document for drawing in drawings],
                                   ["parent_file", "parent_document", "parent_version", "child_file",
                                    "child_document", "child_version", "kind"])
             if link.kind == "Drawing Model"
             and link.parent_version == documents[link.parent_document].version]
    current = {file.name: file.document for file in _all(
        FILE, "name", {link.child_file for link in links}, ["name", "document"])}
    latest = _all(DOCUMENT, "name", {name for name in current.values() if name}, ["name", "version"])
    contents = {(row.parent, row.version): row.sha256 for row in _all(
        "PLM Document Version", "parent",
        {each.name for each in latest} | {link.child_document for link in links if link.child_document},
        ["parent", "version", "sha256"])}
    models = {each.name: {"document": each.name, "version": each.version or 0,
                          "sha256": contents.get((each.name, each.version))} for each in latest}
    return {link.parent_file for link in links if status.outdated(
        {**link, "sha256": contents.get((link.child_document, link.child_version))},
        models.get(current.get(link.child_file)))}


def _all(doctype, field, values, fields, order_by=None):
    """Every record with one of these values. Only for what the caller may see through a readable document."""
    if not values:
        return []
    return frappe.get_all(doctype, filters={field: ["in", list(values)]}, fields=fields, order_by=order_by)


def _readable(doctype, names, fields):
    if not names:
        return []
    return frappe.get_list(doctype, filters={"name": ["in", list(names)]}, fields=["name", *fields], limit=0)


def _by_name(records):
    return {record.name: record for record in records}


def _grouped(field, records):
    groups = {}
    for record in records:
        groups.setdefault(record.get(field), []).append(record)
    return groups
