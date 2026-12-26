# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What a check-in must bring before anything is stored."""

import pytest

from chatnext_plm.cad.logic import manifest

HASH = "a" * 64


def entry(cad_file="CAD-1", **changed):
    return {"cad_file": cad_file, "file_name": f"{cad_file}.sldprt", "base_version": 0,
            "file_url": "/private/files/a.sldprt", "sha256": HASH, **changed}


def use(cad_file, **changed):
    return {"cad_file": cad_file, "configuration": "Default", "qty": 1, "kind": "Component", **changed}


def sent(*files, **changed):
    return {"schema": 1, "comment": "Longer plate", "files": list(files), **changed}


def faults(data):
    return [str(problem) for problem in manifest.clean(data)[1]]


def cleaned(*files, **changed):
    data, problems = manifest.clean(sent(*files, **changed))
    assert [str(problem) for problem in problems] == []
    return data


def test_a_plain_check_in_is_complete():
    data = cleaned(entry(sha256=HASH.upper(), properties={"Weight": 12.4}, item_revision="PN-1-A"))
    (file,) = data["files"]
    assert data["comment"] == "Longer plate"
    assert (file["sha256"], file["keep_checked_out"], file["children"]) == (HASH, False, [])
    assert (file["properties"], file["item_revision"]) == ({"Weight": "12.4"}, "PN-1-A")


@pytest.mark.parametrize("data", [
    sent(entry(), schema=2), sent(entry(), schema=None), sent(), sent(files="CAD-1"), sent("CAD-1"),
    sent(entry(), comment=["x"]),
])
def test_another_form_is_refused(data):
    assert faults(data)


@pytest.mark.parametrize("changed", [
    {"cad_file": None}, {"cad_file": {"a": 1}}, {"cad_file": ""},
    {"base_version": -1}, {"base_version": None}, {"base_version": "3"}, {"base_version": True},
    {"file_url": None}, {"file_url": "/files/public.sldprt"}, {"file_url": "https://example.com/a.sldprt"},
    {"file_url": "/private/files/../a"}, {"sha256": "abc"}, {"sha256": None}, {"sha256": "g" * 64},
    {"item_revision": 5}, {"properties": ["Weight"]}, {"properties": {"Weight": {"a": 1}}},
    {"children": "CAD-2"}, {"children": ["CAD-2"]},
])
def test_a_wrong_value_is_refused(changed):
    assert len(faults(sent(entry(**changed)))) == 1


@pytest.mark.parametrize("changed", [
    {"cad_file": None}, {"qty": 0}, {"qty": 1.5}, {"qty": True}, {"kind": "Other"}, {"configuration": 4},
    {"configuration": "x" * 141}, {"version": 0}, {"version": "2"},
])
def test_a_wrong_link_is_refused(changed):
    child = {**use("CAD-2", version=1), **changed}
    assert len(faults(sent(entry(children=[child])))) == 1


def test_every_fault_is_named_at_once():
    found = faults(sent(entry("CAD-1", sha256=""), entry("CAD-2", base_version=-1)))
    assert "CAD-1.sldprt" in found[0] and "CAD-2.sldprt" in found[1]


def test_a_file_is_listed_once():
    assert "twice" in faults(sent(entry(), entry()))[0]


def without_version(*files, library=()):
    return [str(problem) for problem in manifest.version_problems(cleaned(*files)["files"], set(library))]


def test_a_child_that_did_not_change_names_its_stored_version():
    assert without_version(entry(children=[use("CAD-2", version=2)])) == []
    (text,) = without_version(entry(children=[use("CAD-2")]))
    assert "CAD-1.sldprt" in text and "CAD-2" in text


def test_a_library_part_is_never_checked_in_and_has_no_version():
    assert without_version(entry(children=[use("BOLT")]), library=["BOLT"]) == []


def test_a_child_in_the_same_check_in_needs_no_version():
    assert without_version(entry(children=[use("CAD-2")]), entry("CAD-2")) == []


def test_an_external_file_may_have_no_stored_version():
    assert without_version(entry(children=[use("CAD-2", kind="External")])) == []


def test_children_come_before_their_parents_in_any_order():
    data = cleaned(entry("TOP", children=[use("MID"), use("LEAF")]), entry("MID", children=[use("LEAF")]),
                   entry("LEAF"))
    assert [file["cad_file"] for file in manifest.leaves_first(data["files"])] == ["LEAF", "MID", "TOP"]


def test_a_very_deep_assembly_is_sorted():
    files = [entry(f"CAD-{n}", children=[use(f"CAD-{n + 1}")]) for n in range(3000)] + [entry("CAD-3000")]
    ordered = manifest.leaves_first(cleaned(*files)["files"])
    assert (ordered[0]["cad_file"], ordered[-1]["cad_file"]) == ("CAD-3000", "CAD-0")


@pytest.mark.parametrize("files", [
    [entry("A", children=[use("A")])],
    [entry("A", children=[use("B")]), entry("B", children=[use("A")])],
])
def test_a_file_cannot_contain_itself(files):
    (text,) = faults(sent(*files))
    assert "A.sldprt" in text and "itself" in text


def test_an_external_link_back_to_the_assembly_is_no_loop():
    """A part made inside an assembly refers to that assembly."""
    back = use("TOP", kind="External")
    data = cleaned(entry("TOP", children=[use("PART")]), entry("PART", children=[back]))
    assert [file["cad_file"] for file in manifest.leaves_first(data["files"])] == ["PART", "TOP"]


def test_the_same_content_gives_the_same_request():
    first, second = cleaned(entry(sha256=HASH.upper())), cleaned(entry())
    assert first == second
    assert first != cleaned(entry(base_version=1))


@pytest.mark.parametrize("text, valid", [
    ("0b6f6c1e-3f0e-4c69-9a39-5a1f6a3b2c11", True), ("0B6F6C1E-3F0E-4C69-9A39-5A1F6A3B2C11", True),
    ("1", False), ("", False), (None, False), ({"a": 1}, False), ("0b6f6c1e3f0e4c699a395a1f6a3b2c11", False),
])
def test_a_request_id_is_a_uuid(text, valid):
    assert bool(manifest.request_problems(text)) != valid
