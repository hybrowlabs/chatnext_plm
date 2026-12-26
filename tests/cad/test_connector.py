# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The methods the add-in calls."""

import pytest

from chatnext_plm.cad.logic import file_names
from chatnext_plm.cad.logic.addin import CLIENT_ID
from tests.cad.site import ASHA, ME, UniqueValidationError, ValidationError, connector, open_site  # noqa: F401
from tests.cad.stand_in import Row

DOCUMENT, REVISION, FILE, LOCK = "PLM Document", "PLM Item Revision", "PLM CAD File", "PLM CAD Checkout"
HERE = {"computer": "PC-1", "folder": "C:\\Work"}
ELSEWHERE = {"computer": "PC-2", "folder": "C:\\Work"}


@pytest.fixture
def world(connector):  # noqa: F811
    site, api = connector
    site.singles["PLM CAD Settings"] = Row(
        enabled=1,
        lowest_addin_version="1.2.0", default_item_group="Products", default_unit="Nos",
        bom_type="Engineering", max_file_mb=200, step_copy=1, pdf_copy=0,
        library_folders="C:\\Toolbox\n\n D:\\Lib ",
        property_map=[Row(property_name="PartNo", target="part_number", direction="PLM to CAD",
                          applies_to="All", idx=1)])
    return site, api


def part(name="Plate.sldprt", **changed):
    return {"file_name": name, "configurations": [{"configuration": "Default"}], **changed}


def add(api, *files, **where):
    return api.register_files(list(files), **(where or HERE))["files"]


def as_user(site, user):
    site.frappe.session.user = user


def test_only_reads_accept_get(world):
    site, _api = world
    reads = {"get_session": ["GET"], "get_status": ["GET", "POST"], "get_checkin": ["GET"],
             "search": ["GET"], "get_structure": ["GET"], "download": ["GET"]}
    writes = dict.fromkeys(("register_files", "check_out", "undo_check_out", "request_checkin", "plan_checkin",
                            "commit_checkin", "create_manufacturing_bom", "revise"), ["POST"])
    assert site.http == {**reads, **writes}


CALLS = [
    lambda api: api.get_session("9.9.9"), lambda api: api.get_status([]),
    lambda api: api.register_files([], "PC", "C:"), lambda api: api.check_out([], "PC", "C:"),
    lambda api: api.undo_check_out([]), lambda api: api.request_checkin("CAD-1"),
    lambda api: api.plan_checkin({"files": []}), lambda api: api.commit_checkin("1", {}),
    lambda api: api.get_checkin("1"), lambda api: api.create_manufacturing_bom("1"),
    lambda api: api.revise("CAD-1", "PC", "C:"), lambda api: api.search("plate"),
    lambda api: api.get_structure("CAD-1"), lambda api: api.download("CAD-1", "DOC-1", 1),
]


@pytest.mark.parametrize("call", CALLS)
def test_nothing_answers_while_the_connector_is_off(world, call):
    site, api = world
    assert len(CALLS) == len(site.http)
    site.singles["PLM CAD Settings"].enabled = 0
    with pytest.raises(ValidationError, match="switched off"):
        call(api)
    assert "switched off" in site.frappe.local.response["refusal"]


@pytest.mark.parametrize("call", CALLS)
def test_every_method_needs_the_role(world, call):
    site, api = world
    site.roles[ME] = ["PLM Viewer"]
    with pytest.raises(site.frappe.PermissionError):
        call(api)
    assert site.frappe.local.response["refusal"] == "Not permitted"


def test_a_session_tells_the_user_the_settings_and_the_map(world):
    _site, api = world
    session = api.get_session("1.2.0")
    assert (session["user"], session["full_name"], session["roles"]) == (ME, "Mia Engineer", ["PLM Engineer"])
    assert session["settings"] == {
        "bom_type": "Engineering", "max_file_mb": 200, "step_copy": True, "pdf_copy": False,
        "library_folders": ["C:\\Toolbox", "D:\\Lib"]}
    assert session["property_map"] == [{"property_name": "PartNo", "target": "part_number",
                                        "direction": "PLM to CAD", "applies_to": "All"}]


def test_an_old_add_in_gets_no_session_but_a_reason_in_plain_text(world):
    site, api = world
    with pytest.raises(ValidationError):
        api.get_session("1.1.0")
    assert "1.2.0 or newer" in site.frappe.local.response["refusal"]


