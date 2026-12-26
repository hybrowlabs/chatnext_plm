# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""One check-in is stored completely or not at all."""

import json

import pytest

from chatnext_plm.cad.logic.settings import DEFAULT_MAP
from tests.cad.site import ASHA, ME, ValidationError, open_site
from tests.cad.stand_in import Row
from tests.cad.test_connector import DOCUMENT, FILE, HERE, LOCK, REVISION, as_user, part

REFERENCE, CHECKIN = "PLM CAD Reference", "PLM CAD Check-in"
ID = "0b6f6c1e-3f0e-4c69-9a39-5a1f6a3b2c11"
OTHER_ID = "1b6f6c1e-3f0e-4c69-9a39-5a1f6a3b2c11"


class World:
    """An assembly with a plate and a drawing, all new and checked out to me."""

    def __init__(self, monkeypatch):
        self.site, self.api, self.queue = open_site(monkeypatch, "api.connector", "integration.checkin_queue")
        self.settings = self.site.singles["PLM CAD Settings"] = Row(
            enabled=1,
            default_item_group="Products", default_unit="Nos", max_file_mb=200,
            property_map=[ChildOfSettings(row) for row in DEFAULT_MAP])
        plate, frame, drawing = self.api.register_files(
            [part("Plate.sldprt"), part("Frame.sldasm"),
             {"file_name": "Plate.slddrw", "models": ["Plate.sldprt"]}], **HERE)["files"]
        self.plate, self.frame, self.drawing = plate, frame, drawing

    def file(self, cad, content="one", base=0, **changed):
        return {"cad_file": cad["cad_file"], "file_name": cad["file_name"], "base_version": base,
                **self.site.upload(content, cad["file_name"]), **changed}

    def use(self, cad, kind="Component", **changed):
        return {"cad_file": cad["cad_file"], "kind": kind, "configuration": "Default", "qty": 1, **changed}

    def send(self, *files, request_id=ID):
        text = json.dumps({"schema": 1, "comment": "Longer", "files": list(files)})
        return self.api.commit_checkin(request_id, text)

    def store(self, *files, request_id=ID):
        """Send a check-in, run its job, and return the answer the add-in polls."""
        name = self.send(*files, request_id=request_id)["name"]
        self.queue.run(name)
        return self.api.get_checkin(name)

    def refused(self, *files):
        answer = self.store(*files)
        assert answer["status"] == "Failed", answer
        assert (answer["versions"], self.versions()) == ({}, [0, 0, 0])
        assert self.site.table(REFERENCE) == {}
        return answer["error"]

    def document(self, cad):
        return self.site.table(DOCUMENT)[cad["document"]]

    def versions(self):
        return [self.document(cad).version for cad in (self.plate, self.frame, self.drawing)]

    def revision(self, cad):
        return self.site.table(REVISION)[cad["configurations"][0]["item_revision"]]


class ChildOfSettings(Row):
    def __getitem__(self, field):
        raise TypeError("a child row of a document is not subscriptable")


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch)


def test_an_assembly_is_stored_with_its_links(world):
    answer = world.store(
        world.file(world.frame, children=[world.use(world.plate, qty=4), world.use(world.plate, qty=2)]),
        world.file(world.drawing, children=[world.use(world.plate, "Drawing Model", configuration="")]),
        world.file(world.plate))
    names = [world.plate["cad_file"], world.frame["cad_file"], world.drawing["cad_file"]]
    assert answer == {"name": answer["name"], "status": "Done", "error": None, "boms": {},
                      "versions": dict.fromkeys(names, 1), "warnings": []}
    assert [document.versions[-1].comment for document in world.site.table(DOCUMENT).values()] == ["Longer"] * 3
    links = [(row.parent_document, row.parent_version, row.child_document, row.child_version, row.kind)
             for row in world.site.table(REFERENCE).values()]
    plate = world.plate["document"]
    assert sorted(links) == sorted([(world.frame["document"], 1, plate, 1, "Component"),
                                    (world.drawing["document"], 1, plate, 1, "Drawing Model")])


def test_a_failure_in_the_middle_leaves_no_version_of_any_file(world):
    damaged = world.file(world.frame, sha256="a" * 64, children=[world.use(world.plate)])
    error = world.refused(world.file(world.plate, properties={"Description": "New"}), damaged)
    assert "Frame.sldasm was damaged during upload" in error
    assert world.document(world.plate).checked_out_by == ME
    assert world.revision(world.plate).title == "Plate"


