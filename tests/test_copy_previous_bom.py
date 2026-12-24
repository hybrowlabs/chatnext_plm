# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A new part revision can start from the previous revision's BOM."""
import shutil
import unittest

from tests.fake_frappe import FrappeTest, Row
from tests.test_form_buttons import TestFormButtons

ITEM, BOM = "PLM Item Revision", "PLM BOM"


class TestCopyPreviousBom(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables[ITEM] = [
            {"name": "P-A", "state": "Released"}, {"name": "Q-A", "state": "Draft"},
            {"name": "P-B", "state": "Draft", "previous_revision": "P-A"}]
        line = Row(name="row1", parent="BOM-P-A", sequence=10, component_type="Item", component="SCREW",
                   qty=4, uom="Nos", scrap_percent=2, reference_designator="S1", is_phantom=0,
                   notes="M3")
        self.frappe.tables[BOM] = [Row(name="BOM-P-A", item_revision="P-A", bom_type="Engineering",
                                       quantity=2, state="Released", modified="2026-01-02 10:00:00", erpnext_bom="BOM-SCREW-001",
                                       lines=[line])]
        self.inserted = []

        def new_doc(doctype):
            doc = Row(doctype=doctype, lines=[])
            doc.append = lambda field, row: doc[field].append(row)

            def insert():
                doc.name = "BOM-" + doc.item_revision
                self.inserted.append(doc)
            doc.insert = insert
            return doc

        self.frappe.new_doc = new_doc
        self.frappe.model = None
        for name, attrs in (("frappe.model", {}), ("frappe.model.document", {"Document": object})):
            self.stub(name, attrs)

    def stub(self, name, attrs):
        import sys
        import types
        module = types.ModuleType(name)
        module.__dict__.update(attrs)
        sys.modules[name] = module

    def copy(self, name="P-B"):
        return self.load("chatnext_plm.doctype.plm_bom.plm_bom").copy_previous(name)

    def test_copies_the_structure_into_a_new_bom(self):
        self.assertEqual(self.copy(), "BOM-P-B")
        (doc,) = self.inserted
        self.assertEqual((doc.item_revision, doc.bom_type, doc.quantity), ("P-B", "Engineering", 2))
        self.assertEqual(doc.lines, [{
            "sequence": 10, "find_number": None, "bom_line_id": None, "component_type": "Item", "component": "SCREW", "qty": 4, "uom": "Nos",
            "scrap_percent": 2, "reference_designator": "S1", "is_phantom": 0, "notes": "M3",
            "effective_from": None, "effective_to": None, "serial_from": None, "serial_to": None,
            "condition_expr": None, "line_metadata_json": None}])
        self.assertIsNone(doc.erpnext_bom)
        self.assertEqual((doc.source_bom, doc.source_bom_modified), ("BOM-P-A", "2026-01-02 10:00:00"))

    def test_opens_the_bom_the_revision_already_has(self):
        self.frappe.tables[BOM].append(Row(name="BOM-P-B", item_revision="P-B", state="Draft"))
        self.assertEqual(self.copy(), "BOM-P-B")
        self.assertEqual(self.inserted, [])

    def test_only_for_a_draft_revision(self):
        self.frappe.tables[ITEM][2]["state"] = "In Review"
        with self.assertRaisesRegex(self.frappe.ValidationError, "Draft"):
            self.copy()

    def test_needs_a_previous_bom_that_was_not_cancelled(self):
        self.frappe.tables[BOM][0]["state"] = "Cancelled"
        with self.assertRaisesRegex(self.frappe.ValidationError, "no BOM"):
            self.copy()
        with self.assertRaisesRegex(self.frappe.ValidationError, "no BOM"):
            self.copy("Q-A")

    def test_checks_permissions(self):
        for denied in ((ITEM, "read"), (BOM, "create"), (BOM, "read")):
            self.frappe.denied = {denied}
            with self.assertRaises(self.frappe.PermissionError, msg=denied):
                self.copy()
        self.assertEqual(self.inserted, [])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestCopyBomButton(unittest.TestCase):
    buttons = TestFormButtons.buttons

    def offered(self, create=True, **doc):
        doc = dict({"state": "Draft", "part_number": "PN-1", "previous_revision": "PN-1-A"}, **doc)
        return "Copy Previous BOM" in self.buttons("plm_item_revision", doc=doc, create=create)

    def test_offered_on_a_draft_that_revises_something(self):
        self.assertTrue(self.offered())
        self.assertFalse(self.offered(create=False))
        self.assertFalse(self.offered(state="Released"))
        self.assertFalse(self.offered(previous_revision=None))


if __name__ == "__main__":
    unittest.main()
