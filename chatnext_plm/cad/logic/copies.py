# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""STEP and PDF copies that come with a check-in, so that a browser can show the file."""

import re

from chatnext_plm.cad.logic.problem import Problem, _

UPLOADED = re.compile(r"/private/files/[^/]+")
HASH = re.compile(r"[0-9a-f]{64}")
# kind -> (field of PLM CAD File, type of the PLM Document, types of CAD file, extensions)
KINDS = {
    "STEP": ("step_document", "CAD Model", ("Part", "Assembly"), (".step", ".stp")),
    "PDF": ("pdf_document", "Drawing", ("Drawing",), (".pdf",)),
}


def clean(name, sent):
    """Return (copies, None) or (None, the first problem)."""
    found = []
    for each in sent if isinstance(sent, list) else [None]:
        kind = each.get("kind") if isinstance(each, dict) else None
        if not isinstance(kind, str) or kind not in KINDS or kind in [copy["kind"] for copy in found]:
            return None, Problem(_("{0} lists its STEP and PDF copies in a wrong way."), name)
        url, sha256 = each.get("file_url"), each.get("sha256")
        if not isinstance(url, str) or not UPLOADED.fullmatch(url) or not url.lower().endswith(KINDS[kind][3]):
            return None, Problem(_("The {0} copy of {1} must be uploaded as a private file first."), kind, name)
        if not isinstance(sha256, str) or not HASH.fullmatch(sha256.lower()):
            return None, Problem(_("The {0} copy of {1} needs its SHA-256."), kind, name)
        found.append({"kind": kind, "file_url": url, "sha256": sha256.lower()})
    return found, None


def problems(name, cad_type, copies):
    return [Problem(_("{0} cannot have a {1} copy."), name, copy["kind"])
            for copy in copies if cad_type not in KINDS[copy["kind"]][2]]


def left_behind(cad, copies):
    """Kinds that PLM has from an earlier version and that did not come with this one."""
    sent = {copy["kind"] for copy in copies}
    return [kind for kind, (field, *_rest) in KINDS.items() if cad.get(field) and kind not in sent]
