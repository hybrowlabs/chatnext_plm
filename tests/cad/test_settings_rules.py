# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The administrator settings and the property map."""

import pytest

from chatnext_plm.cad.logic import settings
from tests.cad.stand_in import Refused, Row, load

CONTROLLER = "chatnext_plm.chatnext_plm.doctype.plm_cad_settings.plm_cad_settings"


def row(name="Finish", target="finish", direction="CAD to PLM", applies_to="All"):
    return {"property_name": name, "target": target, "direction": direction, "applies_to": applies_to}


def values(**changed):
    return {"max_file_mb": 200, "lowest_addin_version": "1.0.0", "property_map": [], **changed}


def faults(**changed):
    return [str(problem) for problem in settings.problems(values(**changed))]


def test_the_default_map_is_the_one_in_the_specification():
    assert [(r["property_name"], r["target"], r["direction"]) for r in settings.DEFAULT_MAP] == [
        ("PartNo", "part_number", "PLM to CAD"),
        ("Revision", "revision", "PLM to CAD"),
        ("Description", "title", "CAD to PLM"),
        ("Material", "material_spec", "CAD to PLM"),
        ("Finish", "finish", "CAD to PLM"),
        ("Weight", "mass_kg", "CAD to PLM"),
    ]
    assert faults(property_map=settings.DEFAULT_MAP) == []


@pytest.mark.parametrize("version", ["1.0.0", "0.9.12", "10.20.30"])
def test_a_version_has_three_numbers(version):
    assert faults(lowest_addin_version=version) == []


@pytest.mark.parametrize(
    ("changed", "text"),
    [
        ({"lowest_addin_version": "1.0"}, "Lowest add-in version must look like 1.0.0."),
        ({"lowest_addin_version": "1.0.0-beta"}, "Lowest add-in version must look like 1.0.0."),
        ({"lowest_addin_version": None}, "Lowest add-in version must look like 1.0.0."),
        ({"max_file_mb": 0}, "Largest native file must be at least 1 MB."),
        ({"max_file_mb": None}, "Largest native file must be at least 1 MB."),
        ({"property_map": [row(target="part_number")]},
         "PLM owns part_number, so Finish can only be copied from PLM to CAD."),
        ({"property_map": [row(target="state", direction="PLM to CAD")]}, "Finish: state cannot be mapped."),
        ({"property_map": [row(target="class_attributes.")]}, "Finish: class_attributes. cannot be mapped."),
        ({"property_map": [row(name="  ")]}, "Each mapped property needs a name."),
        ({"property_map": [row(), row(name="FINISH", target="title", applies_to="Part")]},
         "FINISH is mapped twice for the same files."),
        ({"property_map": [row(), row(name="Coating", applies_to="Part")]},
         "finish is filled from two properties of the same files."),
    ],
)
def test_each_fault_is_named(changed, text):
    assert faults(**changed) == [text]


def test_a_property_may_differ_between_parts_and_drawings():
    rows = [row(applies_to="Part"), row(target="title", applies_to="Drawing"),
            row("Length", "class_attributes.length_mm", applies_to="Assembly")]
    assert faults(property_map=rows) == []


def test_one_plm_field_can_go_to_two_properties():
    rows = [row("PartNo", "part_number", "PLM to CAD"), row("Number", "part_number", "PLM to CAD")]
    assert faults(property_map=rows) == []


def test_the_record_refuses_a_fault(monkeypatch):
    _stand_in, module = load(monkeypatch, CONTROLLER)
    module.PLMCADSettings(values()).validate()
    with pytest.raises(Refused, match="at least 1 MB"):
        module.PLMCADSettings(values(max_file_mb=-1)).validate()


@pytest.mark.parametrize("enabled, called", [(1, "allow"), (0, "stop")])
def test_the_switch_decides_who_can_sign_in(monkeypatch, enabled, called):
    _stand_in, module = load(monkeypatch, CONTROLLER)
    calls = []
    for name in ("allow", "stop"):
        monkeypatch.setattr(module.sign_in, name, lambda name=name: calls.append(name))
    module.PLMCADSettings(values(enabled=enabled)).on_update()
    assert calls == [called]


def test_the_install_fills_the_map_once(monkeypatch):
    stand_in, install = load(monkeypatch, "chatnext_plm.cad.install")
    record = Row(property_map=[], flags=Row())
    record["save"] = lambda **kwargs: stand_in.saved.append(kwargs)
    stand_in.singles["PLM CAD Settings"] = record
    install.fill_settings()
    install.fill_settings()
    assert [r.property_name for r in record.property_map] == [
        "PartNo", "Revision", "Description", "Material", "Finish", "Weight"]
    assert len(stand_in.saved) == 1


def test_the_install_works_before_the_setup_wizard_made_the_default_unit(monkeypatch):
    stand_in, install = load(monkeypatch, "chatnext_plm.cad.install")
    record = Row(property_map=[], flags=Row())
    record["save"] = lambda: stand_in.saved.append(record.flags.ignore_links)
    stand_in.singles["PLM CAD Settings"] = record
    install.fill_settings()
    assert (record.default_unit, stand_in.saved) == ("Nos", [True])