def test_an_unexpected_error_is_logged_and_not_shown(world, monkeypatch):
    monkeypatch.setattr("tests.cad.site.Record.check_in", lambda *args: 1 / 0)
    error = world.refused(world.file(world.plate))
    assert "zero" not in error and "Nothing was saved" in error
    assert len(world.site.errors) == 1


def test_a_deadlock_is_left_to_the_job_queue_which_tries_again(world, monkeypatch):
    def deadlock(*args):
        raise world.site.frappe.QueryDeadlockError
    monkeypatch.setattr("tests.cad.site.Record.check_in", deadlock)
    name = world.send(world.file(world.plate))["name"]
    with pytest.raises(world.site.frappe.QueryDeadlockError):
        world.queue.run(name)
    assert world.api.get_checkin(name)["status"] == "Queued"


def test_the_same_request_makes_one_set_of_versions(world):
    file = world.file(world.plate)
    first = world.store(file)
    assert world.send(file) == first
    world.queue.run(first["name"])  # the queue may deliver a job twice
    assert (world.versions(), len(world.site.names(CHECKIN))) == ([1, 0, 0], 1)


def test_two_equal_requests_at_once_make_one_job(world):
    """The second one looks before the first is stored, and then meets the unique ID."""
    file = world.file(world.plate)
    world.site.on_insert[CHECKIN] = lambda record: world.site.add_elsewhere(
        CHECKIN, name="first", request_id=ID, owner=ME, status="Queued")
    assert world.send(file)["name"] == "first"
    assert world.site.names(CHECKIN) == ["first"]


def test_a_waiting_request_is_queued_again_when_it_is_repeated(world):
    file = world.file(world.plate)
    first = world.send(file)
    assert (first["status"], world.send(file)["name"]) == ("Queued", first["name"])
    jobs = world.site.jobs
    assert len(jobs) == 2 and jobs[0] == jobs[1]
    assert jobs[0]["enqueue_after_commit"] and jobs[0]["deduplicate"] and first["name"] in jobs[0]["job_id"]


def test_the_request_id_of_another_user_is_refused_and_tells_nothing(world):
    first = world.send(world.file(world.plate))
    as_user(world.site, ASHA)
    with pytest.raises(ValidationError, match="new request ID"):
        world.send(world.file(world.plate))
    with pytest.raises(ValidationError, match="There is no check-in"):
        world.api.get_checkin(first["name"])


@pytest.mark.parametrize("request_id, files", [("1", None), (ID, [])])
def test_a_wrong_request_is_refused_before_it_is_queued(world, request_id, files):
    with pytest.raises(ValidationError):
        world.send(*([world.file(world.plate)] if files is None else files), request_id=request_id)
    assert world.site.names(CHECKIN) == []


def test_not_even_a_manager_checks_in_over_the_lock_of_another(world):
    as_user(world.site, ASHA)
    world.site.roles[ASHA] = ["PLM Engineer", "PLM Manager"]
    error = world.refused(world.file(world.plate))
    assert "Plate.sldprt is checked out by Mia Engineer on PC-1" in error


def test_a_file_must_be_checked_out_and_draft(world):
    world.api.undo_check_out([world.plate["cad_file"]])
    assert "Check it out first" in world.refused(world.file(world.plate))
    world.document(world.frame).state = "Released"
    answer = world.store(world.file(world.frame), request_id=OTHER_ID)
    assert "Revise it first" in answer["error"]


def test_a_check_in_based_on_an_old_version_is_refused(world):
    world.store(world.file(world.plate))
    world.api.check_out([world.plate["cad_file"]], **HERE)
    answer = world.store(world.file(world.plate, "two"), request_id=OTHER_ID)
    assert "based on version 0" in answer["error"] and "Get the latest version" in answer["error"]
    assert world.versions() == [1, 0, 0]


def test_every_refused_file_is_named_at_once(world):
    world.api.undo_check_out([world.plate["cad_file"], world.frame["cad_file"]])
    error = world.refused(world.file(world.plate), world.file(world.frame))
    assert "Plate.sldprt" in error and "Frame.sldasm" in error


