# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Only a Manufacturing BOM may be the ERPNext default (#322)."""

import sys
import unittest

from tests.fake_frappe import FrappeTest

from chatnext_plm.logic import bom_types, eco_release, sync


class TestNames(unittest.TestCase):
    def test_new_names_carry_the_type(self):
        self.assertEqual(bom_types.bom_name("P-1-A", "Manufacturing"), "BOM-P-1-A-MBOM")
        self.assertEqual(bom_types.bom_name("P-1-A", "Engineering"), "BOM-P-1-A-EBOM")

    def test_untyped_is_manufacturing(self):
        self.assertTrue(bom_types.is_manufacturing(None))
        self.assertEqual(bom_types.bom_name("P-1-A", ""), "BOM-P-1-A-MBOM")

    def test_manufacturing_stands_for_the_revision(self):
        eng, mfg = {"bom_type": "Engineering"}, {"bom_type": "Manufacturing"}
        self.assertIs(bom_types.preferred([eng, mfg]), mfg)
        self.assertIs(bom_types.preferred([eng]), eng)
        self.assertIsNone(bom_types.preferred([]))

    def test_a_cancelled_bom_gives_way_to_a_live_one(self):
        eng = {"bom_type": "Engineering", "state": "Draft"}
        mfg = {"bom_type": "Manufacturing", "state": "Cancelled"}
        self.assertIs(bom_types.preferred([mfg, eng]), eng)
        self.assertIs(bom_types.preferred([mfg]), mfg)


class TestPlan(unittest.TestCase):
    def plan(self, bom_type):
        bom = {"name": "B", "state": "Released", "bom_type": bom_type,
               "lines": [{"component": "C", "qty": 1}]}
        return sync.plan_bom_sync(bom, lambda name, kind: "ITEM-C", "ITEM")["payload"]["is_default"]

    def test_only_manufacturing_is_the_default(self):
        self.assertEqual((self.plan("Manufacturing"), self.plan(None), self.plan("Engineering")), (1, 1, 0))


def rec(name, revision, bom_type, state):
    return {"name": name, "item_revision": revision, "bom_type": bom_type, "state": state}


class TestEcoBoms(unittest.TestCase):
    boms = [rec("OE", "A", "Engineering", "Released"), rec("OM", "A", "Manufacturing", "Released"),
            rec("NE", "B", "Engineering", "Draft"), rec("NM", "B", "Manufacturing", "Draft")]

    def pairs(self, **row):
        row = dict({"item_revision_from": "A", "item_revision_to": "B"}, **row)
        return eco_release.affected_boms([row], self.boms)[0]

    def test_manufacturing_is_filled_in_first_and_replaces_its_own_type(self):
        self.assertEqual(self.pairs(), ("OM", "NM"))
        self.assertEqual(self.pairs(bom_to="NE"), ("OE", "NE"))

    def test_an_engineering_bom_does_not_replace_a_manufacturing_one(self):
        boms = {b["name"]: b for b in self.boms}
        revisions = {"A": {"state": "Released", "part_number": "P"}, "B": {"state": "Draft", "part_number": "P"}}
        plan = eco_release.plan_release("E", [{"item_revision_from": "A", "item_revision_to": "B",
                                               "bom_from": "OM", "bom_to": "NE"}], revisions, boms)
        self.assertEqual(plan["errors"], ["OM and NE are BOMs of different types or plants."])


