# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Lists an assembly or drawing together with every stored file it needs."""

import frappe

from chatnext_plm.cad.integration import history
from chatnext_plm.cad.logic import structure as rules
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import refuse, translated

DOCUMENT, FILE, REFERENCE = "PLM Document", "PLM CAD File", "PLM CAD Reference"
LATEST, AS_SAVED = "latest", "as_saved"
# Not External: opening one part would otherwise fetch the whole assembly it was made in.
KINDS = ("Component", "Drawing Model")
USES_OTHERS = ("Assembly", "Drawing")


def answer(cad, mode, document=None, version=None):
    title = frappe._("Cannot open")
    if mode not in (LATEST, AS_SAVED):
        refuse([Problem(_("Choose latest or as_saved."))], title)
    if cad.is_library:
        refuse([Problem(_("{0} is a library part. PLM does not store it."), cad.file_name)], title)
    if mode == LATEST:
        document = version = None
    doc, row = history.version_row(cad, document, version)
    top = {"file": cad.name, "file_name": cad.file_name, "cad_type": cad.cad_type, "is_library": False,
           "document": doc.name, "state": doc.state, "version": int(row.version), "sha256": row.sha256,
           "file_size": row.file_size_bytes, "saved_on": row.checked_in_on}
    level = _Level(mode)
    found, twice = rules.follow(top, level.below)
    return {"files": [_row(node) for node in found], "warnings": level.warnings(found, twice)}


class _Level:
    """Reads the files that one level of the structure uses, in a fixed number of queries."""

    def __init__(self, mode):
        self.mode, self.hidden, self.empty, self.known, self.linked = mode, set(), set(), {}, set()

    def below(self, nodes):
        new = [node for node in nodes if _key(node) not in self.known]
        self.known.update({_key(node): [] for node in new})
        links = _links(new)
        self.linked.update((link.parent_document, link.parent_version) for link in links)
        files = {file.name: file for file in _all(
            FILE, {link.child_file for link in links}, ["name", "file_name", "cad_type", "is_library", "document"])}
        documents = self._documents(links, files)
        rows = _version_rows({_wanted(self.mode, link, files, documents) for link in links})
        for link in links:
            node = self._node(link, files.get(link.child_file), documents, rows)
            if node:
                self.known[link.parent_document, link.parent_version].append(node)
        return [child for node in nodes for child in self.known[_key(node)]]

    def warnings(self, found, twice):
        names = {node["file"]: node["file_name"] for node in found}
        problems = [Problem(_("{0} has not been checked in yet, so it is left out."), name)
                    for name in sorted(self.empty)]
        problems += [Problem(_("{0} is used in two versions. SolidWorks opens one of them, so only the newer one "
                               "is listed."), names[file]) for file in sorted(twice)]
        # A check-in from the browser stores no links.
        problems += [Problem(_("PLM has no list of the files that version {0} of {1} uses. If it uses any, check it "
                               "in from SolidWorks."), node["version"], node["file_name"])
                     for node in found if node["cad_type"] in USES_OTHERS and not node["is_library"]
                     and _key(node) not in self.linked]
        if self.hidden:
            problems.append(Problem(_("{0} files are left out, because you may not read them."), len(self.hidden)))
        return [translated(problem) for problem in problems]

    def _documents(self, links, files):
        names = {link.child_document if self.mode == AS_SAVED else files[link.child_file].document
                 for link in links if link.child_file in files} - {None, ""}
        if not names:
            return {}
        # get_list leaves out every document this user may not read.
        return {doc.name: doc for doc in frappe.get_list(
            DOCUMENT, filters={"name": ["in", list(names)]}, fields=["name", "version", "state"], limit=0)}

    def _node(self, link, file, documents, rows):
        if file and file.is_library:
            return {"file": file.name, "file_name": file.file_name, "cad_type": file.cad_type, "is_library": True,
                    "document": None, "state": None, "version": 0, "sha256": None, "file_size": None,
                    "saved_on": None}
        document, version = _wanted(self.mode, link, {file.name: file} if file else {}, documents)
        if not file or document not in documents:
            self.hidden.add(link.child_file)
            return None
        row = rows.get((document, version))
        if not row:
            self.empty.add(file.file_name)
            return None
        return {"file": file.name, "file_name": file.file_name, "cad_type": file.cad_type, "is_library": False,
                "document": document, "state": documents[document].state, "version": version,
                "sha256": row.sha256, "file_size": row.file_size_bytes, "saved_on": row.checked_in_on}


def _wanted(mode, link, files, documents):
    """(document, version) of the file that a link leads to."""
    if mode == AS_SAVED:
        return link.child_document, link.child_version
    file = files.get(link.child_file)
    document = file and file.document
    return document, int(documents[document].version or 0) if document in documents else 0


def _links(nodes):
    wanted = {_key(node) for node in nodes if node["document"]}
    if not wanted:
        return []
    links = frappe.get_all(REFERENCE, filters={
        "parent_document": ["in", sorted({document for document, _version in wanted})],
        "parent_version": ["in", sorted({version for _document, version in wanted})],
        "kind": ["in", list(KINDS)],
    }, fields=["parent_document", "parent_version", "child_file", "child_document", "child_version"],
        order_by="creation, name")
    return [link for link in links if (link.parent_document, link.parent_version) in wanted]


def _version_rows(wanted):
    rows = _all("PLM Document Version", {document for document, _version in wanted if document},
                ["parent", "version", "sha256", "file_size_bytes", "checked_in_on"], field="parent")
    return {(row.parent, row.version): row for row in rows if (row.parent, row.version) in wanted}


def _all(doctype, values, fields, field="name"):
    """Every record with one of these values. Only for what the caller may see through a readable document."""
    if not values:
        return []
    return frappe.get_all(doctype, filters={field: ["in", list(values)]}, fields=fields)


def _key(node):
    return node["document"], node["version"]


def _row(node):
    return {"cad_file": node["file"], **{field: node[field] for field in (
        "file_name", "cad_type", "is_library", "document", "state", "version", "sha256", "file_size")}}
