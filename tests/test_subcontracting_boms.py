# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The Subcontracting BOM of a part names the BOM of its new revision (#890)."""
from tests.fake_frappe import FrappeTest, Row

NAME = "Subcontracting BOM"


class TestSubcontractingBoms(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables = {
            "PLM BOM": [{"name": "P-A", "bom_type": "Manufacturing", "state": "Obsolete", "erpnext_bom": "ERP-1"},
                        {"name": "P-B", "bom_type": "Manufacturing", "state": "Released", "erpnext_bom": "ERP-2",
                         "sync_status": "Synced", "sync_attempts": 3},
                        {"name": "P-L2", "bom_type": "Manufacturing", "plant": "Line 2"},
                        {"name": "P-S", "bom_type": "Service"}],
            "BOM": [self.erp(1, "P-A"), self.erp(2, "P-B")],
            NAME: [{"name": "SB-1", "finished_good_bom": "ERP-1", "is_active": 1}],
        }
        self.undone, self.refuse = [], None
        self.frappe.db.savepoint = lambda name: None
        self.frappe.db.rollback = lambda save_point: self.undone.append(save_point)
        self.frappe.utils.strip_html = lambda text: text
        self.frappe.get_doc = self.subcontracting_bom
        self.boms = self.load("integration.subcontracting_boms")

    @staticmethod
    def erp(number, plm_bom, **values):
        return {"name": "ERP-%d" % number, "creation": number, "item": "P", "plm_bom": plm_bom,
                "docstatus": 1, "is_active": 1, **values}

    def subcontracting_bom(self, doctype, name):
        [row] = [row for row in self.frappe.tables[doctype] if row["name"] == name]
        doc = Row(row)

        def save(**kwargs):
            if self.refuse:
                raise self.frappe.ValidationError(self.refuse)
            row["finished_good_bom"] = doc.finished_good_bom
        doc["save"] = save
        return doc

    def named(self):
        return [row["finished_good_bom"] for row in self.frappe.tables[NAME]]

    def test_it_moves_to_the_new_bom(self):
        self.assertEqual(self.boms.move("ERP-2"), [])
        self.assertEqual(self.named(), ["ERP-2"])

    def test_an_old_bom_does_not_take_it_back(self):
        self.frappe.tables[NAME][0]["finished_good_bom"] = "ERP-2"
        self.assertEqual(self.boms.move("ERP-1"), [])
        self.assertEqual(self.boms.move("ERP-GONE"), [])
        self.assertEqual(self.named(), ["ERP-2"])

    def test_others_stay(self):
        self.frappe.tables["BOM"][:0] = [self.erp(0, "P-L2"), self.erp(-1, None), self.erp(-2, "P-S")]
        self.frappe.tables[NAME] = [
            {"name": "INACTIVE", "finished_good_bom": "ERP-1", "is_active": 0},
            {"name": "OTHER-PLANT", "finished_good_bom": "ERP-0", "is_active": 1},
            {"name": "OTHER-TYPE", "finished_good_bom": "ERP--2", "is_active": 1},
            {"name": "NOT-FROM-PLM", "finished_good_bom": "ERP--1", "is_active": 1}]
        before = self.named()
        self.boms.move("ERP-2")
        self.assertEqual(self.named(), before)

    def test_a_refusal_is_undone_and_returned(self):
        self.refuse = "P must be a sub-contracted item."
        self.assertEqual(self.boms.move("ERP-2"), [
            "The Subcontracting BOM SB-1 still names a replaced BOM: P must be a sub-contracted item."])
        self.assertEqual(self.undone, [self.boms.SAVEPOINT])

    def patched(self):
        self.load("patches.move_subcontracting_boms").execute()
        row = self.frappe.tables["PLM BOM"][1]
        return self.named(), row["sync_status"], row["sync_attempts"]

    def test_the_patch_moves_what_earlier_releases_left(self):
        self.assertEqual(self.patched(), (["ERP-2"], "Synced", 3))

    def test_the_patch_leaves_a_refusal_to_the_retry(self):
        self.refuse = "no"
        self.assertEqual(self.patched(), (["ERP-1"], "Failed", 0))
        self.assertIn("SB-1", self.frappe.tables["PLM BOM"][1]["sync_error"])

    def test_the_patch_needs_a_subcontracting_bom(self):
        self.frappe.tables[NAME] = []
        self.assertEqual(self.patched(), ([], "Synced", 3))
