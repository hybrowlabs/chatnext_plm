# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The record types: fields, links and the rights of every PLM role."""

import json
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[2] / "chatnext_plm" / "chatnext_plm" / "doctype"
READERS = {"PLM Engineer", "PLM Approver", "PLM Manager", "PLM Viewer", "PLM Planner",
           "PLM Quality Manager", "PLM Document Controller", "PLM Administrator", "System Manager"}
# Never a reader: the supplier role sees only what is shared, the sync role only what it writes.
OUTSIDE = {"PLM Supplier", "PLM Sync", "All", "Guest", "Desk User"}
SERVER_WRITTEN = ("PLM CAD File", "PLM CAD Reference", "PLM CAD Checkout", "PLM CAD Check-in")
CHILDREN = ("PLM CAD Configuration", "PLM CAD Property Map")
RIGHTS = {"read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export", "import",
          "print", "email", "share", "select"}


def load():
    found = {}
    for path in FOLDER.glob("plm_cad_*/*.json"):
        doctype = json.loads(path.read_text(encoding="utf-8"))
        assert path.stem == path.parent.name == scrub(doctype["name"])
        found[doctype["name"]] = doctype
    return found


def scrub(name):
    return name.lower().replace(" ", "_").replace("-", "_")


DOCTYPES = load()


def fields(doctype):
    return {field["fieldname"]: field for field in DOCTYPES[doctype]["fields"]}


def rights(doctype):
    rows = DOCTYPES[doctype]["permissions"]
    return {row["role"]: {right for right in RIGHTS if row.get(right)}
            for row in rows if not row.get("permlevel")}


def test_the_seven_record_types_exist():
    assert set(DOCTYPES) == {*SERVER_WRITTEN, *CHILDREN, "PLM CAD Settings"}


@pytest.mark.parametrize("name", sorted(DOCTYPES))
def test_the_structure_is_complete(name):
    doctype = DOCTYPES[name]
    assert doctype["module"] == "Chatnext PLM"
    assert doctype["field_order"] == [field["fieldname"] for field in doctype["fields"]]
    assert len(set(doctype["field_order"])) == len(doctype["field_order"])
    assert (FOLDER / scrub(name) / (scrub(name) + ".py")).exists()
    assert (FOLDER / scrub(name) / "__init__.py").exists()
    for field in doctype["fields"]:
        if field["fieldtype"] in ("Link", "Table", "Select"):
            assert field["options"], field["fieldname"]
        if field["fieldtype"] == "Table":
            assert DOCTYPES[field["options"]]["istable"] == 1


@pytest.mark.parametrize(
    ("doctype", "expected"),
    [
        ("PLM CAD File", "file_name file_key cad_type document step_document pdf_document"
                         " is_library configurations"),
        ("PLM CAD Configuration", "configuration item_revision item is_default"),
        ("PLM CAD Reference", "parent_file parent_document parent_version child_file child_document"
                              " child_version configuration kind"),
        ("PLM CAD Checkout", "document user computer folder checked_out_on"),
        ("PLM CAD Check-in", "request_id status manifest result error"),
        ("PLM CAD Property Map", "property_name target direction applies_to"),
    ],
)
def test_the_fields_of_the_specification_exist(doctype, expected):
    assert set(expected.split()) <= set(fields(doctype))


@pytest.mark.parametrize(
    ("doctype", "fieldname"),
    [("PLM CAD File", "file_key"), ("PLM CAD File", "document"), ("PLM CAD Checkout", "document"),
     ("PLM CAD Check-in", "request_id")],
)
def test_the_database_keeps_these_unique(doctype, fieldname):
    assert fields(doctype)[fieldname]["unique"] == 1


@pytest.mark.parametrize("doctype", SERVER_WRITTEN)
def test_no_role_may_write_what_the_server_writes(doctype):
    assert DOCTYPES[doctype]["in_create"] == 1
    for role, held in rights(doctype).items():
        assert held <= {"read", "report", "export"}, role


@pytest.mark.parametrize("doctype", ("PLM CAD File", "PLM CAD Reference", "PLM CAD Checkout"))
def test_the_engineer_and_the_reader_roles_read(doctype):
    assert set(rights(doctype)) == READERS
    assert all("read" in held for held in rights(doctype).values())


def test_the_place_of_a_checkout_is_only_for_people_who_check_out_or_manage():
    private = {name for name, field in fields("PLM CAD Checkout").items() if field.get("permlevel")}
    assert private == {"computer", "folder"}
    allowed = {row["role"]: row for row in DOCTYPES["PLM CAD Checkout"]["permissions"] if row.get("permlevel")}
    assert set(allowed) == {"PLM Engineer", "PLM Manager", "PLM Administrator", "System Manager"}
    assert not any(row.get("write") for row in allowed.values())


def test_only_people_who_check_in_or_manage_read_check_ins():
    assert set(rights("PLM CAD Check-in")) == {"PLM Engineer", "PLM Manager", "PLM Administrator",
                                               "System Manager"}


def test_only_the_plm_administrator_changes_the_settings():
    assert rights("PLM CAD Settings") == {
        "PLM Administrator": {"read", "write", "create"}, "PLM Manager": {"read"}, "System Manager": {"read"}}


@pytest.mark.parametrize("doctype", sorted(DOCTYPES))
def test_other_roles_have_no_rights(doctype):
    assert not OUTSIDE & set(rights(doctype))


@pytest.mark.parametrize("doctype", CHILDREN)
def test_a_child_table_has_no_rights_of_its_own(doctype):
    assert DOCTYPES[doctype]["permissions"] == []


def test_the_settings_have_the_defaults_of_the_specification():
    # Frappe saves the settings during the install, before ERPNext has units. A default unit here
    # would stop the install, so install.py sets it.
    defaults = {name: field.get("default") for name, field in fields("PLM CAD Settings").items()
                if "Break" not in field["fieldtype"]}
    assert defaults == {
        "enabled": "0",
        "default_item_group": None, "default_unit": None, "max_file_mb": "200", "bom_type": "Engineering",
        "step_copy": "1", "pdf_copy": "1", "library_folders": None, "lowest_addin_version": "1.0.0",
        "property_map": None}
