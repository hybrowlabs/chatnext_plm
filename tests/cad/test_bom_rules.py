# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Which lines of a BOM follow the SolidWorks model."""

import json

import pytest

from chatnext_plm.cad.logic import bom

REVISION = "PLM Item Revision"


def use(cad_file="CAD-1", component="PLATE-A", configuration="Default", qty=1):
    return {"cad_file": cad_file, "configuration": configuration, "component_type": REVISION,
            "component": component, "qty": qty}


def by_hand(component="GREASE", **changed):
    return {"component_type": "Item", "component": component, "qty": 0.2, "line_metadata_json": None, **changed}


def from_cad(cad_key="CAD-1|Default", component="PLATE-A", qty=1, **changed):
    return {"component_type": REVISION, "component": component, "qty": qty, "scrap_percent": 3,
            "line_metadata_json": json.dumps({"source": "solidworks", "cad_key": cad_key}), **changed}


def merged(lines, uses, quantity=1):
    kept, added, warnings = bom.merge(lines, uses, quantity)
    return [{**lines[position], **values} for position, values in kept.items()] + added, warnings


def test_instances_of_one_file_and_configuration_are_one_line():
    (short, long), warnings = merged([], [use(qty=2), use(qty=3), use(configuration="Long", component="PLATE-L")])
    assert (short["qty"], long["qty"], long["component"], warnings) == (5, 1, "PLATE-L", [])
    assert json.loads(short["line_metadata_json"]) == {"source": "solidworks", "cad_key": "CAD-1|Default"}


def test_a_new_revision_and_number_keep_what_a_person_typed():
    (line,), _warnings = merged([from_cad(notes="Glue")], [use(component="PLATE-B", qty=4)])
    assert (line["component"], line["qty"], line["scrap_percent"], line["notes"]) == ("PLATE-B", 4, 3, "Glue")


def test_a_component_that_left_the_model_leaves_the_bom():
    assert merged([from_cad(), by_hand()], []) == ([by_hand()], [])


@pytest.mark.parametrize("metadata", [
    None, "", "{}", "not json", "[1]", '{"source": "other", "cad_key": "CAD-1|Default"}', {"note": 1}])
def test_a_line_added_by_hand_is_never_changed(metadata):
    line = by_hand(line_metadata_json=metadata)
    lines, _warnings = merged([line], [use()])
    assert lines[0] == line and len(lines) == 2


def test_a_copy_of_a_line_counts_as_added_by_hand():
    copied = from_cad(qty=7, effective_from="2027-01-01")
    lines, (warning,) = merged([from_cad(), copied], [use(qty=2)])
    assert [line["qty"] for line in lines] == [2, 7] and "PLATE-A" in str(warning)
    assert merged([from_cad(), copied], [])[0] == [copied]


def test_the_same_component_by_hand_and_from_the_model_gives_a_warning():
    lines, (warning,) = merged([by_hand("PLATE-A", component_type=REVISION)], [use()])
    assert len(lines) == 2 and "twice" in str(warning)


def test_a_bom_for_ten_pieces_needs_ten_times_the_parts():
    (line,), _warnings = merged([], [use(qty=2)], quantity=10)
    assert line["qty"] == 20


def test_a_quantity_with_decimals_does_not_count_as_changed():
    lines = [from_cad(qty=2.1)]
    kept, added, _warnings = bom.merge(lines, [use(), use(qty=2)], 0.7)
    assert not bom.differs(lines, kept, added)


@pytest.mark.parametrize("uses, changed", [([use()], False), ([use(qty=2)], True), ([], True),
                                           ([use(), use("CAD-2")], True)])
def test_only_a_real_change_is_saved(uses, changed):
    lines = [from_cad(), by_hand()]
    kept, added, _warnings = bom.merge(lines, uses)
    assert bom.differs(lines, kept, added) == changed
