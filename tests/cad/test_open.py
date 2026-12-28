# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Search, structure and download: what the add-in needs to open a file from PLM."""

import hashlib
import sys
import types

import pytest

from tests.cad.site import ASHA, ValidationError
from tests.cad.test_checkin import ID, OTHER_ID, World

DOCUMENT, REFERENCE, LOG = "PLM Document", "PLM CAD Reference", "PLM Document Download Log"


class Response:
    def __init__(self, chunks, **kwargs):
        self.body, self.headers = b"".join(chunks), Headers()


class Headers(dict):
    def add(self, key, value, **params):
        self[key] = params or value


@pytest.fixture
def world(monkeypatch, tmp_path):
    werkzeug = types.ModuleType("werkzeug.wrappers")
    werkzeug.Response = Response
    monkeypatch.setitem(sys.modules, "werkzeug", types.ModuleType("werkzeug"))
    monkeypatch.setitem(sys.modules, "werkzeug.wrappers", werkzeug)
    world = World(monkeypatch)
    world.site.folder = tmp_path
    return world


def store(world, *files, request_id=ID):
    answer = world.store(*files, request_id=request_id)
    assert answer["status"] == "Done", answer["error"]


@pytest.fixture
def stored(world):
    """A frame with a plate, and a drawing of the plate. Then the plate gets a second version."""
    store(world, world.file(world.frame, children=[world.use(world.plate)]), world.file(world.plate),
          world.file(world.drawing, children=[world.use(world.plate, "Drawing Model", configuration="")]))
    world.api.check_out([world.plate["cad_file"]], "PC-1", "C:\\Work")
    store(world, world.file(world.plate, base=1, content="two"), request_id=OTHER_ID)
    return world


def versions(answer):
    return {row["file_name"]: row["version"] for row in answer["files"]}


def test_the_latest_version_of_every_file_is_listed(stored):
    answer = stored.api.get_structure(stored.frame["cad_file"])
    assert versions(answer) == {stored.frame["file_name"]: 1, stored.plate["file_name"]: 2}
    assert answer["warnings"] == []
    plate = answer["files"][1]
    assert plate == {
        "cad_file": stored.plate["cad_file"], "file_name": stored.plate["file_name"], "cad_type": "Part",
        "is_library": False, "document": stored.plate["document"], "state": "Draft", "version": 2,
        "sha256": hashlib.sha256(b"two").hexdigest(), "file_size": 3}


def test_a_saved_assembly_keeps_its_versions(stored):
    answer = stored.api.get_structure(stored.frame["cad_file"], "as_saved")
    assert versions(answer) == {stored.frame["file_name"]: 1, stored.plate["file_name"]: 1}


def test_a_drawing_brings_its_model(stored):
    assert versions(stored.api.get_structure(stored.drawing["cad_file"])) == {
        stored.drawing["file_name"]: 1, stored.plate["file_name"]: 2}


def test_an_earlier_version_can_be_listed(stored):
    answer = stored.api.get_structure(stored.plate["cad_file"], "as_saved", version="1")
    assert versions(answer) == {stored.plate["file_name"]: 1}


def test_an_external_reference_is_not_followed(world):
    store(world, world.file(world.frame, children=[world.use(world.plate)]),
          world.file(world.plate, children=[world.use(world.frame, "External")]))
    assert list(versions(world.api.get_structure(world.plate["cad_file"]))) == [world.plate["file_name"]]


def test_a_file_that_may_not_be_read_is_counted_and_not_named(stored):
    stored.site.hidden.add(stored.plate["document"])
    for mode in ("latest", "as_saved"):
        answer = stored.api.get_structure(stored.frame["cad_file"], mode)
        assert versions(answer) == {stored.frame["file_name"]: 1}
        assert answer["warnings"] == ["1 files are left out, because you may not read them."]


def test_a_library_part_is_listed_without_a_version(world):
    world.site.add("Item", name="BOLT")
    (bolt,) = world.api.register_files([{
        "file_name": "Bolt.sldprt", "is_library": True,
        "configurations": [{"configuration": "Default", "item": "BOLT"}]}], "PC-1", "C:\\Work")["files"]
    store(world, world.file(world.frame, children=[world.use(bolt)]))
    row = world.api.get_structure(world.frame["cad_file"])["files"][1]
    assert (row["file_name"], row["is_library"], row["document"], row["sha256"]) == ("Bolt.sldprt", True, None, None)
    with pytest.raises(ValidationError, match="library part"):
        world.api.get_structure(bolt["cad_file"])


def test_an_assembly_from_the_browser_warns_that_its_files_are_unknown(stored):
    stored.api.check_out([stored.frame["cad_file"]], "PC-1", "C:\\Work")
    document = stored.site.frappe.get_doc(DOCUMENT, stored.frame["document"])
    document.check_in(stored.site.upload("from the browser", stored.frame["file_name"])["file_url"])
    answer = stored.api.get_structure(stored.frame["cad_file"])
    assert versions(answer) == {stored.frame["file_name"]: 2}
    (warning,) = answer["warnings"]
    assert f"version 2 of {stored.frame['file_name']}" in warning
    assert stored.api.get_structure(stored.frame["cad_file"], "as_saved", version=1)["warnings"] == []


