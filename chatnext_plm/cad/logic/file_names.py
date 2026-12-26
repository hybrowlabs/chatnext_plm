# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Names of the files an engineer may send."""

import hashlib

from chatnext_plm.cad.logic.problem import Problem, _

CAD_TYPES = {".sldprt": "Part", ".sldasm": "Assembly", ".slddrw": "Drawing"}
COPIES = (".step", ".stp", ".pdf")
LONGEST = 140  # the length of a Data field
# Windows forbids these. After a colon it writes to a hidden stream of another file.
FORBIDDEN = set('<>:"|?*')


class FileNameError(ValueError):
    """The name cannot be used. `problem` says why."""

    def __init__(self, text):
        super().__init__(text)
        self.problem = Problem(text)


def clean(sent):
    """Return the name part of what the client sent, or raise FileNameError."""
    name = sent.replace("\\", "/").rsplit("/", 1)[-1].strip() if isinstance(sent, str) else ""
    stem, extension = _split(name)
    if extension not in CAD_TYPES and extension not in COPIES:
        raise FileNameError(_("Only SolidWorks, STEP and PDF files can be checked in."))
    # SolidWorks marks its own lock files with "~$".
    if not stem or stem.startswith("~$") or not name.isprintable() or FORBIDDEN & set(name):
        raise FileNameError(_("This file name cannot be used."))
    if len(name) > LONGEST:
        raise FileNameError(_("The file name is too long."))
    return name


def key(name):
    """SolidWorks finds a reference by file name and ignores case, so PLM does too.

    It is a hash, because the database takes some other names for the same text, such as
    "Träger" and "Trager". Windows keeps those apart.
    """
    return hashlib.sha256(name.lower().encode()).hexdigest()


def cad_type(name):
    """Part, Assembly or Drawing, or None for a STEP or PDF copy."""
    return CAD_TYPES.get(_split(name)[1])


def _split(name):
    stem, dot, extension = name.rpartition(".")
    return stem, (dot + extension).lower()
