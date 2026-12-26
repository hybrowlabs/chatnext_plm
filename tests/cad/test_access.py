# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A document that is hidden from a user stays hidden in every CAD record."""

import pytest

from tests.cad.stand_in import Row, load

USER = "viewer@example.com"
ACCESS = "chatnext_plm.cad.access"


@pytest.fixture
def world(monkeypatch):
    stand_in, access = load(monkeypatch, ACCESS)
    stand_in.readable[USER] = {"DOC-1", "DOC-2"}
    return stand_in, access


@pytest.mark.parametrize(("document", "seen"), [("DOC-1", True), ("DOC-9", False)])
def test_a_file_and_a_lock_follow_their_document(world, document, seen):
    _stand_in, access = world
    for doctype in ("PLM CAD File", "PLM CAD Checkout"):
        assert access.may_read(Row(doctype=doctype, document=document), "read", USER) is seen


def test_a_library_file_has_no_document_to_hide(world):
    assert world[1].may_read(Row(doctype="PLM CAD File", document=None, is_library=1), "read", USER) is True


@pytest.mark.parametrize(
    ("parent", "child", "seen"),
    [("DOC-1", "DOC-2", True), ("DOC-9", "DOC-1", False), ("DOC-1", "DOC-9", False), ("DOC-1", None, True)],
)
def test_a_link_is_hidden_when_either_end_is(world, parent, child, seen):
    row = Row(doctype="PLM CAD Reference", parent_document=parent, child_document=child)
    assert world[1].may_read(row, "read", USER) is seen


def test_the_session_user_is_the_default(world):
    stand_in, access = world
    stand_in.readable["engineer@example.com"] = {"DOC-9"}
    assert access.may_read(Row(doctype="PLM CAD File", document="DOC-9"), "read") is True


def test_lists_hide_the_same_records(world):
    access = world[1]
    documents = f"SELECT name FROM documents_of('{USER}')"
    assert access.file_query(USER) == (
        f"(ifnull(`tabPLM CAD File`.`document`, '') = '' or `tabPLM CAD File`.`document` in ({documents}))")
    parent, child = (f"`tabPLM CAD Reference`.`{field}`" for field in ("parent_document", "child_document"))
    assert access.reference_query(USER) == (
        f"(ifnull({parent}, '') = '' or {parent} in ({documents}))"
        f" and (ifnull({child}, '') = '' or {child} in ({documents}))")
    assert "`tabPLM CAD Checkout`.`document`" in access.checkout_query(USER)


def test_lists_are_empty_without_a_right_to_read_documents(world):
    stand_in, access = world
    stand_in.no_document_role.add(USER)
    assert access.file_query(USER) == access.reference_query(USER) == access.checkout_query(USER) == "1=0"


def test_administrator_is_not_limited(world):
    access = world[1]
    assert access.may_read(Row(doctype="PLM CAD File", document="DOC-9"), "read", "Administrator") is True
    assert access.file_query("Administrator") == access.checkin_query("Administrator") == ""


@pytest.mark.parametrize(
    ("role", "seen"),
    [("PLM Engineer", False), ("PLM Manager", True), ("PLM Administrator", True), ("System Manager", True)],
)
def test_a_check_in_names_files_so_only_its_owner_and_managers_see_it(world, role, seen):
    stand_in, access = world
    stand_in.roles[USER] = [role]
    assert access.may_read_checkin(Row(owner="other@example.com"), "read", USER) is seen
    assert access.may_read_checkin(Row(owner=USER), "read", USER) is True
    assert (access.checkin_query(USER) == "") is seen
    if not seen:
        assert access.checkin_query(USER) == f"`tabPLM CAD Check-in`.`owner` = '{USER}'"


def test_every_server_written_record_has_both_hooks():
    from chatnext_plm import hooks

    names = {"PLM CAD File", "PLM CAD Reference", "PLM CAD Checkout", "PLM CAD Check-in"}
    assert names <= set(hooks.has_permission) and names <= set(hooks.permission_query_conditions)
