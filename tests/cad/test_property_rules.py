# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Mapped properties are copied in the direction the administrator set."""

import pytest

from chatnext_plm.cad.logic import properties
from chatnext_plm.cad.logic.settings import DEFAULT_MAP

PART = {"part_number": "PN-1", "revision": "B", "title": "Old title"}


def row(name, target, direction="CAD to PLM", applies_to="All"):
    return {"property_name": name, "target": target, "direction": direction, "applies_to": applies_to}


def taken(sent, mapping=DEFAULT_MAP, cad_type="Part"):
    values, warnings = properties.to_plm(mapping, cad_type, sent)
    return values, [str(warning) for warning in warnings]


def test_the_default_map_fills_the_part():
    sent = {"Description": " Base plate ", "Material": "S235", "Finish": "Painted", "Weight": "12.4"}
    assert taken(sent) == (
        {"title": "Base plate", "material_spec": "S235", "finish": "Painted", "mass_kg": 12.4}, [])


def test_plm_never_takes_its_own_values_from_the_file():
    assert taken({"PartNo": "PN-9", "Revision": "Z"}) == ({}, [])


@pytest.mark.parametrize("sent", [{}, {"Description": ""}, {"Description": "   "}, {"Weight": ""}])
def test_an_empty_property_leaves_plm_as_it_is(sent):
    assert taken(sent) == ({}, [])


def test_property_names_ignore_case_as_solidworks_does():
    assert taken({"DESCRIPTION": "Base plate"})[0] == {"title": "Base plate"}


@pytest.mark.parametrize("text, kilograms", [
    ("12.4", 12.4), ("12.4 kg", 12.4), ("12.4KG", 12.4), ("1250 g", 1.25), ("0", 0.0), ("2 lb", 0.90718474),
    ("1 t", 1000.0), ("16 oz", 0.45359237), ("1.2e-3", 0.0012),
])
def test_a_weight_becomes_kilograms(text, kilograms):
    values, warnings = taken({"Weight": text})
    assert values["mass_kg"] == pytest.approx(kilograms) and warnings == []


@pytest.mark.parametrize("text", ["12,4", "1,250.5", "-1", "nan", "inf", "1e999", "1e12", "heavy", "3 stone", "kg"])
def test_a_weight_that_is_not_clear_is_left_out_with_a_warning(text):
    values, (warning,) = taken({"Weight": text})
    assert values == {} and "Weight" in warning and text in warning


def test_a_text_that_does_not_fit_is_left_out_with_a_warning():
    values, (warning,) = taken({"Description": "x" * 141})
    assert values == {} and "Description" in warning


def test_a_row_counts_only_for_its_type_of_file():
    mapping = [row("Coating", "finish", applies_to="Part")]
    assert taken({"Coating": "Zinc"}, mapping, "Part")[0] == {"finish": "Zinc"}
    assert taken({"Coating": "Zinc"}, mapping, "Assembly")[0] == {}


def test_a_class_attribute_keeps_its_name():
    mapping = [row("Thread", "class_attributes.Thread size")]
    assert taken({"Thread": "M6"}, mapping)[0] == {"class_attributes.Thread size": "M6"}


def test_the_file_gets_the_values_that_plm_owns():
    assert properties.to_cad(DEFAULT_MAP, "Part", PART) == {"PartNo": "PN-1", "Revision": "B"}


def test_an_administrator_can_send_any_mapped_field_to_the_file():
    mapping = [row("Mass", "mass_kg", "PLM to CAD"), row("Thread", "class_attributes.Thread", "PLM to CAD")]
    part = {"mass_kg": 0.0, "class_attributes": {"Thread": "M6"}}
    assert properties.to_cad(mapping, "Part", part) == {"Mass": "0.0", "Thread": "M6"}
    assert properties.to_cad(mapping, "Part", {"mass_kg": None}) == {"Mass": "", "Thread": ""}


def test_a_file_with_an_old_revision_in_it_is_named():
    differ = properties.differing(DEFAULT_MAP, "Part", {"partno": "PN-1", "Revision": "A"}, PART)
    assert differ == [("Revision", "A", "B")]
    assert properties.differing(DEFAULT_MAP, "Part", {"PartNo": "PN-1", "Revision": "B"}, PART) == []


def test_a_property_that_was_not_sent_differs():
    assert properties.differing(DEFAULT_MAP, "Part", {}, PART) == [
        ("PartNo", "", "PN-1"), ("Revision", "", "B")]
