# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A file does not stay on a copy or a part revision that somebody gave up."""

import pytest

from tests.cad.test_checkin import OTHER_ID, World
from tests.cad.test_connector import DOCUMENT, FILE, HERE, REVISION
from tests.cad.test_copies import copy_of, step
from tests.cad.test_revise import cad, linked, release

THIRD_ID = "2b6f6c1e-3f0e-4c69-9a39-5a1f6a3b2c11"


@pytest.fixture
def world(monkeypatch):
    """The plate and its STEP copy are Released, and the plate is revised with a second copy."""
    world = World(monkeypatch)
    world.store(world.file(world.plate, derived=[step(world)]))
    world.old_part = world.plate["configurations"][0]["item_revision"]
    for doctype, name in ((DOCUMENT, world.plate["document"]), (DOCUMENT, copy_of(world, world.plate).name),
                          (REVISION, world.old_part)):
        release(world, doctype, name)
    world.old_copy = copy_of(world, world.plate).name
    world.new_part = world.api.revise(world.plate["cad_file"], **HERE)["configurations"][0]["item_revision"]
    done = world.store(world.file(world.plate, "two", 1, derived=[step(world, "step two")], keep_checked_out=True),
                       request_id=OTHER_ID)
    assert done["error"] is None
    return world


def give_up(world, doctype, name, state):
    world.site.frappe.get_doc(doctype, name).move_to(state)


def test_the_next_copy_replaces_the_released_one(world):
    given_up = copy_of(world, world.plate).name
    assert given_up != world.old_copy
    give_up(world, DOCUMENT, given_up, "Obsolete")
    done = world.store(world.file(world.plate, "three", 2, derived=[step(world, "step three")]), request_id=THIRD_ID)
    assert done["error"] is None
    copy = copy_of(world, world.plate)
    assert (copy.supersedes, copy.version) == (world.old_copy, 1)
    documents = [name for name, _usage in linked(world, world.new_part)]
    assert copy.name in documents and given_up not in documents and world.old_copy not in documents


def test_a_configuration_leaves_a_cancelled_part(world):
    give_up(world, REVISION, world.new_part, "Cancelled")
    assert cad(world, world.plate).configurations[0].item_revision == world.old_part


def test_the_next_draft_part_takes_over_a_file_in_work(world):
    give_up(world, REVISION, world.new_part, "Cancelled")
    part = world.site._new_revision(world.old_part)
    assert cad(world, world.plate).configurations[0].item_revision == part


def test_a_cancelled_first_part_stays_with_its_file(monkeypatch):
    world = World(monkeypatch)
    part = world.plate["configurations"][0]["item_revision"]
    before = dict(world.site.table(FILE))
    give_up(world, REVISION, part, "Cancelled")
    assert world.site.table(FILE) == before