def test_documents_are_locked_in_one_order(world):
    """Two check-ins with the same files must wait for each other, not block each other."""
    name = world.send(world.file(world.frame), world.file(world.plate))["name"]
    world.site.locked.clear()
    world.queue.run(name)
    locked = [name for doctype, name in world.site.locked if doctype == DOCUMENT]
    assert locked[:2] == sorted([world.plate["document"], world.frame["document"]])


def test_a_file_kept_checked_out_keeps_its_place(world):
    world.store(world.file(world.plate, keep_checked_out=True), world.file(world.frame))
    assert (world.document(world.plate).version, world.document(world.plate).checked_out_by) == (1, ME)
    assert world.document(world.frame).checked_out_by is None
    locks = {row.document: (row.user, row.computer, row.folder) for row in world.site.table(LOCK).values()}
    assert locks[world.plate["document"]] == (ME, "PC-1", "C:\\Work")
    assert world.frame["document"] not in locks


def test_an_unchanged_component_is_linked_with_its_stored_version(world):
    world.store(world.file(world.plate))
    child = world.use(world.plate, version=1)
    world.store(world.file(world.frame, children=[child]), request_id=OTHER_ID)
    (link,) = world.site.table(REFERENCE).values()
    assert (link.child_version, link.configuration) == (1, "Default")


def test_an_excluded_component_and_a_library_part_are_linked(world):
    bolt = world.site.add(FILE, name="BOLT", file_name="Bolt.sldprt", is_library=1, document=None,
                          cad_type="Part", configurations=[Row(configuration="M6", item="B")])
    answer = world.store(world.file(world.plate), world.file(world.frame, children=[
        world.use(world.plate, excluded=True), world.use({"cad_file": bolt.name}, configuration="m6")]))
    assert answer["status"] == "Done", answer
    assert {row.child_file for row in world.site.table(REFERENCE).values()} == {
        world.plate["cad_file"], "BOLT"}


@pytest.mark.parametrize("child, reason", [
    ({}, "name its stored version"), ({"version": 1}, "has no version 1"),
    ({"version": 1, "cad_file": "CAD-9"}, "There is no CAD file CAD-9"),
])
def test_a_link_needs_a_stored_version(world, child, reason):
    assert reason in world.refused(world.file(world.frame, children=[{**world.use(world.plate), **child}]))


def test_a_component_uses_a_configuration_that_plm_knows(world):
    child = world.use(world.plate, configuration="Long")
    error = world.refused(world.file(world.plate), world.file(world.frame, children=[child]))
    assert "Long" in error and "Plate.sldprt" in error


def test_the_part_must_be_the_one_in_plm(world):
    other = world.frame["configurations"][0]["item_revision"]
    assert "is not a part of" in world.refused(world.file(world.plate, item_revision=other))


def test_the_upload_must_be_the_same_kind_of_file_and_not_too_large(world):
    wrong = world.file(world.plate, **world.site.upload("one", "Plate.pdf"))
    assert "Plate.sldprt" in world.refused(wrong)
    large = world.file(world.plate, **world.site.upload("one", "Plate.sldprt", size=201 * 1024 * 1024))
    assert "200 MB" in world.store(large, request_id=OTHER_ID)["error"]


def test_a_hidden_file_cannot_be_told_from_a_missing_one(world):
    file = world.file(world.plate)
    world.site.hidden.add(world.plate["document"])
    assert world.refused(file) == f"There is no CAD file {world.plate['cad_file']}."


def test_properties_fill_the_part(world):
    answer = world.store(world.file(world.plate, properties={
        "Description": "Base plate", "Weight": "1250 g", "PartNo": "PN-1", "Revision": "A"}))
    assert answer["warnings"] == []
    assert (world.revision(world.plate).title, world.revision(world.plate).mass_kg) == ("Base plate", 1.25)


def test_a_wrong_property_warns_and_does_not_stop(world):
    answer = world.store(world.file(world.plate, properties={
        "Weight": "12,4", "PartNo": "X", "Revision": "A"}))
    weight, number = answer["warnings"]
    assert "12,4" in weight and "PartNo" in number and "PN-1" in number
    assert (world.versions(), world.revision(world.plate).part_number) == ([1, 0, 0], "PN-1")


