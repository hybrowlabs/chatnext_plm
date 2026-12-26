# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What a new file must bring, and which parts it gets."""

import pytest

from chatnext_plm.cad.logic import registration as reg


def part(name="Plate.sldprt", **changed):
    return {"file_name": name, "configurations": [{"configuration": "Default", "is_default": 1}], **changed}


def faults(*entries):
    return [str(problem) for problem in reg.clean(list(entries))[1]]


def cleaned(*entries):
    entries, problems = reg.clean(list(entries))
    assert problems == []
    return entries


def test_a_part_needs_a_name_and_its_configurations():
    (entry,) = cleaned(part("C:\\Work\\Plate.SLDPRT"))
    assert (entry["file_name"], entry["cad_type"], entry["title"]) == ("Plate.SLDPRT", "Part", "Plate")
    assert entry["configurations"] == [
        {"configuration": "Default", "is_default": 1, "own_part": 1, "item": None}]


def test_the_title_is_the_description_and_is_shortened_to_fit():
    assert cleaned(part(title="  Base plate "))[0]["title"] == "Base plate"
    assert len(cleaned(part(title="x" * 300))[0]["title"]) == 140


def test_one_configuration_is_the_default_without_saying_so():
    (entry,) = cleaned(part(configurations=[{"configuration": "Long"}]))
    assert entry["configurations"][0]["is_default"] == 1


def test_a_second_configuration_shares_the_part_unless_it_asks_for_its_own():
    (entry,) = cleaned(part(configurations=[
        {"configuration": "Default", "is_default": 1}, {"configuration": "Bent"},
        {"configuration": "Long", "own_part": 1}]))
    assert [row["own_part"] for row in entry["configurations"]] == [1, 0, 1]


@pytest.mark.parametrize("configurations", [
    None, [], "Default", ["Default"], [{"configuration": ""}], [{"configuration": 3}],
    [{"configuration": "A"}, {"configuration": "B"}],
    [{"configuration": "A", "is_default": 1}, {"configuration": "a"}],
    [{"configuration": "A", "is_default": 1}, {"configuration": "B", "is_default": 1}],
    [{"configuration": "A" * 141}],
])
def test_wrong_configurations_are_refused(configurations):
    (text,) = faults(part(configurations=configurations))
    assert "Plate.sldprt" in text


@pytest.mark.parametrize("name", ["Plate.step", "Plate.pdf", "Plate.exe", "~$Plate.sldprt", None, {"a": 1}])
def test_only_solidworks_files_are_registered(name):
    assert faults(part(name))


def test_every_fault_is_named_at_once_with_its_file():
    found = faults(part("A.sldprt", configurations=[]), part("B.sldprt", configurations=[]))
    assert "A.sldprt" in found[0] and "B.sldprt" in found[1]


def test_a_file_is_listed_once_ignoring_case():
    assert "twice" in faults(part("Plate.sldprt"), part("PLATE.SLDPRT"))[0]


def test_a_drawing_names_its_models_and_has_no_configurations():
    (entry,) = cleaned({"file_name": "Plate.slddrw", "models": ["C:\\Work\\Plate.sldprt"]})
    assert (entry["models"], entry["configurations"]) == (["Plate.sldprt"], [])


@pytest.mark.parametrize("models", ["Plate.sldprt", ["Plate.slddrw"], ["Plate.step"], [3]])
def test_a_drawing_shows_parts_and_assemblies(models):
    assert faults({"file_name": "Plate.slddrw", "models": models})


def test_a_library_part_names_an_item_for_each_configuration():
    bolt = part("Bolt.sldprt", is_library=1, configurations=[
        {"configuration": "M6", "is_default": 1, "item": "BOLT-M6"},
        {"configuration": "M8", "item": "BOLT-M8"}])
    assert [row["item"] for row in cleaned(bolt)[0]["configurations"]] == ["BOLT-M6", "BOLT-M8"]
    del bolt["configurations"][1]["item"]
    assert "M8" in faults(bolt)[0]


def test_a_part_that_is_not_from_the_library_cannot_name_an_item():
    assert faults(part(configurations=[{"configuration": "Default", "item": "BOLT-M6"}]))


def test_a_library_drawing_does_not_exist():
    assert faults({"file_name": "Bolt.slddrw", "is_library": 1, "models": []})


def test_models_come_before_the_drawings_that_link_to_them():
    order = reg.models_first(cleaned({"file_name": "Plate.slddrw", "models": ["Plate.sldprt"]}, part()))
    assert [entry["file_name"] for entry in order] == ["Plate.sldprt", "Plate.slddrw"]


def test_a_part_of_its_own_is_named_after_the_configuration():
    assert reg.part_title("Plate", {"configuration": "Default", "is_default": 1}) == "Plate"
    assert reg.part_title("Plate", {"configuration": "Long", "is_default": 0}) == "Plate (Long)"
    long_title = reg.part_title("x" * 140, {"configuration": "Long", "is_default": 0})
    assert len(long_title) == 140 and long_title.endswith(" (Long)")


def test_only_configurations_that_are_not_known_yet_are_added():
    known = [{"configuration": "Default", "item": "A"}]
    sent = [{"configuration": "DEFAULT", "item": "A"}, {"configuration": "Long", "item": "B"}]
    assert reg.missing(known, sent) == [sent[1]]


def test_a_library_configuration_keeps_its_item():
    known = [{"configuration": "M6", "item": "BOLT-M6"}]
    assert reg.changed_items("Bolt.sldprt", known, [{"configuration": "m6", "item": "BOLT-M6"}]) == []
    (problem,) = reg.changed_items("Bolt.sldprt", known, [{"configuration": "m6", "item": "BOLT-M8"}])
    assert "BOLT-M6" in str(problem)