def test_a_new_part_gets_a_number_a_document_and_a_lock(world):
    site, api = world
    (answer,) = add(api, part(title="Base plate"))
    document = site.table(DOCUMENT)[answer["document"]]
    revision = site.table(REVISION)[answer["configurations"][0]["item_revision"]]
    assert (document.title, document.doc_type, document.checked_out_by) == ("Base plate", "CAD Model", ME)
    assert (revision.title, revision.item_group, revision.stock_uom) == ("Base plate", "Products", "Nos")
    assert [(row.document, row.usage) for row in revision.documents] == [(document.name, "Primary")]
    assert (answer["configurations"][0]["part_number"], answer["version"]) == ("PN-1", 0)
    (lock,) = site.table(LOCK).values()
    assert (lock.document, lock.user, lock.computer, lock.folder) == (document.name, ME, "PC-1", "C:\\Work")


def test_configurations_get_their_own_part_or_share_the_default(world):
    site, api = world
    (answer,) = add(api, part(configurations=[
        {"configuration": "Bent"}, {"configuration": "Default", "is_default": 1},
        {"configuration": "Long", "own_part": 1}]))
    numbers = {row["configuration"]: row["part_number"] for row in answer["configurations"]}
    assert numbers == {"Default": "PN-1", "Bent": "PN-1", "Long": "PN-2"}
    assert [row.title for row in site.table(REVISION).values()] == ["Plate", "Plate (Long)"]


def test_a_drawing_is_linked_to_the_part_of_its_model_even_when_it_is_sent_first(world):
    site, api = world
    drawing, plate = add(api, {"file_name": "Plate.slddrw", "models": ["Plate.sldprt"]}, part())
    assert site.table(DOCUMENT)[drawing["document"]].doc_type == "Drawing"
    assert len(site.names(REVISION)) == 1
    links = site.table(REVISION)[plate["configurations"][0]["item_revision"]].documents
    assert [(row.document, row.usage) for row in links] == [
        (plate["document"], "Primary"), (drawing["document"], "Reference")]


def test_a_drawing_of_a_released_part_is_added_with_a_warning(world):
    site, api = world
    (plate,) = add(api, part())
    revision = site.table(REVISION)[plate["configurations"][0]["item_revision"]]
    revision.state = "Released"
    answer = api.register_files([{"file_name": "Plate.slddrw", "models": ["Plate.sldprt"]}], **HERE)
    assert answer["files"][0]["document"] and len(revision.documents) == 1
    assert "Released" in answer["warnings"][0]


def drawing_of_a_part(site, api):
    (plate,) = add(api, part())
    revision = site.table(REVISION)[plate["configurations"][0]["item_revision"]]

    def register():
        answer = api.register_files([{"file_name": "Plate.slddrw", "models": ["Plate.sldprt"]}], **HERE)
        assert answer["files"][0]["document"]
        assert len(site.table(REVISION)[revision.name].documents) == 1
        return answer["warnings"][0]
    return plate, revision, register


@pytest.mark.parametrize("hide", ["document", "part"])
def test_the_warning_of_a_drawing_does_not_describe_a_hidden_part(world, hide):
    site, api = world
    plate, revision, register = drawing_of_a_part(site, api)
    revision.state = "Released"
    site.hidden.add(plate["document"] if hide == "document" else revision.name)
    warning = register()
    assert "Plate.sldprt" in warning
    assert revision.name not in warning and "Released" not in warning


def test_a_drawing_of_a_part_on_a_submitted_change_is_added_with_a_warning(world):
    site, api = world
    _plate, revision, register = drawing_of_a_part(site, api)
    site.awaiting[revision.name] = {"name": "ECO-7", "state": "Submitted"}
    assert "ECO-7" in register()


def test_a_drawing_of_a_part_that_the_user_only_reads_is_added_with_a_warning(world):
    site, api = world
    _plate, revision, register = drawing_of_a_part(site, api)
    site.read_only.add(revision.name)
    assert "may not change" in register()


def test_a_repeated_request_returns_the_same_records(world):
    site, api = world
    files = [part(), {"file_name": "Plate.slddrw", "models": ["Plate.sldprt"]}]
    first = api.register_files(files, **HERE)
    counts = {doctype: len(site.names(doctype)) for doctype in (DOCUMENT, REVISION, FILE, LOCK)}
    assert api.register_files(files, **HERE) == first
    assert {doctype: len(site.names(doctype)) for doctype in counts} == counts


def test_a_configuration_added_later_joins_the_file(world):
    _site, api = world
    add(api, part())
    (answer,) = add(api, part(configurations=[
        {"configuration": "Default", "is_default": 1}, {"configuration": "Long", "own_part": 1},
        {"configuration": "Bent"}]))
    rows = [(row["configuration"], row["part_number"], row["is_default"]) for row in answer["configurations"]]
    assert rows == [("Default", "PN-1", True), ("Long", "PN-2", False), ("Bent", "PN-1", False)]


