# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A check-in writes the BOM of its assembly, and a part waits for its files."""

import pytest

from tests.cad.site import ChildRow, ValidationError
from tests.cad.test_checkin import OTHER_ID, World
from tests.cad.stand_in import Row

BOM = "PLM BOM"


@pytest.fixture
def world(monkeypatch):
    world = World(monkeypatch)
    world.settings.bom_type = "Engineering"
    return world


def frame(world, *children, **changed):
    return world.file(world.frame, children=list(children), update_bom=True, keep_checked_out=True, **changed)


def first(world, **changed):
    return world.store(frame(world, world.use(world.plate, qty=2, **changed)), world.file(world.plate))


def again(world, *children):
    return world.store(frame(world, *children, content="two", base=1), request_id=OTHER_ID)


def lines(world, name):
    return [(line.component, line.qty) for line in world.site.table(BOM)[name].lines]


def test_an_assembly_gets_a_bom_with_its_components(world):
    answer = first(world)
    name = answer["boms"][world.frame["cad_file"]]
    assert lines(world, name) == [(world.revision(world.plate).name, 2)]
    assert world.site.table(BOM)[name].bom_type == "Engineering" and answer["warnings"] == []


@pytest.mark.parametrize("changed", [{"excluded": True}, {"kind": "External"}])
def test_a_component_outside_the_bill_of_materials_gets_no_line(world, changed):
    assert (first(world, **changed)["boms"], world.site.table(BOM)) == ({}, {})


def test_the_bom_stays_away_unless_the_add_in_asks_for_it(world):
    entry = world.file(world.frame, children=[world.use(world.plate)])
    assert world.store(entry, world.file(world.plate))["boms"] == {}


def test_the_next_check_in_updates_the_same_bom(world):
    name = first(world)["boms"][world.frame["cad_file"]]
    answer = again(world, world.use(world.plate, qty=5, version=1))
    assert answer["boms"] == {world.frame["cad_file"]: name}
    assert lines(world, name) == [(world.revision(world.plate).name, 5)]


def test_a_line_added_by_hand_stays_when_the_model_changes(world):
    name = first(world)["boms"][world.frame["cad_file"]]
    world.site.table(BOM)[name].lines.append(ChildRow(component_type="Item", component="GLUE", qty=0.5))
    answer = again(world, world.use(world.plate, qty=5, version=1))
    assert (answer["error"], answer["warnings"]) == (None, [])
    assert lines(world, name) == [(world.revision(world.plate).name, 5), ("GLUE", 0.5)]


def test_a_bom_that_is_not_draft_stays_as_it_is_with_a_warning(world):
    name = first(world)["boms"][world.frame["cad_file"]]
    world.site.table(BOM)[name].state = "Released"
    answer = again(world, world.use(world.plate, qty=5, version=1))
    assert answer["status"] == "Done" and lines(world, name)[0][1] == 2
    assert name in answer["warnings"][0] and "Released" in answer["warnings"][0]


def test_a_bom_on_a_submitted_change_does_not_stop_the_check_in(world):
    name = first(world)["boms"][world.frame["cad_file"]]
    world.site.awaiting[name] = {"name": "ECO-7", "state": "Submitted"}
    answer = again(world, world.use(world.plate, qty=5, version=1))
    assert (answer["status"], lines(world, name)[0][1]) == ("Done", 2)
    assert "ECO-7" in answer["warnings"][0]


def test_a_bom_that_the_user_only_reads_does_not_stop_the_check_in(world):
    name = first(world)["boms"][world.frame["cad_file"]]
    world.site.read_only.add(name)
    answer = again(world, world.use(world.plate, qty=5, version=1))
    assert (answer["status"], lines(world, name)[0][1]) == ("Done", 2)
    assert "may not change" in answer["warnings"][0]


@pytest.mark.parametrize("hide", ["part", "BOM"])
def test_a_hidden_bom_is_not_described(world, hide):
    name = first(world)["boms"][world.frame["cad_file"]]
    world.site.table(BOM)[name].state = "Released"
    part = world.revision(world.frame).name
    world.site.hidden.add(name if hide == "BOM" else part)
    answer = again(world, world.use(world.plate, qty=5, version=1))
    (warning,) = answer["warnings"]
    assert (answer["status"], answer["boms"]) == ("Done", {})
    assert "Frame.sldasm" in warning and part not in warning and "Released" not in warning


def test_an_empty_model_keeps_the_old_lines_with_a_warning(world):
    name = first(world)["boms"][world.frame["cad_file"]]
    answer = again(world)
    assert answer["status"] == "Done" and len(lines(world, name)) == 1
    assert "old lines" in answer["warnings"][0]


def test_a_manufacturing_bom_is_made_once(world):
    part = world.revision(world.frame).name
    with pytest.raises(ValidationError):
        world.api.create_manufacturing_bom(part)
    first(world)
    made = world.api.create_manufacturing_bom(part)
    assert made == {"name": f"BOM-{part}-MBOM"} == world.api.create_manufacturing_bom(part)
    assert lines(world, made["name"]) == lines(world, f"BOM-{part}-EBOM")


def old_bom(world, **values):
    """A BOM from before types were in the name."""
    part = world.revision(world.frame).name
    return world.site.add(BOM, **{"name": f"BOM-{part}", "item_revision": part, "bom_type": None, "plant": None,
                                  "quantity": 1, "state": "Draft", "lines": [], **values}).name


def test_a_manufacturing_bom_with_the_old_name_is_the_one(world):
    first(world)
    name = old_bom(world)
    assert world.api.create_manufacturing_bom(world.revision(world.frame).name) == {"name": name}


def test_a_check_in_updates_a_bom_with_the_old_name(world):
    world.settings.bom_type = "Manufacturing"
    name = old_bom(world)
    assert first(world)["boms"] == {world.frame["cad_file"]: name}
    assert lines(world, name) == [(world.revision(world.plate).name, 2)] and len(world.site.table(BOM)) == 1


def test_a_bom_of_one_plant_is_not_the_one_of_the_assembly(world):
    world.settings.bom_type = "Manufacturing"
    old_bom(world, plant="Pune", name="BOM-PLANT")
    assert first(world)["boms"] == {world.frame["cad_file"]: f"BOM-{world.revision(world.frame).name}-MBOM"}


def test_a_part_waits_until_its_files_are_checked_in(world):
    from chatnext_plm.cad.integration import release

    revision = world.revision(world.plate)
    (held,) = release.guard(Row({**revision, "documents": []}))
    assert "Plate.sldprt" in held and "Mia Engineer" in held
    linked = [Row(document=world.drawing["document"]), Row(document="DOC-OF-A-PERSON")]
    assert len(release.guard(Row({**revision, "documents": linked}))) == 2
    for cad in (world.plate, world.drawing):
        world.document(cad).checked_out_by = None
    assert release.guard(Row({**revision, "documents": linked})) == []
    assert release.guard(Row(doctype=BOM, name="B")) == []
