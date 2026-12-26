# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What a PLM CAD File must be, whatever wrote it."""

import pytest

from chatnext_plm.cad.logic import cad_files, file_names
from tests.cad.stand_in import Refused, load


def config(name="Default", item_revision="PN-1-A", item=None, is_default=0):
    return {"configuration": name, "item_revision": item_revision, "item": item, "is_default": is_default}


def file(**values):
    return {"file_name": "Base.sldprt", "cad_type": "Part", "document": "DOC-1", "is_library": 0,
            "configurations": [config(is_default=1)], **values}


def faults(**values):
    return [str(problem) for problem in cad_files.problems(file(**values))]


def test_a_complete_file_has_no_problems():
    assert faults() == []
    assert faults(configurations=[]) == []


@pytest.mark.parametrize(
    ("values", "text"),
    [
        ({"cad_type": "Assembly"}, "Base.sldprt has the type Part, not Assembly."),
        ({"file_name": "Base.step"}, "Base.step is not a SolidWorks file."),
        ({"file_name": "Base.exe"}, "Only SolidWorks, STEP and PDF files can be checked in."),
        ({"document": None}, "Base.sldprt needs a PLM Document."),
        ({"configurations": [config(item="ITEM-1")]},
         "Configuration Default must name either a part revision or an Item."),
        ({"configurations": [config(item_revision=None)]},
         "Configuration Default must name either a part revision or an Item."),
        ({"configurations": [config("Long"), config("LONG")]}, "Configuration LONG is listed twice."),
        ({"configurations": [config("A", is_default=1), config("B", is_default=1)]},
         "Only one configuration can be the default."),
    ],
)
def test_each_fault_is_named(values, text):
    assert faults(**values) == [text]


def test_a_library_part_names_items_and_needs_no_document():
    bolt = config(item_revision=None, item="BOLT-M8")
    assert faults(is_library=1, document=None, configurations=[bolt]) == []
    assert faults(is_library=1, configurations=[config()]) == [
        "Library part Base.sldprt must name Items, not part revisions."]


def test_the_record_gets_its_key_and_refuses_faults(monkeypatch):
    _stand_in, module = load(
        monkeypatch, "chatnext_plm.chatnext_plm.doctype.plm_cad_file.plm_cad_file")
    doc = module.PLMCADFile(file(file_name=" BASE.SldPrt"))
    doc.validate()
    assert (doc.file_name, doc.file_key) == ("BASE.SldPrt", file_names.key("base.sldprt"))
    with pytest.raises(Refused, match="needs a PLM Document"):
        module.PLMCADFile(file(document=None)).validate()