def test_a_released_part_is_not_changed_by_its_file(world):
    world.revision(world.plate).state = "Released"
    same = world.store(world.file(world.plate, properties={
        "Description": "Plate", "PartNo": "PN-1", "Revision": "A"}))
    assert same["warnings"] == []
    world.api.check_out([world.plate["cad_file"]], **HERE)
    (warning,) = world.store(world.file(world.plate, "two", 1, properties={
        "Description": "New", "PartNo": "PN-1", "Revision": "A"}), request_id=OTHER_ID)["warnings"]
    assert "Released" in warning and world.revision(world.plate).title == "Plate"


CHANGED = {"Description": "New", "PartNo": "PN-1", "Revision": "A"}


def test_a_hidden_part_is_not_described_in_a_warning(world):
    revision = world.revision(world.plate)
    revision.state = "Released"
    world.site.hidden.add(revision.name)
    answer = world.store(world.file(world.plate, properties={"PartNo": "x", "Description": "New"}))
    (warning,) = answer["warnings"]
    assert answer["status"] == "Done" and "Plate.sldprt" in warning and "may not see" in warning
    assert not [text for text in ("PN-1", revision.name, "Released") if text in warning]


def test_a_part_on_a_submitted_change_does_not_stop_the_check_in(world):
    world.site.awaiting[world.revision(world.plate).name] = {"name": "ECO-7", "state": "Submitted"}
    answer = world.store(world.file(world.plate, properties=CHANGED), world.file(world.frame))
    (warning,) = answer["warnings"]
    assert "ECO-7" in warning and world.revision(world.plate).title == "Plate"
    assert world.versions() == [1, 1, 0]


def test_a_part_that_the_user_only_reads_does_not_stop_the_check_in(world):
    world.site.read_only.add(world.revision(world.plate).name)
    answer = world.store(world.file(world.plate, properties=CHANGED))
    (warning,) = answer["warnings"]
    assert "may not change" in warning and world.revision(world.plate).title == "Plate"
    assert world.versions() == [1, 0, 0]


def test_the_same_weight_is_not_a_change_the_next_time(world):
    same = {"Weight": "12.345 lb", "PartNo": "PN-1", "Revision": "A"}
    world.store(world.file(world.plate, properties=same))
    assert world.revision(world.plate).mass_kg == 5.599597808  # as a Float column stores it
    world.revision(world.plate).state = "Released"
    world.api.check_out([world.plate["cad_file"]], **HERE)
    answer = world.store(world.file(world.plate, "two", 1, properties=same), request_id=OTHER_ID)
    assert (answer["status"], answer["warnings"]) == ("Done", [])


def test_a_repeated_request_does_not_wait_for_the_running_job(world):
    """The job holds the lock on its record until everything is stored."""
    file = world.file(world.plate)
    world.send(file)
    world.site.locked.clear()
    world.send(file)
    assert CHECKIN not in [doctype for doctype, _key in world.site.locked]


def test_class_attributes_get_the_type_of_their_class(world):
    names = {"Pitch": "Float", "Holes": "Int", "Coated": "Check", "Grade": "Select", "Note": "Data"}
    world.settings.property_map = [ChildOfSettings(
        property_name=name, target=f"class_attributes.{name}", direction="CAD to PLM", applies_to="All")
        for name in (*names, "Gone")]
    world.site.schemas["Plates"] = [
        Row(attribute_name=name, attribute_type=kind, options="8.8\n10.9") for name, kind in names.items()]
    world.revision(world.plate).update(part_class="Plates", class_attributes='{"Old": "x", "Note": "y"}')
    answer = world.store(world.file(world.plate, properties={
        "Pitch": "1.25", "Holes": "four", "Coated": "Yes", "Grade": "8.8", "Note": "ok", "Gone": "1"}))
    assert json.loads(world.revision(world.plate).class_attributes) == {
        "Old": "x", "Pitch": 1.25, "Coated": 1, "Grade": "8.8", "Note": "ok"}
    assert len(answer["warnings"]) == 2
    assert "Holes" in answer["warnings"][0] and "Gone" in answer["warnings"][1]


def test_a_drawing_that_falls_behind_its_model_is_named(world):
    model = world.use(world.plate, "Drawing Model", configuration="")
    world.store(world.file(world.plate), world.file(world.drawing, children=[model]))
    world.api.check_out([world.plate["cad_file"]], **HERE)
    (warning,) = world.store(world.file(world.plate, "two", 1), request_id=OTHER_ID)["warnings"]
    assert "Plate.slddrw" in warning and "older than its model" in warning
