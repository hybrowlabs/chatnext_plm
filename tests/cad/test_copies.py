# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""STEP and PDF copies, and uploads that nothing used."""

import json

import pytest

from chatnext_plm.cad.logic import copies
from tests.cad.site import ASHA, open_site
from tests.cad.test_checkin import OTHER_ID, World
from tests.cad.test_connector import DOCUMENT, FILE

HASH = "a" * 64


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch)


def step(world, content="step", name="Plate.step", kind="STEP", **changed):
    return {"kind": kind, **world.site.upload(content, name), **changed}


def copy_of(world, cad, field="step_document"):
    return world.site.table(DOCUMENT).get(world.site.table(FILE)[cad["cad_file"]][field])


def test_a_step_copy_becomes_a_document_of_the_part(world):
    done = world.store(world.file(world.plate, derived=[step(world)]))
    assert (done["error"], done["warnings"]) == (None, [])
    copy = copy_of(world, world.plate)
    assert (copy.title, copy.doc_type, copy.version, copy.checked_out_by) == ("Plate (STEP)", "CAD Model", 1, None)
    assert copy.versions[0].comment == "From version 1 of Plate.sldprt"
    assert (copy.name, "Reference") in [(row.document, row.usage) for row in world.revision(world.plate).documents]


def test_a_pdf_copy_of_a_drawing_is_linked_to_the_parts_it_shows(world):
    done = world.store(world.file(world.plate), world.file(world.drawing, derived=[
        step(world, "pdf", "Plate.pdf", "PDF")]))
    assert done["error"] is None
    copy = copy_of(world, world.drawing, "pdf_document")
    assert (copy.title, copy.doc_type) == ("Plate (PDF)", "Drawing")
    assert copy.name in [row.document for row in world.revision(world.plate).documents]


def test_a_later_copy_is_the_next_version_of_the_same_document(world):
    world.store(world.file(world.plate, derived=[step(world)], keep_checked_out=True))
    first = copy_of(world, world.plate)
    world.store(world.file(world.plate, "two", 1, derived=[step(world, "step two")]), request_id=OTHER_ID)
    second = copy_of(world, world.plate)
    assert (second.name, second.version, second.versions[-1].comment) == (
        first.name, 2, "From version 2 of Plate.sldprt")
    assert len([row for row in world.revision(world.plate).documents if row.document == first.name]) == 1


def test_a_released_copy_is_revised_and_the_draft_part_links_to_it(world):
    world.store(world.file(world.plate, derived=[step(world)], keep_checked_out=True))
    first = copy_of(world, world.plate)
    world.site.frappe.get_doc(DOCUMENT, first.name).release()
    world.store(world.file(world.plate, "two", 1, derived=[step(world, "step two")]), request_id=OTHER_ID)
    second = copy_of(world, world.plate)
    assert (second.supersedes, second.version) == (first.name, 1)
    documents = [row.document for row in world.revision(world.plate).documents]
    assert second.name in documents and first.name not in documents


@pytest.mark.parametrize("blocked, reason", [("change", "ECO-7"), ("read_only", "may not change"),
                                             ("hidden", "may not see")])
def test_a_part_that_cannot_change_does_not_stop_the_copy(world, blocked, reason):
    part = world.revision(world.plate)
    if blocked == "change":
        world.site.awaiting[part.name] = {"name": "ECO-7", "state": "Submitted"}
    else:
        getattr(world.site, blocked).add(part.name)
    links = [row.document for row in part.documents]
    done = world.store(world.file(world.plate, derived=[step(world)]))
    (warning,) = done["warnings"]
    assert done["status"] == "Done" and warning.startswith("Plate (STEP) is not linked") and reason in warning
    assert (part.name in warning) == (blocked != "hidden")
    assert copy_of(world, world.plate).version == 1
    assert [row.document for row in world.revision(world.plate).documents] == links