def test_a_name_that_is_taken_is_refused(world):
    site, api = world
    add(api, part())
    as_user(site, ASHA)
    with pytest.raises(ValidationError, match="already in PLM"):
        add(api, part("PLATE.sldprt"))


def test_a_name_taken_at_the_same_moment_is_explained(world):
    site, api = world

    def someone_else(_record):
        site._throw("Duplicate", UniqueValidationError)

    site.on_insert[FILE] = someone_else
    with pytest.raises(ValidationError, match="just now by someone else"):
        add(api, part())


def test_nothing_is_written_when_one_file_is_wrong(world):
    site, api = world
    with pytest.raises(ValidationError) as refused:
        add(api, part(), part("Bad.exe"), {"file_name": "Plate.slddrw", "models": ["Gone.sldprt"]})
    assert "Bad.exe" in str(refused.value) and "Gone.sldprt" in str(refused.value)
    assert not site.names(DOCUMENT) and not site.names(FILE)


@pytest.mark.parametrize("missing", ["default_item_group", "default_unit"])
def test_new_parts_wait_for_the_defaults_of_the_administrator(world, missing):
    site, api = world
    site.singles["PLM CAD Settings"][missing] = None
    with pytest.raises(ValidationError, match="administrator"):
        add(api, part())


BOLT = {"file_name": "Bolt.sldprt", "is_library": 1,
        "configurations": [{"configuration": "M6", "item": "BOLT-M6"}]}


def test_a_library_part_stands_for_an_item_and_has_no_lock(world):
    site, api = world
    site.add("Item", name="BOLT-M6")
    (answer,) = add(api, BOLT)
    assert (answer["document"], answer["configurations"][0]["item"]) == (None, "BOLT-M6")
    assert not site.names(DOCUMENT) and not site.names(LOCK)
    as_user(site, ASHA)
    assert add(api, BOLT) == [answer]  # everyone uses the same Toolbox


def test_a_library_part_needs_an_item_that_exists_and_keeps_it(world):
    site, api = world
    with pytest.raises(ValidationError, match="no Item BOLT-M6"):
        add(api, BOLT)
    site.add("Item", name="BOLT-M6")
    site.add("Item", name="BOLT-M8")
    add(api, BOLT)
    with pytest.raises(ValidationError, match="already stands for"):
        add(api, {**BOLT, "configurations": [{"configuration": "M6", "item": "BOLT-M8"}]})


def test_a_file_does_not_change_between_library_and_own_part(world):
    site, api = world
    site.add("Item", name="BOLT-M6")
    add(api, BOLT)
    with pytest.raises(ValidationError, match="is a library part in PLM"):
        add(api, part("Bolt.sldprt"))
    add(api, part())
    with pytest.raises(ValidationError, match="not as a library part"):
        add(api, {**BOLT, "file_name": "Plate.sldprt"})


@pytest.fixture
def free(world):
    """Two files in PLM that nobody holds."""
    site, api = world
    names = [answer["cad_file"] for answer in add(api, part("A.sldprt"), part("B.sldprt"))]
    api.undo_check_out(names)
    assert not site.names(LOCK)
    return site, api, names


def holder(site, name):
    return site.table(DOCUMENT)[site.table(FILE)[name].document].checked_out_by


def test_each_file_has_its_own_result(free):
    site, api, (first, second) = free
    site.table(DOCUMENT)[site.table(FILE)[first].document].state = "Released"
    results = api.check_out([second, first, "CAD-9"], **HERE)
    assert [(row["cad_file"], row["ok"]) for row in results] == [
        (second, True), (first, False), ("CAD-9", False)]
    assert (holder(site, second), holder(site, first)) == (ME, None)
    assert "Revise" in results[1]["message"]
    assert site.messages == []  # the answer carries the refusals


def test_a_refusal_without_a_text_gets_the_reason_that_frappe_kept(free):
    site, api, (first, second) = free
    document = site.table(FILE)[first].document
    site.read_only.add(document)
    (result,) = api.check_out([first], **HERE)
    assert result["message"] == f"You need the 'write' permission on {document}"

    def silent(_record):
        raise site.frappe.PermissionError

    site.on_insert[LOCK] = silent
    results = api.check_out([first, second], **HERE)
    assert "PLM Administrator" in results[1]["message"]  # not the reason of the first file


