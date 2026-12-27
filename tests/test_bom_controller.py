# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Direct writes to a PLM BOM, against tests/fake_frappe.py."""

import copy
import datetime
import json
import pathlib
import sys
import types

from chatnext_plm import permissions_matrix as pm
from tests.fake_frappe import FrappeTest, Row

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCTYPE = ROOT / "chatnext_plm/chatnext_plm/doctype/plm_bom/plm_bom.json"


class _Document:
    def __init__(self, **values):
        self.__dict__.update(values)
        self._before = None

    def get(self, key):
        return getattr(self, key, None)

    def set(self, key, value):
        setattr(self, key, value)

    def is_new(self):
        return self._before is None

    def get_doc_before_save(self):
        return self._before


class _Line(Row):
    def as_dict(self):
        return dict(self)


def _line(**values):
    return _Line({"idx": 1, "component": "PN-2-A", "component_type": "PLM Item Revision",
                "qty": 1, **values})


class TestBomWrites(FrappeTest):
    def setUp(self):
        super().setUp()
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = _Document
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        self.frappe.tables["PLM Item Revision"] = [{"name": "PN-2-A", "state": "Released"}]
        self.controller = self.load("chatnext_plm.doctype.plm_bom.plm_bom")
        self.frappe.roles = ["PLM Engineer"]

    def _bom(self, stored, **changes):
        """A stored BOM in ``state`` and the copy about to be saved over it."""
        doc = self.controller.PLMBOM(
            name="BOM-PN-1-A", item_revision="PN-1-A", bom_type="Manufacturing", quantity=1, state=stored,
            eco=None, lines=[_line()])
        before = copy.deepcopy(doc)
        doc._before = before
        doc.__dict__.update(changes)
        return doc

    def _refused(self, doc):
        with self.assertRaises(self.frappe.ValidationError):
            doc.validate()

    def test_a_bom_quantity_of_zero_or_less_is_refused_on_save_and_release(self):
        for quantity in (0, -2, None):
            self._refused(self._bom("Draft", quantity=quantity))
        self.frappe.roles = ["PLM Manager"]
        self._refused(self._bom("In Review", state="Released", quantity=-1))

    def test_a_draft_on_a_submitted_change_is_not_edited(self):
        self.frappe.tables["PLM ECO Item"] = [
            {"parent": "E1", "parenttype": "PLM ECO", "item_revision_to": "PN-1-A", "bom_to": "BOM-PN-1-A"}]
        edits = ({"lines": [_line(qty=2)]}, {"quantity": 5}, {"effective_from": "2026-01-01"})
        for state, refused in (("In Approval", True), ("Approved", True), ("Draft", False), ("Rejected", False)):
            self.frappe.tables["PLM ECO"] = [{"name": "E1", "state": state}]
            self._bom("Draft", state="In Review").validate()
            for edit in edits:
                with self.subTest(state=state, edit=edit):
                    doc = self._bom("Draft", **edit)
                    self._refused_with("BOM-PN-1-A cannot be edited.* change E1", doc) if refused else doc.validate()

    def test_a_bom_on_a_submitted_change_is_released_with_it_only(self):
        self.frappe.roles = ["PLM Manager"]
        self.frappe.tables["PLM ECO Item"] = [{"parent": "E1", "parenttype": "PLM ECO", "bom_to": "BOM-PN-1-A"}]
        self.frappe.tables["PLM ECO"] = [{"name": "E1", "state": "Approved"}]
        for state in ("Released", "Cancelled"):
            self._refused_with("change E1, which is Approved", self._bom("In Review", state=state))
        self.frappe.flags.plm_eco_release = True
        self._bom("In Review", state="Released").validate()

    def test_negative_scrap_is_refused(self):
        self._refused(self._bom("Draft", lines=[_line(scrap_percent=-100)]))
        self.frappe.roles = ["PLM Manager"]
        self._refused(self._bom("In Review", state="Released", lines=[_line(scrap_percent=-1)]))

    def _refused_with(self, message, doc):
        with self.assertRaisesRegex(self.frappe.ValidationError, message):
            doc.validate()

    def test_a_bom_needs_lines_with_a_quantity_and_not_its_own_revision(self):
        self._refused_with("at least one line", self._bom("Draft", lines=[]))
        for qty in (0, -1, None):
            self._refused_with("Row 1: quantity must be greater", self._bom("Draft", lines=[_line(qty=qty)]))
        self._refused_with("cannot contain its own", self._bom("Draft", lines=[_line(component="PN-1-A")]))

    def test_a_bom_that_leads_back_to_its_own_revision_is_refused(self):
        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-PN-2-A", "item_revision": "PN-2-A", "bom_type": "Manufacturing", "state": "Released"}]
        self.frappe.tables["PLM BOM Line"] = [
            dict(_line(component="PN-1-A"), parent="BOM-PN-2-A", parenttype="PLM BOM")]
        self._refused_with("BOM cycle detected", self._bom("Draft"))

    def test_the_revision_and_plant_of_a_draft_bom_are_fixed(self):
        self._refused_with("item revision of a BOM cannot", self._bom("Draft", item_revision="PN-9-A"))
        self._refused_with("plant of a BOM cannot", self._bom("Draft", plant="Pune"))

    def test_a_state_can_only_follow_the_lifecycle(self):
        self.frappe.roles = ["PLM Manager"]
        for old, new in (("Draft", "Released"), ("Released", "Draft"), ("Obsolete", "Released")):
            self._refused(self._bom(old, state=new))

    def test_a_bom_is_released_only_after_its_components(self):
        self.frappe.roles = ["PLM Manager"]
        component = self.frappe.tables["PLM Item Revision"][0]
        for state in ("Draft", "In Review", "Obsolete"):
            component["state"] = state
            self._refused_with(r"Released first: PN-2-A \(%s\)" % state, self._bom("In Review", state="Released"))
        self.frappe.flags.plm_eco_release = True
        self._refused_with("Released first", self._bom("Draft", state="Released"))
        self._bom("Draft", state="Released", lines=[_line(component_type="Item")]).validate()

    def test_a_reversed_effectivity_range_or_a_bad_condition_is_refused(self):
        self._refused(self._bom("Draft", effective_from="2026-02-01", effective_to="2026-01-01"))
        self._refused(self._bom("Draft", lines=[_line(condition_expr="run()")]))
        self._refused(self._bom("Draft", lines=[_line(serial_from="10", serial_to="2")]))

    def test_effectivity_is_locked_after_draft(self):
        self.frappe.roles = ["PLM Manager"]
        for change in ({"effective_to": "2026-03-01"}, {"serial_from": "5"},
                       {"source_bom": "BOM-X"}, {"bom_metadata_json": '{"a": 1}'},
                       {"lines": [_line(condition_expr="x == 1")]}):
            self._refused(self._bom("Released", **change))

    def test_a_form_opened_before_the_sync_keeps_what_the_sync_wrote(self):
        self.frappe.roles = ["PLM Manager"]
        synced = {"erpnext_bom": "BOM-PN-1-001", "sync_status": "Synced", "sync_error": None,
                  "sync_attempts": 0, "last_sync_attempt": "2026-01-01 10:00:00"}
        stale = {"erpnext_bom": None, "sync_status": "Queued", "sync_error": "Old error",
                 "sync_attempts": 2, "last_sync_attempt": None}
        for state in ("Released", "Obsolete"):
            doc = self._bom("Released", state=state, **stale)
            doc.get_doc_before_save().__dict__.update(synced)
            doc.validate()
            self.assertEqual({field: doc.get(field) for field in synced}, synced)
            self.assertEqual(doc.state, state)

    def test_a_stored_date_and_the_same_date_from_the_form_are_not_a_change(self):
        self.frappe.roles = ["PLM Manager"]
        doc = self._bom("Released", effective_from="2026-01-01", lines=[_line(effective_to="2026-02-01")])
        doc.get_doc_before_save().effective_from = datetime.date(2026, 1, 1)
        doc.get_doc_before_save().lines = [_line(effective_to=datetime.date(2026, 2, 1))]
        doc.validate()

    def test_deleting_a_draft_bom_unlinks_the_copies_made_from_it(self):
        copy_of_it = {"name": "BOM-PN-3-A", "source_bom": "BOM-PN-1-A"}
        self.frappe.tables["PLM BOM"] = [copy_of_it]
        doc = self._bom("Draft")
        doc.on_trash()
        self.assertIsNone(copy_of_it["source_bom"])

    def test_whole_quantities_are_checked_until_the_bom_is_released(self):
        # A unit can be set to whole numbers long after a BOM was released with a fraction.
        self.frappe.roles = ["PLM Manager"]
        self.frappe.tables["UOM"] = [{"name": "Nos", "must_be_whole_number": 1}]
        for old, new, refused in (("Draft", "Draft", True), ("In Review", "Released", True),
                                  ("Draft", "Cancelled", False), ("In Review", "Cancelled", False),
                                  ("Released", "Released", False), ("Released", "Obsolete", False)):
            doc = self._bom(old, state=new, lines=[_line(qty=1.5, uom="Nos")])
            doc.get_doc_before_save().lines = [_line(qty=1.5, uom="Nos")]
            with self.subTest(old=old, new=new):
                if refused:
                    self._refused_with("must be a whole number", doc)
                else:
                    doc.validate()

    def test_a_bom_with_an_item_that_erpnext_refuses_is_not_released(self):
        self.frappe.roles = ["PLM Manager"]
        self.frappe.tables["Item"] = [
            {"name": "BOLT", "disabled": 1}, {"name": "PRESS", "is_fixed_asset": 1}, {"name": "NUT"},
            {"name": "PN-2-A", "disabled": 1}]  # has the name of the part revision, which is what the line means
        for components, refused in ((["BOLT", "NUT", "PRESS"], r"BOLT \(disabled\), PRESS \(a fixed asset\)$"),
                                    (["NUT"], None)):
            lines = [_line(), *(_line(component=c, component_type="Item") for c in components)]
            for new in ("Draft", "Released"):
                doc = self._bom("In Review", state=new, lines=lines)
                doc.get_doc_before_save().lines = lines
                with self.subTest(components, state=new):
                    if refused and new == "Released":
                        self._refused_with(refused, doc)
                    else:
                        doc.validate()

    def test_an_eco_release_opens_no_other_way_through_the_lifecycle(self):
        self.frappe.flags.plm_eco_release = True
        for old, new in (("Obsolete", "Released"), ("Cancelled", "Released"), ("In Review", "Cancelled")):
            self._refused(self._bom(old, state=new))

    def test_a_plant_or_eco_that_was_empty_or_not_set_is_the_same(self):
        for field in ("plant", "eco"):
            for old, new in (("", None), (None, ""), ("SAME", "SAME")):
                doc = self._bom("Draft", **{field: new})
                setattr(doc.get_doc_before_save(), field, old)
                doc.validate()
        doc = self._bom("Draft", plant=None)
        doc.get_doc_before_save().plant = "Pune"
        self._refused_with("plant of a BOM cannot", doc)

    def test_a_fraction_of_a_unit_is_allowed(self):
        self._bom("Draft", quantity=0.5).validate()

    def test_an_old_bom_with_a_bad_quantity_can_still_be_retired(self):
        self.frappe.roles = ["PLM Manager"]
        doc = self._bom("Released", state="Obsolete")
        doc.lines[0]["scrap_percent"] = doc.get_doc_before_save().lines[0]["scrap_percent"] = -5
        for before, after in ((-1, -1), (None, 0), (0, None)):
            doc.get_doc_before_save().quantity, doc.quantity = before, after
            doc.validate()

    def test_a_second_bom_of_the_same_type_and_plant_is_refused_by_name(self):
        for plant, shown in ((None, "all plants"), ("Pune", "Pune")):
            self.frappe.tables["PLM BOM"] = [
                {"name": "BOM-1", "item_revision": "PN-1-A", "bom_type": "Manufacturing", "plant": plant}]
            doc = self._bom("Draft", plant=plant)
            doc._before = None
            self._refused_with("Manufacturing BOM for %s: BOM-1" % shown, doc)

    def test_engineer_submits_but_cannot_release_return_or_obsolete(self):
        self._bom("Draft", state="In Review").validate()
        self._bom("Draft", state="Cancelled").validate()
        for old, new in (("In Review", "Released"), ("In Review", "Draft"),
                         ("In Review", "Cancelled"), ("Released", "Obsolete")):
            self._refused(self._bom(old, state=new))

    def test_order_find_number_and_notes_are_frozen_with_the_content(self):
        for change in ({"sequence": 20}, {"find_number": "7"}, {"notes": "other"}):
            doc = self._bom("Released")
            doc.lines[0].update(change)
            self._refused(doc)

    def test_the_bom_of_a_superseded_revision_cannot_be_released(self):
        self.frappe.roles = ["PLM Manager"]
        parent = {"name": "PN-1-A", "state": "Released"}
        self.frappe.tables["PLM Item Revision"].append(parent)
        self._bom("In Review", state="Released").validate()
        for state in ("Obsolete", "Cancelled"):
            parent["state"] = state
            self._refused(self._bom("In Review", state="Released"))

    def _copy_of_synced_bom(self):
        return self.controller.PLMBOM(
            item_revision="PN-1-B", bom_type="Manufacturing", quantity=1, state="Released",
            eco=None, lines=[_line()], erpnext_bom="BOM-PN-1-001", sync_status="Synced",
            sync_error="old", sync_attempts=3, last_sync_attempt="2026-01-01 00:00:00")

    def test_a_copied_bom_starts_without_the_originals_erpnext_link(self):
        doc = self._copy_of_synced_bom()
        doc.validate()
        self.assertEqual(
            (doc.erpnext_bom, doc.sync_status, doc.sync_error, doc.sync_attempts, doc.last_sync_attempt),
            (None, "Not Synced", None, 0, None))

    def test_an_adopted_bom_keeps_its_erpnext_link(self):
        self.frappe.flags["plm_adopting"] = True
        doc = self._copy_of_synced_bom()
        doc.validate()
        self.assertEqual((doc.erpnext_bom, doc.sync_status), ("BOM-PN-1-001", "Synced"))

    def test_manager_returns_and_releases(self):
        self.frappe.roles = ["PLM Approver"]
        self._refused(self._bom("In Review", state="Draft"))
        self._refused(self._bom("In Review", state="Released"))
        self.frappe.roles = ["PLM Manager"]
        self._bom("In Review", state="Draft").validate()
        self._bom("In Review", state="Released").validate()
        self._bom("Released", state="Obsolete").validate()

    def test_eco_release_needs_no_role(self):
        self.frappe.flags.plm_eco_release = True
        self._bom("Draft", state="Released", eco="ECO-1").validate()

    def test_content_is_frozen_outside_draft(self):
        self.frappe.roles = ["PLM Manager"]
        for change in ({"quantity": 5}, {"bom_type": "Engineering"}, {"eco": "ECO-9"},
                       {"lines": [_line(qty=2)]}, {"lines": [_line(component_type="Item")]}):
            self._refused(self._bom("Released", **change))
            self._refused(self._bom("Released", state="Obsolete", **change))

    def test_blank_and_missing_line_values_are_the_same(self):
        self.frappe.roles = ["PLM Manager"]
        self._bom("Released", state="Obsolete",
                  lines=[_line(reference_designator="", scrap_percent=0, is_phantom=0)]).validate()

    def test_draft_content_can_change_but_not_its_revision_or_eco(self):
        self._bom("Draft", quantity=5, lines=[_line(qty=2)]).validate()
        self._refused(self._bom("Draft", item_revision="PN-9-A"))
        self._refused(self._bom("Draft", eco="ECO-9"))

    def test_new_bom_starts_as_draft_without_an_eco(self):
        doc = self.controller.PLMBOM(item_revision="PN-1-A", quantity=1, state="Released", eco="ECO-9",
                                     lines=[_line()])
        doc.validate()
        self.assertEqual((doc.state, doc.eco), ("Draft", None))

    def test_only_boms_never_released_can_be_deleted(self):
        for state in ("Draft", "Cancelled"):
            self._bom(state).on_trash()
        for state in ("In Review", "Released", "Obsolete"):
            with self.assertRaises(self.frappe.ValidationError):
                self._bom(state).on_trash()

    def test_sync_fields_are_system_owned(self):
        fields = {f["fieldname"]: f for f in json.loads(DOCTYPE.read_text())["fields"]}
        for name in ("erpnext_bom", "sync_status", "sync_error", "sync_attempts",
                     "last_sync_attempt"):
            self.assertEqual(fields[name].get("permlevel"), 1, name)
        self.assertEqual(fields["item_revision"].get("set_only_once"), 1)

    def test_whoever_reads_revision_sync_fields_reads_bom_sync_fields(self):
        for role in pm.PERMLEVEL1[pm.ITEM_REVISION]:
            self.assertTrue(pm.can([role], pm.BOM, "read", permlevel=1), role)
