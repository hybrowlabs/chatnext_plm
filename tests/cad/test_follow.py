# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
# ruff: noqa: F811
"""A revision that was made in the browser reaches SolidWorks when it is Released."""

import pytest

from chatnext_plm import hooks
from tests.cad.test_checkin import World
from tests.cad.test_connector import DOCUMENT, FILE, HERE, REVISION
from tests.cad.test_revise import cad, linked, release, revise, world  # noqa: F401  (a fixture)


def next_document(world, old, name="Plate.sldprt", content="two"):
    """Revise a document in the browser and check a file in. Return the Draft."""
    document = world.site.frappe.get_doc(DOCUMENT, world.site.frappe.get_doc(DOCUMENT, old).revise())
    document.check_out()
    document.check_in(world.site.upload(content, name)["file_url"])
    return document


def part_of(world, file):
    return cad(world, file).configurations[0].item_revision


def answers(world):
    """The document of the plate in get_status, in the newest structure of the frame, and in search."""
    (status,) = world.api.get_status([{"file_name": "Plate.sldprt"}])["files"]
    latest = {row["cad_file"]: row["document"] for row in world.api.get_structure(world.frame["cad_file"])["files"]}
    (found,) = [row for row in world.api.search("Plate")["files"] if row["cad_file"] == world.plate["cad_file"]]
    return status["document"], latest[world.plate["cad_file"]], found["document"]


def test_the_hook_is_registered():
    assert hooks.plm_lifecycle_events == ["chatnext_plm.cad.integration.follow.state_changed"]


def test_solidworks_gets_the_new_document_when_it_is_released(world):
    old = world.plate["document"]
    document = next_document(world, old)
    assert answers(world) == (old, old, old)
    document.release()
    assert answers(world) == (document.name,) * 3


def test_a_revision_of_a_revision_is_followed(world):
    second = next_document(world, world.plate["document"], "Plate.pdf")
    second.release()
    assert cad(world, world.plate).document == world.plate["document"]
    third = next_document(world, second.name)
    third.release()
    assert cad(world, world.plate).document == third.name


def test_the_document_after_an_obsolete_one_is_followed(world):
    second = next_document(world, world.plate["document"])
    second.release()
    world.site.table(DOCUMENT)[second.name].state = "Obsolete"
    third = next_document(world, world.plate["document"], content="three")
    third.release()
    assert cad(world, world.plate).document == third.name


@pytest.mark.parametrize("document_first", [True, False])
def test_the_parts_follow_in_any_order(world, document_first):
    old_part = part_of(world, world.plate)
    document = next_document(world, world.plate["document"])
    part = world.site._new_revision(old_part)
    assert part_of(world, world.plate) == old_part
    steps = [lambda: release(world, DOCUMENT, document.name), lambda: release(world, REVISION, part)]
    for step in steps if document_first else reversed(steps):
        step()
    assert (cad(world, world.plate).document, part_of(world, world.plate)) == (document.name, part)


def test_a_file_that_was_revised_from_solidworks_stays_on_its_draft(world):
    answer = revise(world, world.plate)
    release(world, DOCUMENT, world.plate["document"])
    assert cad(world, world.plate).document == answer["document"]


def test_a_first_release_changes_no_file(monkeypatch):
    world = World(monkeypatch)
    before = dict(world.site.table(FILE))
    release(world, DOCUMENT, world.plate["document"])
    release(world, REVISION, part_of(world, world.plate))
    assert world.site.table(FILE) == before


def test_a_draft_part_with_the_oldest_document_gets_the_next_one(world):
    draft = world.site._new_revision(part_of(world, world.plate))
    next_document(world, world.plate["document"]).release()
    assert linked(world, draft)[0] == (world.plate["document"], "Primary")
    answer = world.api.revise(world.plate["cad_file"], **HERE)
    assert linked(world, draft)[0] == (answer["document"], "Primary")


def test_a_file_goes_back_when_its_draft_is_given_up(world):
    old = world.plate["document"]
    draft = revise(world, world.plate)
    (part,) = [row["item_revision"] for row in draft["configurations"]]
    document = world.site.frappe.get_doc(DOCUMENT, draft["document"])
    document.undo_check_out()
    document.retire()
    assert answers(world) == (old, old, old)
    again = revise(world, world.plate)
    assert again["document"] not in (old, draft["document"])
    assert again["configurations"][0]["item_revision"] == part
    assert linked(world, part)[0] == (again["document"], "Primary")


def test_a_released_document_that_becomes_obsolete_stays_with_its_file(world):
    world.site.frappe.get_doc(DOCUMENT, world.plate["document"]).retire()
    assert cad(world, world.plate).document == world.plate["document"]