class TestSite(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables = {
            "PLM BOM": [{"name": "PE", "bom_type": "Engineering"}, {"name": "PM", "bom_type": "Manufacturing"}],
            "BOM": [
                {"name": "E1", "item": "I", "plm_bom": "PE", "docstatus": 1, "is_active": 1, "is_default": 0},
                {"name": "M1", "item": "I", "plm_bom": "PM", "docstatus": 1, "is_active": 1, "is_default": 1},
            ],
            "Item": [{"name": "I", "default_bom": "M1"}],
        }
        self.service = self.load("integration.service")
        self.guards = self.load("integration.guards")

    def doc(self, name):
        return self.frappe.get_doc("BOM", name)

    def test_a_release_replaces_only_a_bom_of_its_type(self):
        replaced = self.service._replaced_erp_bom
        self.assertEqual(replaced("I", {"bom_type": "Engineering"}), "E1")
        self.assertEqual(replaced("I", {"bom_type": "Manufacturing"}), "M1")

    def test_an_engineering_bom_cannot_ask_to_be_default(self):
        bom = self.doc("E1")
        bom.is_default = 1
        self.guards.bom_refuse_default(bom)
        self.assertEqual(bom.is_default, 0)

    def test_a_default_erpnext_picked_itself_is_dropped(self):
        self.frappe.tables["Item"][0]["default_bom"] = "E1"
        self.guards.bom_drop_default(self.doc("M1"))
        self.assertIsNone(self.frappe.tables["Item"][0]["default_bom"])
        self.assertEqual(self.frappe.tables["BOM"][0]["is_default"], 0)

    def test_a_manufacturing_default_is_left_alone(self):
        self.guards.bom_drop_default(self.doc("E1"))
        self.assertEqual(self.frappe.tables["Item"][0]["default_bom"], "M1")
        self.assertEqual(self.frappe.tables["BOM"][1]["is_default"], 1)


class TestHooks(unittest.TestCase):
    def test_the_default_is_refused_on_every_save_erpnext_has(self):
        from chatnext_plm import hooks

        for event in ("before_validate", "before_update_after_submit"):
            self.assertEqual(hooks.doc_events["BOM"][event], "chatnext_plm.integration.guards.bom_refuse_default")


class TestPatch(FrappeTest):
    def test_only_engineering_defaults_are_taken_back(self):
        self.frappe.tables = {
            "PLM BOM": [{"name": "PE", "bom_type": "Engineering"}, {"name": "PM", "bom_type": "Manufacturing"}],
            "BOM": [{"name": "E1", "item": "I", "plm_bom": "PE", "docstatus": 1, "is_default": 1},
                    {"name": "M2", "item": "J", "plm_bom": "PM", "docstatus": 1, "is_default": 1}],
            "Item": [{"name": "I", "default_bom": "E1"}, {"name": "J", "default_bom": "M2"}],
        }
        self.load("patches.drop_engineering_defaults").execute()
        self.assertEqual([b["is_default"] for b in self.frappe.tables["BOM"]], [0, 1])
        self.assertEqual([i["default_bom"] for i in self.frappe.tables["Item"]], [None, "M2"])


class TestController(FrappeTest):
    def setUp(self):
        super().setUp()
        import types
        document = types.ModuleType("frappe.model.document")
        document.Document = type("Document", (), {"get": lambda self, key: getattr(self, key, None)})
        sys.modules.update({"frappe.model": types.ModuleType("frappe.model"), "frappe.model.document": document})
        self.frappe.tables = {"PLM BOM": [{"name": "BOM-A", "item_revision": "A", "bom_type": "Manufacturing"}]}
        self.BOM = self.load("chatnext_plm.doctype.plm_bom.plm_bom").PLMBOM

    def bom(self, bom_type, name=None):
        doc = self.BOM()
        doc.item_revision, doc.bom_type, doc.name = "A", bom_type, name
        return doc

    def test_the_name_carries_the_type(self):
        doc = self.bom("Engineering")
        doc.autoname()
        self.assertEqual(doc.name, "BOM-A-EBOM")

    def test_a_second_bom_of_a_type_is_refused_even_under_an_old_name(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.bom("Manufacturing", "BOM-A-MFG")._check_only_one()
        self.bom("Engineering", "BOM-A-ENG")._check_only_one()

    def test_a_second_bom_that_takes_the_same_name_is_refused_too(self):
        # autoname runs first, so the new BOM already has the name of the existing one.
        self.frappe.tables["PLM BOM"][0]["name"] = "BOM-A-MBOM"
        doc = self.bom("Manufacturing")
        doc.autoname()
        with self.assertRaisesRegex(self.frappe.ValidationError, "already has"):
            doc._check_only_one()


class TestPlant(unittest.TestCase):
    def test_the_name_carries_a_plant_only_when_there_is_one(self):
        self.assertEqual(bom_types.bom_name("P-1-A", "Software", "Pune - X"), "BOM-P-1-A-SWBOM-Pune - X")
        self.assertEqual(bom_types.bom_name("P-1-A", "Process", ""), "BOM-P-1-A-PBOM")

    def test_the_manufacturing_bom_for_all_plants_is_preferred(self):
        boms = [{"name": "S", "bom_type": "Service"}, {"name": "P", "bom_type": "Manufacturing", "plant": "A"},
                {"name": "G", "bom_type": "Manufacturing"}]
        self.assertEqual(bom_types.preferred(boms)["name"], "G")
        self.assertEqual(bom_types.preferred(boms[:2])["name"], "P")

    def test_only_manufacturing_for_all_plants_takes_the_erpnext_default(self):
        self.assertTrue(bom_types.takes_default({}))
        self.assertFalse(bom_types.takes_default({"plant": "A"}))
        self.assertFalse(bom_types.takes_default({"bom_type": "Service"}))

    def test_a_release_replaces_only_the_bom_of_the_same_plant(self):
        boms = [{"name": "old-all", "item_revision": "A", "state": "Released"},
                {"name": "old-pune", "item_revision": "A", "state": "Released", "plant": "Pune"},
                {"name": "new-pune", "item_revision": "B", "state": "Draft", "plant": "Pune"}]
        rows = [{"item_revision_from": "A", "item_revision_to": "B"}]
        self.assertEqual(eco_release.affected_boms(rows, boms), [("old-pune", "new-pune")])


class TestEngineerScreens(FrappeTest):
    def test_the_manufacturing_bom_stands_for_a_revision_with_two(self):
        self.frappe.tables = {"PLM BOM": [
            {"name": "E", "item_revision": "A", "bom_type": "Engineering", "state": "Draft"},
            {"name": "M", "item_revision": "A", "bom_type": "Manufacturing", "state": "Draft"}]}
        api = self.load("api.engineer")
        self.assertEqual(api._bom_of("A"), "M")
        self.assertEqual(api._bom_of("A", {"bom_type": "Engineering"}), "E")


if __name__ == "__main__":
    unittest.main()
