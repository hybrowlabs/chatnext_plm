# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Who holds a file, and where."""

import pytest

from chatnext_plm.cad.logic import locks

HERE = {"computer": "PC-1", "folder": "C:\\Work\\ChatnextPLM"}


def file(**changed):
    return {"file_name": "Frame.sldasm", "is_library": 0, "state": "Draft", "held_by": None, "holder": None,
            "computer": None, "folder": None, **changed}


def refused(changed, place=HERE, user="me@example.com"):
    problem = locks.problem(file(**changed), user, place)
    return problem and str(problem)


def test_a_free_draft_can_be_taken():
    assert refused({}) is None


@pytest.mark.parametrize("folder", [
    "C:\\Work\\ChatnextPLM", "c:\\work\\chatnextplm\\", "C:/Work/ChatnextPLM"])
def test_my_own_lock_in_the_same_place_is_no_problem(folder):
    assert refused({"held_by": "me@example.com", "computer": "pc-1", "folder": folder}) is None


def test_my_lock_from_the_browser_can_be_taken_over():
    assert refused({"held_by": "me@example.com"}) is None


@pytest.mark.parametrize("place", [{"computer": "PC-2"}, {"folder": "D:\\Other"}])
def test_my_lock_in_another_place_is_refused_and_names_that_place(place):
    lock = {"held_by": "me@example.com", **HERE, **place}
    text = refused(lock)
    assert lock["computer"] in text and lock["folder"] in text


def test_the_lock_of_another_names_the_person_and_the_computer():
    lock = {"held_by": "asha@example.com", "holder": "Asha Rao", "computer": "PC-9", "folder": "C:\\Private"}
    text = refused(lock)
    assert "Asha Rao" in text and "PC-9" in text
    assert "Private" not in text


def test_the_lock_of_another_from_the_browser_has_no_computer():
    text = refused({"held_by": "asha@example.com", "holder": "Asha Rao"})
    assert text == "Frame.sldasm is checked out by Asha Rao."


def test_released_files_and_library_parts_are_never_checked_out():
    assert "Revise" in refused({"state": "Released"})
    assert "Obsolete" in refused({"state": "Obsolete"})
    assert "library" in refused({"is_library": 1, "state": None})


@pytest.mark.parametrize("computer, folder", [
    ("", "C:\\Work"), ("PC-1", " "), (None, "C:\\Work"), (["PC-1"], "C:\\Work"), ("PC-1", {"a": 1}),
    ("P" * 141, "C:\\Work"), ("PC-1", "C" * 501),
])
def test_a_lock_needs_a_computer_and_a_folder(computer, folder):
    assert locks.place_problems(computer, folder)


def test_a_normal_place_is_accepted():
    assert locks.place_problems("PC-1", "C:\\Work") == []
