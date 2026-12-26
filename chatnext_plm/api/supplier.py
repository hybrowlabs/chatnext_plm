# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Supplier API. Suppliers only ever see Released revisions shared with them.

The supplier role has no read on PLM Document: reading the record would also give its
earlier versions and their files. Only the current file is served, by ``download`` and
``get_preview``.
"""
from datetime import date
from urllib.parse import urlencode

import frappe

from chatnext_plm import extensions
from chatnext_plm.api.guard import (
    now, plain_text, require_names, require_roles, session_user, whole_number)
from chatnext_plm.integration import cad_files, download_log
from chatnext_plm.logic import persona

ROLES = ("PLM Supplier",)


def _shares(user):
    return frappe.get_all(
        "PLM Supplier Share", filters={"user": user},
        fields=["name", "user", "item_revision", "acknowledged", "acknowledged_on", "shared_on"])


def _stored_here(url):
    """Only files stored on this site are offered; anything else could be any link."""
    return (url or "").startswith(("/files/", "/private/files/"))


def _download_path(document):
    if not _stored_here(document.get("file")):
        return None
    query = urlencode({"document": document["name"]})
    return "/api/method/chatnext_plm.api.supplier.download?" + query


def _file_sizes(documents):
    """{file address: size} for the documents whose file is stored on this site."""
    urls = [d["file"] for d in documents if _stored_here(d.get("file"))]
    sizes = {}
    for stored in frappe.get_all("File", filters={"file_url": ["in", urls or [""]]},
                                 fields=["file_url", "file_size"]):
        sizes.setdefault(stored["file_url"], stored.get("file_size"))
    return sizes


def _released_shared(user, shares):
    """(every revision shared with the user, the ones they may see)."""
    revs = frappe.get_all(
        "PLM Item Revision", filters={"name": ["in", [s["item_revision"] for s in shares] or [""]]},
        fields=["name", "part_number", "revision", "title", "state", "released_on"])
    return revs, persona.shared_released(revs, shares, user)


def _documents_by_revision(revisions):
    """{revision: its Released documents that are flagged for outside parties}."""
    links = frappe.get_all(
        "PLM Document Link",
        filters={"parent": ["in", revisions or [""]], "parenttype": "PLM Item Revision"},
        fields=["parent", "document"])
    documents = frappe.get_all(
        "PLM Document",
        filters={"name": ["in", [link["document"] for link in links] or [""]],
                 "state": "Released", "external_visible": 1},
        fields=["name", "title", "file", "version"])
    linked = {}
    for link in links:
        linked.setdefault(link["document"], set()).add(link["parent"])
    found = {revision: [] for revision in revisions}
    for document in documents:
        for revision in linked[document["name"]]:
            found[revision].append(document)
    return found


def _visible_documents(revision):
    return _documents_by_revision([revision])[revision]


def _with_file(revisions):
    """A supplier confirms a file, so a revision without one has nothing to confirm yet."""
    return {revision for revision, documents in _documents_by_revision(revisions).items()
            if any(_download_path(d) for d in documents)}


@frappe.whitelist()
def get_shared_parts():
    require_roles(*ROLES)
    user = session_user()
    shares = _shares(user)
    revs, allowed = _released_shared(user, shares)
    documents = _documents_by_revision([r["name"] for r in allowed])
    sizes = _file_sizes([d for found in documents.values() for d in found])
    today = date.fromisoformat(frappe.utils.nowdate())
    for r in allowed:
        mine = [s for s in shares if s["item_revision"] == r["name"]]
        share = min(mine, key=lambda s: bool(s["acknowledged"]))  # an open one first
        r["share"], r["acknowledged"] = share["name"], share["acknowledged"]
        confirmed = share.get("acknowledged_on") if share["acknowledged"] else None
        r["released"] = persona.short_date(r.get("released_on"), today)
        r["confirmed_on"] = persona.short_date(confirmed, today) or None
        r["shared_on"] = persona.short_date(share.get("shared_on"), today) or None
        r["previous_revision"] = persona.previous_confirmed_revision(r, revs, shares, user)
        r["documents"] = [
            {"document": d["name"], "title": d.get("title") or d["name"], "file": _download_path(d),
             "file_name": d["file"].rsplit("/", 1)[-1] if _stored_here(d.get("file")) else "",
             "info": persona.file_info(d["file"], sizes.get(d["file"]))
             if _stored_here(d.get("file")) else ""}
            for d in documents[r["name"]]]
        r["to_confirm"] = int(not share["acknowledged"] and any(d["file"] for d in r["documents"]))
    return allowed


def _shared_document(document):
    """(document, share) if it is on a revision shared with the caller; else refuse."""
    require_names(document)
    user = session_user()
    shares = _shares(user)
    _revs, allowed = _released_shared(user, shares)
    for revision, documents in _documents_by_revision([r["name"] for r in allowed]).items():
        for d in documents:
            if d["name"] == document and _stored_here(d.get("file")):
                return d, next(s["name"] for s in shares if s["item_revision"] == revision)
    frappe.throw(frappe._("Not permitted"), frappe.PermissionError)


@frappe.whitelist()
def get_preview(document):
    """Display geometry of a shared CAD file, or the address its viewer reads it from."""
    require_roles(*ROLES)
    d, share = _shared_document(document)
    versions = frappe.get_all(
        "PLM Document Version",
        filters={"parent": document, "parenttype": "PLM Document", "version": d.get("version")},
        fields=["version", "file", "checked_in_by"])
    # The version row must be the file that is shared.
    row = next((v for v in versions if v["file"] == d["file"]), None)
    if not row:
        frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
    return cad_files.preview(document, row, _download_path(d), share)


@frappe.whitelist()
def download(document):
    """Send the current file of a document on a revision shared with the caller."""
    require_roles(*ROLES)
    d, share = _shared_document(document)
    stored = frappe.get_all("File", filters={"file_url": d["file"]}, pluck="name")
    if not stored:
        frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
    filename = d["file"].rsplit("/", 1)[-1]
    original = frappe.get_doc("File", stored[0]).get_content(encodings=[])  # bytes as stored
    content = extensions.transform_download(document, filename, original)
    download_log.record(document, d.get("version"), d["file"], len(content),
                        share=share, watermarked=content != original)
    frappe.local.response.filename = filename
    frappe.local.response.filecontent = content
    frappe.local.response.type = "download"


@frappe.whitelist(methods=["POST"])
def acknowledge(share):
    require_roles(*ROLES)
    require_names(share)
    user = session_user()
    row = frappe.db.get_value("PLM Supplier Share", share,
                              ["name", "user", "item_revision", "acknowledged"], as_dict=True)
    # Only what the supplier's page lists can be confirmed.
    if (not row or not persona.can_supplier_acknowledge(row, user)
            or frappe.db.get_value("PLM Item Revision", row["item_revision"], "state") != "Released"):
        frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
    if not _with_file([row["item_revision"]]):
        frappe.throw(frappe._("There is no file to confirm for this revision yet."))
    frappe.db.set_value("PLM Supplier Share", share, {"acknowledged": 1, "acknowledged_on": now()})
    from chatnext_plm.chatnext_plm import notifications

    notifications.tell_sharer(share, user)
    return {"share": share}


@frappe.whitelist()
def supplier_users(doctype, txt, searchfield, start, page_len, filters):
    """Link search for whoever may create a share: enabled users with the supplier role."""
    require_roles("PLM Document Controller")  # with managers, the roles that create shares
    holders = frappe.get_all(
        "Has Role", filters={"role": "PLM Supplier", "parenttype": "User"}, pluck="parent")
    users = frappe.get_all(
        "User", filters={"name": ["in", holders or [""]], "enabled": 1},
        fields=["name", "full_name"], order_by="name")
    wanted = plain_text(txt).lower()
    found = [[u["name"], u.get("full_name")] for u in users
             if wanted in (u["name"] + " " + (u.get("full_name") or "")).lower()]
    start = whole_number(start)
    return found[start:start + whole_number(page_len)]
