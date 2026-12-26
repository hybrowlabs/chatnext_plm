# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The plan the engineer sees before anything is uploaded. It writes nothing."""

import pytest

from tests.cad.site import ASHA, ValidationError
from tests.cad.test_checkin import World
from tests.cad.test_connector import HERE, as_user

CHOICES = ["check_in", "keep_checked_out", "leave"]


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch)


def planned(world, *files):
    before = world.site.stored()
    answer = world.api.plan_checkin({"schema": 1, "files": list(files)})
    assert world.site.stored() == before
    return answer["files"]


def local(cad, sha256="b" * 64, base=0, **changed):
    return {"file_name": cad["file_name"], "sha256": sha256, "base_version": base, **changed}


def test_a_held_file_offers_three_choices(world):
    (row,) = planned(world, local(world.plate))
    assert (row["action"], row["choices"], row["problems"]) == ("check_in", CHOICES, [])
    assert row["cad_file"] == world.plate["cad_file"]


def test_a_new_file_is_registered_first(world):
    (row,) = planned(world, {"file_name": "New.sldprt"})
    assert (row["action"], row["cad_file"]) == ("register", None)
    assert row["choices"] == ["check_in", "keep_checked_out"]


def test_an_unchanged_file_is_left_as_it_is(world):
    file = world.file(world.plate)
    world.store(file)
    (row,) = planned(world, local(world.plate, file["sha256"], 1))
    assert (row["action"], row["choices"], row["problems"]) == ("unchanged", [], [])
    world.api.check_out([world.plate["cad_file"]], **HERE)
    (row,) = planned(world, local(world.plate, file["sha256"], 1))
    assert (row["action"], row["choices"]) == ("unchanged", CHOICES)


def test_a_file_that_cannot_be_checked_in_says_why(world):
    as_user(world.site, ASHA)
    (row,) = planned(world, local(world.plate))
    assert (row["action"], row["choices"]) == ("refused", [])
    assert row["problems"] == ["Plate.sldprt is checked out by Mia Engineer on PC-1."]


def test_an_old_or_hidden_file_is_refused(world):
    (row,) = planned(world, local(world.plate, base=3))
    assert row["action"] == "refused" and "based on version 3" in row["problems"][0]
    world.site.hidden.add(world.plate["document"])
    (row,) = planned(world, local(world.plate))
    assert row["action"] == "refused" and "may not see" in row["problems"][0]


def test_a_name_that_plm_cannot_use_is_refused(world):
    (row,) = planned(world, {"file_name": "~$Plate.sldprt"})
    assert row["action"] == "refused"


def test_the_plan_tells_which_properties_to_write_into_the_file(world):
    (row,) = planned(world, local(world.plate, properties={"PartNo": "PN-1", "Revision": "old"}))
    assert row["properties"] == {"Revision": "A"}


def test_a_component_that_is_neither_sent_nor_in_plm_is_named(world):
    (row,) = planned(world, local(world.frame, children=[
        {"file_name": "Plate.sldprt"}, {"file_name": "Lost.sldprt"}]))
    assert row["problems"] == ["Frame.sldasm uses Lost.sldprt, which is not in PLM yet. Add it as well."]


def test_a_component_that_the_user_may_not_see_is_named(world):
    """The check-in would refuse it, so the plan must not promise one."""
    world.site.hidden.add(world.plate["document"])
    (row,) = planned(world, local(world.frame, children=[{"file_name": "Plate.sldprt"}]))
    assert (row["action"], row["problems"]) == (
        "refused", ["Frame.sldasm uses Plate.sldprt, which you may not see in PLM."])


@pytest.mark.parametrize("file", [
    {"file_name": 1}, {"file_name": "A.sldprt", "sha256": 1}, {"file_name": "A.sldprt", "base_version": "1"},
    {"file_name": "A.sldprt", "properties": []}, {"file_name": "A.sldprt", "children": ["B.sldprt"]},
    {"file_name": "A.sldprt", "children": [{"file_name": 3}]},
])
def test_a_wrong_form_is_refused(world, file):
    with pytest.raises(ValidationError):
        planned(world, file)