def test_an_assembly_further_down_warns_as_well(world):
    (cell,) = world.api.register_files(
        [{"file_name": "Cell.sldasm", "configurations": [{"configuration": "Default"}]}], "PC-1", "C:\\Work")["files"]
    store(world, world.file(cell, children=[world.use(world.frame)]), world.file(world.frame))
    (warning,) = world.api.get_structure(cell["cad_file"])["warnings"]
    assert f"version 1 of {world.frame['file_name']}" in warning


def test_a_file_without_a_version_cannot_be_opened(world):
    with pytest.raises(ValidationError, match="not been checked in yet"):
        world.api.get_structure(world.plate["cad_file"])


@pytest.mark.parametrize("wrong", [{"mode": "newest"}, {"mode": "as_saved", "version": "x"},
                                   {"mode": "as_saved", "version": 0.5}, {"mode": "as_saved", "document": "DOC-9"}])
def test_a_wrong_question_is_refused(stored, wrong):
    with pytest.raises(ValidationError):
        stored.api.get_structure(stored.frame["cad_file"], **wrong)


def test_a_download_has_the_original_bytes_and_name_and_is_logged(stored):
    response = stored.api.download(stored.plate["cad_file"], stored.plate["document"], "2")
    assert response.body == b"two"
    assert response.headers["Content-Disposition"] == {"filename": stored.plate["file_name"]}
    (row,) = stored.site.table(LOG).values()
    assert (row.document, row.version, row.file_size, row.watermarked) == (stored.plate["document"], 2, 3, 0)
    assert stored.site.frappe.local.flags.commit


@pytest.mark.parametrize("version", [0, "", "0", None, "x"])
def test_a_download_names_its_version(stored, version):
    with pytest.raises(ValidationError, match="whole number"):
        stored.api.download(stored.plate["cad_file"], stored.plate["document"], version)
    assert stored.site.table(LOG) == {}


def test_a_changed_file_is_never_sent(stored):
    stored.site.hooks["plm_document_download_transformers"] = [lambda document, name, content: content + b"!"]
    with pytest.raises(ValidationError, match="not sent"):
        stored.api.download(stored.plate["cad_file"], stored.plate["document"], 2)
    assert stored.site.table(LOG) == {}
    stored.site.hooks["plm_document_download_transformers"] = [lambda document, name, content: content]
    assert stored.api.download(stored.plate["cad_file"], stored.plate["document"], 2).body == b"two"


def test_a_document_is_downloaded_only_through_its_own_file(stored):
    with pytest.raises(ValidationError, match="does not belong"):
        stored.api.download(stored.plate["cad_file"], stored.frame["document"], 1)


def test_the_version_before_a_revision_still_belongs_to_the_file(stored):
    old = stored.plate["document"]
    new = stored.site.add(DOCUMENT, supersedes=old, version=0, state="Draft")
    stored.site.table("PLM CAD File")[stored.plate["cad_file"]].document = new.name
    assert stored.api.download(stored.plate["cad_file"], old, 2).body == b"two"


def test_a_version_that_is_another_kind_of_file_is_refused(world):
    document = world.site.frappe.get_doc(DOCUMENT, world.plate["document"])
    document.check_in(world.site.upload("text", "notes.pdf")["file_url"])
    with pytest.raises(ValidationError, match="not a SolidWorks file"):
        world.api.download(world.plate["cad_file"], world.plate["document"], 1)


def test_a_hidden_file_is_not_found(stored):
    stored.site.hidden.add(stored.plate["document"])
    stored.site.frappe.session.user = ASHA
    for call in (lambda: stored.api.get_structure(stored.plate["cad_file"]),
                 lambda: stored.api.download(stored.plate["cad_file"], stored.plate["document"], 1)):
        with pytest.raises(ValidationError, match="There is no CAD file"):
            call()


def test_search_finds_by_name_title_and_part_number(world):
    for text in ("plat", world.plate["configurations"][0]["part_number"]):
        rows = world.api.search(text)["files"]
        assert world.plate["cad_file"] in [row["cad_file"] for row in rows]
    world.site.table(DOCUMENT)[world.plate["document"]].title = "Cover sheet"
    (row,) = world.api.search(" cover SHEET ")["files"]
    assert (row["cad_file"], row["title"]) == (world.plate["cad_file"], "Cover sheet")


def test_search_gives_one_page_at_a_time(world, monkeypatch):
    monkeypatch.setattr(sys.modules["chatnext_plm.cad.integration.search"], "PAGE", 2)
    first, second = world.api.search(".sld"), world.api.search(".sld", "2")
    assert (len(first["files"]), first["more"], len(second["files"]), second["more"]) == (2, True, 1, False)


@pytest.mark.parametrize("text, page", [("a", 1), ("", 1), (None, 1), ("plate", 0), ("plate", "x")])
def test_a_search_needs_a_text_and_a_page(world, text, page):
    with pytest.raises(ValidationError):
        world.api.search(text, page)