def test_the_lock_of_another_names_the_person_and_the_computer(free):
    site, api, (first, _second) = free
    as_user(site, ASHA)
    api.check_out([first], **ELSEWHERE)
    as_user(site, ME)
    (result,) = api.check_out([first], **HERE)
    assert result["message"] == "A.sldprt is checked out by Asha Rao on PC-2."
    assert holder(site, first) == ASHA


def test_a_second_check_out_in_the_same_place_is_fine_and_elsewhere_refused(free):
    site, api, (first, _second) = free
    assert [api.check_out([first], **HERE)[0]["ok"] for _ in range(2)] == [True, True]
    assert "PC-1" in api.check_out([first], **ELSEWHERE)[0]["message"]
    assert len(site.names(LOCK)) == 1


def test_a_check_out_from_the_browser_gets_its_place(free):
    site, api, (first, _second) = free
    document = site.table(DOCUMENT)[site.table(FILE)[first].document]
    document.checked_out_by = ME
    assert api.check_out([first], **HERE)[0]["ok"]
    assert [lock.computer for lock in site.table(LOCK).values()] == ["PC-1"]


def test_a_failed_lock_leaves_the_document_free(free):
    site, api, (first, _second) = free
    site.on_insert[LOCK] = lambda _record: site._throw("must be unique", UniqueValidationError)
    assert api.check_out([first], **HERE)[0]["ok"] is False
    assert holder(site, first) is None


def test_a_hidden_file_looks_like_one_that_does_not_exist(free):
    site, api, (first, _second) = free
    site.hidden.add(site.table(FILE)[first].document)
    (hidden, absent) = api.check_out([first, "CAD-9"], **HERE)
    assert hidden["message"].replace(first, "CAD-9") == absent["message"]


def test_undo_follows_the_rule_of_chatnext_plm_and_reads_as_plain_text(free):
    site, api, (first, _second) = free
    api.check_out([first], **HERE)
    as_user(site, ASHA)
    assert api.undo_check_out([first])[0]["message"] == "Only the holder can cancel this check-out"
    as_user(site, ME)
    assert api.undo_check_out([first])[0]["ok"] and holder(site, first) is None


def test_a_library_part_is_never_checked_out(world):
    site, api = world
    site.add("Item", name="BOLT-M6")
    bolt = add(api, BOLT)[0]["cad_file"]
    for (result,) in (api.check_out([bolt], **HERE), api.undo_check_out([bolt])):
        assert "library part" in result["message"]


def test_the_place_is_forgotten_when_the_lock_ends_or_changes_hands(monkeypatch):
    site, checkout = open_site(monkeypatch, "integration.checkout")
    site.add(LOCK, document="DOC-1", user=ME)
    checkout.forget_ended(Row(name="DOC-1", checked_out_by=ME))
    assert len(site.names(LOCK)) == 1
    checkout.forget_ended(Row(name="DOC-2", checked_out_by=None))
    assert len(site.names(LOCK)) == 1
    checkout.forget_ended(Row(name="DOC-1", checked_out_by=None))
    assert not site.names(LOCK)


def statuses(api, *names, **kwargs):
    return api.get_status([{"file_name": name, "sha256": "a" * 64} for name in names], **kwargs)


def test_status_answers_for_known_unknown_and_unusable_names(free):
    site, api, (first, _second) = free
    api.check_out([first], **HERE)
    known, unknown, wrong = statuses(api, "a.SLDPRT", "New.sldprt", "notes.txt")["files"]
    assert known["cad_file"] == first
    assert (known["lock"]["computer"], known["lock"]["name"]) == ("PC-1", "Mia Engineer")
    assert known["configurations"][0]["part_number"] == "PN-1"
    assert unknown == {"file_name": "New.sldprt", "known": False}
    assert wrong["known"] is False


def test_status_sends_no_rows_until_something_changes(free):
    _site, api, (first, _second) = free
    stamp = statuses(api, "A.sldprt")["stamp"]
    assert statuses(api, "A.sldprt", stamp=stamp) == {"stamp": stamp, "changed": False, "files": []}
    api.check_out([first], **HERE)
    assert statuses(api, "A.sldprt", stamp=stamp)["changed"]


def test_status_does_not_describe_a_hidden_document(free):
    site, api, (first, _second) = free
    site.hidden.add(site.table(FILE)[first].document)
    assert statuses(api, "A.sldprt")["files"] == [
        {"file_name": "A.sldprt", "known": True, "readable": False}]


def test_status_finds_the_version_of_the_local_file(free):
    site, api, (first, _second) = free
    document = site.table(FILE)[first].document
    site.table(DOCUMENT)[document].version = 2
    for version, sha256 in ((1, "a" * 64), (2, "b" * 64)):
        site.add("PLM Document Version", parent=document, version=version, sha256=sha256)
    (row,) = statuses(api, "A.sldprt")["files"]
    assert (row["version"], row["local_version"]) == (2, 1)


