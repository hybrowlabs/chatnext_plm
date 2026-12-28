# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""A new revision's released BOM retires the BOMs of the revisions it replaced."""
import sys
import types
import unittest
from pathlib import Path

from tests.fake_frappe import FrappeTest, Row
from tests.test_bom_controller import _Document

APP = Path(__file__).resolve().parent.parent / "chatnext_plm"


class TestReplacedBoms(FrappeTest):
    def setUp(self):
        super().setUp()
        document = types.ModuleType("frappe.model.document")
        document.Document = _Document
        naming = types.ModuleType("frappe.model.naming")
        naming.make_autoname = lambda *args, **kwargs: ""
        sys.modules.update({"frappe.model": types.ModuleType("frappe.model"),
                            "frappe.model.document": document, "frappe.model.naming": naming})
        self.frappe.utils.now_datetime = lambda: None
        self.parts((("A", "Obsolete"), ("B", "Released")))
        self.boms((("A", "Released"), ("B", "Released")))

    def parts(self, rows):
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "P-" + r, "part_number": "P", "state": s} for r, s in rows
        ] + [{"name": "Q-A", "part_number": "Q", "state": "Obsolete"}]

    def boms(self, rows):
        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-P-" + r, "item_revision": "P-" + r, "state": s} for r, s in rows
        ] + [{"name": "BOM-Q-A", "item_revision": "Q-A", "state": "Released"}]

    def states(self):
        return {b["name"]: b["state"] for b in self.frappe.tables["PLM BOM"]}

    def retire(self):
        self.load("chatnext_plm.bom_data").retire_replaced_boms("P-B")

    def test_the_old_revisions_bom_becomes_obsolete(self):
        self.retire()
        self.assertEqual(self.states(), {"BOM-P-A": "Obsolete", "BOM-P-B": "Released",
                                         "BOM-Q-A": "Released"})

    def test_the_old_bom_stays_until_a_new_one_is_released(self):
        for rows in ((("A", "Released"),), (("A", "Released"), ("B", "Draft"))):
            self.boms(rows)
            self.retire()
            self.assertEqual(self.states()["BOM-P-A"], "Released", rows)

    def test_an_obsolete_part_without_a_successor_keeps_its_bom(self):
        self.parts((("A", "Obsolete"), ("B", "Obsolete")))
        self.retire()
        self.assertEqual(self.states()["BOM-P-A"], "Released")

    def test_releasing_a_bom_or_a_revision_retires_them(self):
        calls = []
        self.load("chatnext_plm.bom_data").retire_replaced_boms = calls.append
        bom = self.load("chatnext_plm.doctype.plm_bom.plm_bom").PLMBOM
        for before, after, expected in (("In Review", "Released", ["P-B"]),
                                        ("Released", "Released", []), ("Draft", "In Review", [])):
            calls.clear()
            doc = bom(item_revision="P-B", state=after)
            doc.get_doc_before_save = lambda before=before: Row(state=before)
            doc.on_update()
            self.assertEqual(calls, expected, (before, after))
        doc = bom(item_revision="P-B", state="Released")
        doc.get_doc_before_save = lambda: None  # adopted from ERPNext as Released
        doc.on_update()
        self.assertEqual(calls, [])
        calls.clear()
        cls = self.load("chatnext_plm.doctype.plm_item_revision.plm_item_revision").PLMItemRevision
        revision = cls(name="P-B", part_number="P", doctype="PLM Item Revision")
        revision.db_set = lambda *a, **k: None
        self.frappe.get_all = lambda *a, **k: []
        revision._on_release()
        self.assertEqual(calls, ["P-B"])

    def test_cancelling_a_revision_cancels_its_open_boms(self):
        cls = self.load("chatnext_plm.doctype.plm_item_revision.plm_item_revision").PLMItemRevision
        told = []
        self.load("extensions").state_written = lambda *args: told.append(args)
        for before, bom, after in (("Draft", "Draft", "Cancelled"), ("In Review", "In Review", "Cancelled"),
                                   ("Draft", "Released", "Released"), ("Cancelled", "Draft", "Draft")):
            told.clear()
            self.boms((("B", bom),))
            revision = cls(name="P-B", part_number="P", doctype="PLM Item Revision", state="Cancelled")
            revision.get_doc_before_save = lambda before=before: Row(state=before)
            revision.on_update()
            self.assertEqual(self.states(), {"BOM-P-B": after, "BOM-Q-A": "Released"}, (before, bom))
            self.assertEqual(told, [("PLM BOM", "BOM-P-B", bom, after)] if bom != after else [])

    def test_a_cancelled_assembly_is_no_longer_where_its_part_is_used(self):
        data = self.load("chatnext_plm.bom_data")
        self.parts((("A", "Released"), ("B", "Cancelled")))
        self.boms((("B", "Draft"),))
        self.frappe.tables["PLM BOM Line"] = [{"parent": "BOM-P-B", "parenttype": "PLM BOM",
            "component": "Q-A", "component_type": "PLM Item Revision"}]
        self.assertIn("P-B", data.structure_above("Q-A", data.ACTIVE_STATES))
        self.load("patches.cancel_boms_of_cancelled_parts").execute()
        self.assertEqual(data.structure_above("Q-A", data.ACTIVE_STATES), {})
        self.assertEqual(self.states(), {"BOM-P-B": "Cancelled", "BOM-Q-A": "Released"})
        self.assertIn("chatnext_plm.patches.cancel_boms_of_cancelled_parts",
                      (APP / "patches.txt").read_text().split("[post_model_sync]")[1])


if __name__ == "__main__":
    unittest.main()
