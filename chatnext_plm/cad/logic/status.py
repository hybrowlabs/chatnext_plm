# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What the add-in learns about its local files."""

import hashlib
import json


def row(sent_name, sha256, file, user):
    """One file as this user may see it. `file` is None for a name that PLM does not know."""
    if not file:
        return {"file_name": sent_name, "known": False}
    document = file["document"]
    if not document and not file["is_library"]:
        return {"file_name": sent_name, "known": True, "readable": False}
    versions = sorted(file["versions"], key=lambda version: version["version"])
    sent = (sha256 or "").lower()
    return {
        "file_name": sent_name,
        "known": True,
        "readable": True,
        "cad_file": file["name"],
        "cad_type": file["cad_type"],
        "is_library": bool(file["is_library"]),
        "configurations": file["configurations"],
        "document": document and document["name"],
        "title": document and document["title"],
        "state": document and document["state"],
        "version": document["version"] or 0 if document else 0,
        "sha256": versions[-1]["sha256"] if versions else None,
        "local_version": next(
            (each["version"] for each in reversed(versions) if sent and each["sha256"] == sent), None),
        "lock": _lock(file, user) if document and document["checked_out_by"] else None,
        "outdated": bool(file["outdated"]),
    }


def outdated(link, model):
    """Has the model changed since the drawing was checked in?

    `link` is the stored link of the drawing, with the `sha256` of the model it was made for. `model` is the latest
    document of the model. Version numbers start again when a document is revised, and version 1 is then the same file.
    """
    if not model or not link["child_document"]:
        return False
    if link.get("sha256") and link["sha256"] == model.get("sha256"):
        return False
    if model["document"] != link["child_document"]:
        return model["version"] > 0
    return model["version"] > link["child_version"]


def stamp(rows):
    text = json.dumps(rows, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def answer(rows, known_stamp):
    """No rows when nothing changed since the stamp the add-in has."""
    now = stamp(rows)
    changed = now != known_stamp
    return {"stamp": now, "changed": changed, "files": rows if changed else []}


def _lock(file, user):
    holder = file["document"]["checked_out_by"]
    place = file["lock"] or {}
    if place.get("user") != holder:
        place = {}  # taken in the browser
    return {
        "user": holder,
        "name": file["holder"] or holder,
        "mine": holder == user,
        "since": file["document"]["checked_out_on"],
        "computer": place.get("computer"),
        "folder": place.get("folder"),
    }
