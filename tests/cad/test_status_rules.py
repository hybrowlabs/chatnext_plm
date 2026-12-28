# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What the add-in learns about its local files."""

from chatnext_plm.cad.logic import status

HASHES = {1: "a" * 64, 2: "b" * 64}


def view(**changed):
    versions = [{"version": number, "sha256": value} for number, value in HASHES.items()]
    return {"name": "CAD-000001", "file_name": "Plate.sldprt", "cad_type": "Part", "is_library": 0,
            "document": {"name": "PLMDOC-00001", "title": "Plate", "state": "Draft", "version": 2,
                         "checked_out_by": None, "checked_out_on": None},
            "versions": versions, "configurations": [], "lock": None, "holder": None,
            "outdated": False, **changed}


def held(by="me@example.com", **changed):
    document = {**view()["document"], "checked_out_by": by}
    return view(document=document, holder="Asha Rao", **changed)


def row(found, sha256=None, user="me@example.com"):
    return status.row("PLATE.sldprt", sha256, found, user)


def test_a_name_plm_does_not_know():
    assert row(None) == {"file_name": "PLATE.sldprt", "known": False}


def test_a_file_the_user_may_not_read_says_only_that_the_name_is_taken():
    assert row(view(document=None)) == {"file_name": "PLATE.sldprt", "known": True, "readable": False}


def test_a_known_file_answers_with_the_name_that_was_sent():
    found = row(view())
    assert (found["file_name"], found["cad_file"], found["version"], found["sha256"], found["state"]) == (
        "PLATE.sldprt", "CAD-000001", 2, HASHES[2], "Draft")


def test_the_local_file_is_matched_to_a_version_by_its_content():
    assert row(view(), HASHES[1])["local_version"] == 1
    assert row(view(), HASHES[2].upper())["local_version"] == 2
    assert row(view(), "c" * 64)["local_version"] is None
    assert row(view(), None)["local_version"] is None


def test_the_latest_version_with_the_same_content_counts():
    versions = [{"version": n, "sha256": HASHES[1]} for n in (3, 1, 2)]
    assert row(view(versions=versions), HASHES[1])["local_version"] == 3


def test_a_new_document_has_no_version_and_no_hash():
    found = row(view(document={**view()["document"], "version": 0}, versions=[]))
    assert (found["version"], found["sha256"]) == (0, None)


def test_a_free_file_has_no_lock():
    assert row(view())["lock"] is None


def test_my_lock_shows_computer_and_folder():
    lock = row(held(lock={"user": "me@example.com", "computer": "PC-1", "folder": "C:\\Work"}))["lock"]
    assert (lock["mine"], lock["computer"], lock["folder"]) == (True, "PC-1", "C:\\Work")


def test_the_lock_of_another_shows_the_person_the_computer_and_the_folder():
    lock = row(held("asha@example.com", lock={
        "user": "asha@example.com", "computer": "PC-9", "folder": "C:\\Work"}))["lock"]
    assert (lock["mine"], lock["name"], lock["computer"], lock["folder"]) == (
        False, "Asha Rao", "PC-9", "C:\\Work")


def test_a_left_over_place_of_someone_else_is_not_shown():
    lock = row(held(lock={"user": "asha@example.com", "computer": "PC-9", "folder": "C:\\X"}))["lock"]
    assert (lock["mine"], lock["computer"], lock["folder"]) == (True, None, None)


def test_a_library_part_has_no_document_and_no_lock():
    found = row(view(document=None, is_library=1, versions=[]))
    assert found["readable"] and found["is_library"]
    assert (found["document"], found["lock"]) == (None, None)


def drawing_link(**changed):
    return {"child_document": "PLMDOC-00001", "child_version": 2, **changed}


def test_a_drawing_is_out_of_date_when_its_model_has_a_newer_version():
    model = {"document": "PLMDOC-00001", "version": 2}
    assert not status.outdated(drawing_link(), model)
    assert status.outdated(drawing_link(child_version=1), model)


def test_a_revised_model_counts_from_its_first_version():
    assert not status.outdated(drawing_link(), {"document": "PLMDOC-00009", "version": 0})
    assert status.outdated(drawing_link(), {"document": "PLMDOC-00009", "version": 1})


def test_a_model_with_the_same_content_is_not_newer():
    link = drawing_link(sha256="a")
    assert not status.outdated(link, {"document": "PLMDOC-00009", "version": 1, "sha256": "a"})
    assert status.outdated(link, {"document": "PLMDOC-00009", "version": 2, "sha256": "b"})
    unknown = drawing_link(sha256=None)
    assert status.outdated(unknown, {"document": "PLMDOC-00009", "version": 1, "sha256": None})


def test_a_model_without_a_document_never_makes_a_drawing_old():
    assert not status.outdated(drawing_link(child_document=None), None)


def test_the_stamp_changes_with_any_shown_value_and_not_otherwise():
    first = status.stamp([row(view())])
    assert first == status.stamp([row(view())])
    assert first != status.stamp([row(held())])
    assert first != status.stamp([row(view()), row(None)])


def test_the_same_stamp_gets_no_rows():
    rows = [row(view())]
    full = status.answer(rows, None)
    assert (full["changed"], full["files"]) == (True, rows)
    assert status.answer(rows, full["stamp"]) == {"stamp": full["stamp"], "changed": False, "files": []}
    assert status.answer(rows, "old")["files"] == rows
