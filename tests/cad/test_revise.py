# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The next revision of a Released file."""

import pytest

from tests.cad.site import ASHA, ME, ValidationError
from tests.cad.test_checkin import REFERENCE, World
from tests.cad.test_connector import DOCUMENT, ELSEWHERE, FILE, HERE, LOCK, REVISION, as_user


@pytest.fixture
def world(monkeypatch):
    """The frame, its plate and the drawing of the plate are checked in and Released."""
    world = World(monkeypatch)
    done = world.store(world.file(world.frame, children=[world.use(world.plate, qty=2)]), world.file(world.plate),
                       world.file(world.drawing, children=[world.use(world.plate, "Drawing Model", configuration="")]))
    assert done["error"] is None
    for doctype in (DOCUMENT, REVISION):
        for name in world.site.names(doctype):
            release(world, doctype, name)
    return world


def release(world, doctype, name):
    world.site.frappe.get_doc(doctype, name).release()


def cad(world, file):
    return world.site.table(FILE)[file["cad_file"]]


def linked(world, part):
    return [(row.document, row.usage) for row in world.site.table(REVISION)[part].documents]


def revise(world, file, where=HERE):
    return world.api.revise(file["cad_file"], **where)


def refusal(world, *args):
    with pytest.raises(ValidationError) as caught:
        revise(world, *args)
    return str(caught.value)


def test_a_part_gets_its_next_revision_and_document_for_the_caller(world):
    old, old_part = world.plate["document"], world.plate["configurations"][0]["item_revision"]
    answer = revise(world, world.plate)
    (row,) = answer["configurations"]
    part = world.site.table(REVISION)[row["item_revision"]]
    assert (part.previous_revision, part.state, row["revision"], row["part_number"]) == (
        old_part, "Draft", "B", world.site.table(REVISION)[old_part].part_number)
    document = world.site.table(DOCUMENT)[answer["document"]]
    assert (document.supersedes, document.state, document.checked_out_by, answer["version"]) == (old, "Draft", ME, 1)
    assert cad(world, world.plate).document == document.name
    assert linked(world, part.name) == [(document.name, "Primary"), (world.drawing["document"], "Reference")]
    assert linked(world, old_part)[0] == (old, "Primary")
    (lock,) = world.site.table(LOCK).values()
    assert (lock.document, lock.computer) == (document.name, "PC-1")


def test_the_first_version_is_the_released_file_with_its_links(world):
    old = world.document(world.frame)
    answer = revise(world, world.frame)
    document = world.site.table(DOCUMENT)[answer["document"]]
    assert document.versions[0].sha256 == old.versions[-1].sha256
    assert document.versions[0].comment == f"The same as version 1 of {old.name}"
    links = [row for row in world.site.table(REFERENCE).values() if row.parent_file == world.frame["cad_file"]]
    assert {row.parent_document: (row.parent_version, row.child_document, row.child_version) for row in links} == {
        old.name: (1, world.plate["document"], 1), document.name: (1, world.plate["document"], 1)}
    latest = world.api.get_structure(world.frame["cad_file"])["files"]
    assert [(row["document"], row["version"]) for row in latest] == [
        (document.name, 1), (world.plate["document"], 1)]


def test_the_next_check_in_starts_from_that_version(world):
    world.plate["document"] = revise(world, world.plate)["document"]
    done = world.store(world.file(world.plate, "two", base=1), request_id="1b6f6c1e-3f0e-4c69-9a39-5a1f6a3b2c11")
    assert (done["error"], done["versions"]) == (None, {world.plate["cad_file"]: 2})


def test_a_repeated_request_changes_nothing(world):
    first = revise(world, world.plate)
    before = world.site.stored()
    assert revise(world, world.plate) == first
    assert world.site.stored() == before


def test_a_drawing_has_no_part_and_moves_the_links_of_draft_parts(world):
    part = revise(world, world.plate)["configurations"][0]["item_revision"]
    answer = revise(world, world.drawing)
    assert answer["configurations"] == []
    assert (answer["document"], "Reference") in linked(world, part)
    released = world.plate["configurations"][0]["item_revision"]
    assert (world.drawing["document"], "Reference") in linked(world, released)


def test_a_draft_part_on_a_submitted_change_does_not_stop_the_revision(world):
    part = revise(world, world.plate)["configurations"][0]["item_revision"]
    before = linked(world, part)
    world.site.awaiting[part] = {"name": "ECO-7", "state": "Submitted"}
    answer = revise(world, world.drawing)
    (warning,) = answer["warnings"]
    assert "ECO-7" in warning and linked(world, part) == before
    assert world.site.table(DOCUMENT)[answer["document"]].checked_out_by == ME


def test_a_drawing_that_was_revised_first_is_linked_as_well(world):
    drawing = revise(world, world.drawing)["document"]
    part = revise(world, world.plate)["configurations"][0]["item_revision"]
    assert (drawing, "Reference") in linked(world, part)


def test_drafts_begun_in_the_browser_are_continued(world):
    old_part = world.plate["configurations"][0]["item_revision"]
    document = world.site.frappe.get_doc(DOCUMENT, world.plate["document"]).revise()
    part = world.site._new_revision(old_part)
    answer = revise(world, world.plate)
    assert (answer["document"], answer["configurations"][0]["item_revision"]) == (document, part)
    assert linked(world, part)[0] == (document, "Primary")


def test_a_hidden_part_is_not_described(world):
    old_part = world.plate["configurations"][0]["item_revision"]
    world.site.hidden.update({old_part, world.site._new_revision(old_part)})
    (row,) = revise(world, world.plate)["configurations"]
    assert (row["item_revision"], row["part_number"], row["revision"]) == (None, None, None)


def test_a_drawing_is_outdated_only_when_the_revised_model_changes(world):
    def outdated():
        name = world.drawing["file_name"]
        return world.api.get_status([{"file_name": name, "sha256": ""}])["files"][0]["outdated"]

    world.plate["document"] = revise(world, world.plate)["document"]
    assert not outdated()
    revise(world, world.drawing)
    assert not outdated()
    done = world.store(world.file(world.plate, "two", base=1), request_id="1b6f6c1e-3f0e-4c69-9a39-5a1f6a3b2c11")
    assert outdated() and "Plate.slddrw" in str(done["warnings"])


def test_a_draft_that_somebody_holds_is_refused(world):
    revise(world, world.plate)
    as_user(world.site, ASHA)
    before = world.site.stored()
    assert "is Draft. Only a Released file can be revised." in refusal(world, world.plate)
    assert world.site.stored() == before
    as_user(world.site, ME)
    assert "You checked out" in refusal(world, world.plate, ELSEWHERE)


def test_a_draft_that_was_never_released_is_refused(monkeypatch):
    world = World(monkeypatch)
    assert "is Draft. Only a Released file can be revised." in refusal(world, world.plate)


def test_a_hidden_file_is_not_named(world):
    world.site.hidden.add(world.plate["document"])
    assert refusal(world, world.plate) == f"There is no CAD file {world.plate['cad_file']}."
