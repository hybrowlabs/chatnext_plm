# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Which versions make up one assembly."""

from chatnext_plm.cad.logic import structure


def node(file, version=1, saved_on=None):
    return {"file": file, "document": f"DOC-{file}", "version": version, "saved_on": saved_on or f"day {version}"}


def follow(uses):
    """`uses`: {(file, version): [(file, version), ...]}. Return ({file: version}, files needed twice)."""
    def below(nodes):
        return [node(*child) for each in nodes for child in uses.get((each["file"], each["version"]), [])]
    found, twice = structure.follow(node("TOP"), below)
    return {each["file"]: each["version"] for each in found}, twice


def test_every_level_is_listed_once_from_the_top_down():
    found, twice = follow({("TOP", 1): [("A", 1), ("B", 1)], ("A", 1): [("BOLT", 1)], ("B", 1): [("BOLT", 1)]})
    assert list(found) == ["TOP", "A", "B", "BOLT"] and twice == set()


def test_a_file_without_components_is_alone():
    assert follow({}) == ({"TOP": 1}, set())


def test_the_newer_of_two_versions_is_taken_wherever_it_is_used():
    for first, second in ((1, 2), (2, 1)):
        found, twice = follow({("TOP", 1): [("A", 1), ("B", 1)], ("A", 1): [("BOLT", first)],
                               ("B", 1): [("BOLT", second)]})
        assert found["BOLT"] == 2 and twice == {"BOLT"}


def test_the_files_of_the_older_version_go_with_it():
    found, twice = follow({("TOP", 1): [("SUB", 1), ("MID", 1)], ("MID", 1): [("SUB", 2)],
                           ("SUB", 1): [("OLD", 1)], ("SUB", 2): [("NEW", 1)]})
    assert found == {"TOP": 1, "SUB": 2, "MID": 1, "NEW": 1} and twice == {"SUB"}


def test_a_revised_document_starts_again_at_version_1_and_is_still_newer():
    found, _twice = structure.follow(node("TOP"), lambda nodes: [
        node("A", 7, "2026-01-01"), {**node("A", 1, "2026-05-01"), "document": "DOC-A-2"},
    ] if nodes[0]["file"] == "TOP" else [])
    assert [(each["document"], each["version"]) for each in found] == [("DOC-TOP", 1), ("DOC-A-2", 1)]


def test_wrong_links_in_a_circle_come_to_an_end():
    found, _twice = follow({("TOP", 1): [("A", 1)], ("A", 1): [("B", 1), ("TOP", 2)], ("B", 1): [("A", 2)],
                            ("A", 2): [("B", 1)]})
    assert found == {"TOP": 1, "A": 2, "B": 1}