def test_a_missing_copy_is_named_when_plm_has_an_older_one(world):
    world.store(world.file(world.plate, derived=[step(world)], keep_checked_out=True))
    done = world.store(world.file(world.plate, "two", 1), request_id=OTHER_ID)
    assert done["warnings"] == ["Plate.sldprt came without a new STEP copy. The copy in PLM shows an earlier version."]


def test_a_copy_that_somebody_holds_does_not_stop_the_check_in(world):
    world.store(world.file(world.plate, derived=[step(world)], keep_checked_out=True))
    world.site.table(DOCUMENT)[copy_of(world, world.plate).name].checked_out_by = ASHA
    done = world.store(world.file(world.plate, "two", 1, derived=[step(world, "x")]), request_id=OTHER_ID)
    assert (done["status"], copy_of(world, world.plate).version) == ("Done", 1)
    assert "because Asha Rao has checked out" in done["warnings"][0]


def test_a_damaged_copy_stops_the_whole_check_in(world):
    assert "STEP copy of Plate.sldprt was damaged" in world.refused(
        world.file(world.plate, derived=[step(world, sha256=HASH)]))
    assert world.site.table(FILE)[world.plate["cad_file"]].step_document is None


def test_a_drawing_has_no_step_copy(world):
    assert "Plate.slddrw cannot have a STEP copy." in world.refused(
        world.file(world.drawing, derived=[step(world)]))


def test_a_copy_that_is_too_large_is_refused(world):
    large = {"kind": "STEP", **world.site.upload("x", "Plate.step", size=201 * 1024 * 1024)}
    assert "is larger than 200 MB" in world.refused(world.file(world.plate, derived=[large]))


GOOD = {"kind": "STEP", "file_url": "/private/files/a.STP", "sha256": HASH.upper()}


def test_a_clean_copy_keeps_its_three_values():
    assert copies.clean("A", [{**GOOD, "other": 1}]) == ([{**GOOD, "sha256": HASH}], None)
    assert copies.clean("A", []) == ([], None)


@pytest.mark.parametrize("sent", [
    "x", ["x"], [{}], [GOOD, GOOD], [{**GOOD, "kind": "GLB"}], [{**GOOD, "kind": []}],
    [{**GOOD, "file_url": "/files/a.step"}], [{**GOOD, "file_url": "/private/files/a.pdf"}],
    [{**GOOD, "file_url": None}], [{**GOOD, "sha256": "abc"}], [{**GOOD, "sha256": 1}],
])
def test_a_wrong_copy_is_refused(sent):
    found, problem = copies.clean("A.sldprt", sent)
    assert found is None and "A.sldprt" in str(problem)


def test_only_old_unused_uploads_of_the_add_in_are_deleted(monkeypatch):
    site, uploads = open_site(monkeypatch, "integration.uploads")
    old, new = "2026-12-24 10:00:00", "2026-12-26 09:00:00"

    def add(name, creation=old, **values):
        site.add("File", name=name, file_name=f"{uploads.PREFIX}{name}.sldprt", is_private=1, creation=creation,
                 file_url=f"/private/files/{name}.sldprt", **values)

    add("unused")
    add("new", new)
    add("attached", attached_to_doctype=DOCUMENT, attached_to_name="DOC-1")
    add("version")
    add("queued")
    add("queued-copy")
    add("failed")
    site.add("File", name="other", file_name="notes.pdf", is_private=1, creation=old, file_url="/private/files/notes.pdf")
    site.add("PLM Document Version", parent="DOC-1", file="/private/files/version.sldprt")
    entry = {"file_url": "/private/files/queued.sldprt", "derived": [{"file_url": "/private/files/queued-copy.sldprt"}]}
    site.add("PLM CAD Check-in", status="Queued", manifest=json.dumps({"files": [entry]}))
    site.add("PLM CAD Check-in", status="Failed", manifest=json.dumps({"files": [{"file_url": "/private/files/failed.sldprt"}]}))
    uploads.delete_unused()
    assert set(site.names("File")) == {"new", "attached", "version", "queued", "queued-copy", "other"}
    uploads.delete_unused()