def test_status_marks_a_drawing_whose_model_moved_on(world):
    site, api = world
    plate, drawing = add(api, part(), {"file_name": "Plate.slddrw", "models": ["Plate.sldprt"]})
    site.table(DOCUMENT)[drawing["document"]].version = 1
    site.table(DOCUMENT)[plate["document"]].version = 1
    site.add("PLM CAD Reference", parent_file=drawing["cad_file"], parent_document=drawing["document"],
             parent_version=1, child_file=plate["cad_file"], child_document=plate["document"],
             child_version=1, kind="Drawing Model")
    assert not statuses(api, "Plate.slddrw")["files"][0]["outdated"]
    site.table(DOCUMENT)[plate["document"]].version = 2
    assert statuses(api, "Plate.slddrw")["files"][0]["outdated"]
    site.table(DOCUMENT)[drawing["document"]].version = 2  # the link belongs to version 1
    assert not statuses(api, "Plate.slddrw")["files"][0]["outdated"]


@pytest.mark.parametrize("files", ["A", [{"file_name": 3}], [{"file_name": "A.sldprt", "sha256": {}}]])
def test_status_takes_only_names_and_hashes(world, files):
    with pytest.raises(ValidationError):
        world[1].get_status(files)


@pytest.fixture
def held(free):
    """The first file is checked out by Asha. I am signed in."""
    site, api, (first, second) = free
    as_user(site, ASHA)
    api.check_out([first], **ELSEWHERE)
    as_user(site, ME)
    site.table(FILE)[first].file_name = "A&B.sldprt"
    return site, api, first, second


def test_the_holder_is_asked_once_with_a_name_and_a_message(held):
    site, api, first, _second = held
    assert api.request_checkin(first, "Need it <today>") == {"sent": True}
    assert api.request_checkin(first, "Again") == {"sent": False}
    (sent,) = site.table("Notification Log").values()
    assert (sent.for_user, sent.from_user, sent.type, sent.document_type) == (ASHA, ME, "Alert", DOCUMENT)
    assert "Mia Engineer" in sent.subject and "A&amp;B.sldprt" in sent.subject
    assert sent.email_content == "Need it &lt;today&gt;"


def test_a_new_check_out_can_be_asked_for_again(held):
    site, api, first, _second = held
    assert api.request_checkin(first)["sent"]
    assert not api.request_checkin(first)["sent"]
    site.table(DOCUMENT)[site.table(FILE)[first].document].checked_out_on = "2026-12-26 11:00:00"
    assert api.request_checkin(first)["sent"]


def test_a_request_needs_someone_else_who_holds_the_file(held):
    site, api, first, second = held
    with pytest.raises(ValidationError, match="not checked out"):
        api.request_checkin(second)
    as_user(site, ASHA)
    with pytest.raises(ValidationError, match="You hold"):
        api.request_checkin(first)


def test_a_holder_who_gets_no_notifications_is_named(held):
    site, api, first, _second = held
    site.add("Notification Settings", name=ASHA, enabled=0)
    with pytest.raises(ValidationError, match="Asha Rao gets no notifications"):
        api.request_checkin(first)
    site.table("Notification Settings").clear()
    site.table("User")[ASHA].enabled = 0
    with pytest.raises(ValidationError, match="Asha Rao gets no notifications"):
        api.request_checkin(first)


@pytest.mark.parametrize("message", ["x" * 501, ["hello"]])
def test_a_message_is_a_short_text(held, message):
    _site, api, first, _second = held
    with pytest.raises(ValidationError, match="500"):
        api.request_checkin(first, message)


def test_the_sign_in_client_is_made_once_and_removed_with_its_tokens(monkeypatch):
    site, sign_in = open_site(monkeypatch, "sign_in")
    sign_in.allow()
    sign_in.allow()
    assert site.names("OAuth Client") == [CLIENT_ID]
    site.add("OAuth Bearer Token", client=CLIENT_ID)
    site.add("OAuth Bearer Token", client="another")
    sign_in.stop()
    assert not site.names("OAuth Client")
    assert [token.client for token in site.table("OAuth Bearer Token").values()] == ["another"]


def test_the_keys_of_the_stand_in_are_those_of_the_app(world):
    site, api = world
    (answer,) = add(api, part())
    assert site.table(FILE)[answer["cad_file"]].file_key == file_names.key("plate.SLDPRT")
