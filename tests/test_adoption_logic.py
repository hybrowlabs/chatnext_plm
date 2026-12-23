# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import unittest

from chatnext_plm.logic import adoption


def item(code, **kw):
    base = {"item_code": code, "item_name": code.title(), "item_group": "Products", "stock_uom": "Nos"}
    base.update(kw)
    return base


def bom(name, parent, lines, **kw):
    base = {"name": name, "item": parent, "docstatus": 1, "is_active": 1, "quantity": 1,
            "items": [{"item_code": c, "qty": q, "uom": "Nos", "scrap": 0} for c, q in lines]}
    base.update(kw)
    return base


class TestAdoption(unittest.TestCase):
    def setUp(self):
        self.items = [item("RAW-1"), item("FG-1"), item("OLD-1", disabled=1)]
        self.boms = [bom("BOM-FG-1-001", "FG-1", [("RAW-1", 2)])]

    def test_basic(self):
        p = adoption.plan_adoption(self.items, self.boms)
        names = {r["name"]: r for r in p["revisions"]}
        self.assertEqual(set(names), {"RAW-1-A", "FG-1-A", "OLD-1-A"})
        self.assertEqual(names["OLD-1-A"]["state"], "Obsolete")
        self.assertEqual(names["FG-1-A"]["state"], "Released")
        b = p["boms"][0]
        self.assertEqual(b["item_revision"], "FG-1-A")
        self.assertEqual(b["lines"][0]["component"], "RAW-1-A")
        self.assertEqual(p["links"]["BOM"], {"BOM-FG-1-001": b["name"]})
        self.assertEqual(p["links"]["Item"]["FG-1"], "FG-1-A")

    def test_idempotent_second_run(self):
        p = adoption.plan_adoption(self.items, self.boms)
        items2 = [dict(i, plm_item_revision=p["links"]["Item"].get(i["item_code"])) for i in self.items]
        boms2 = [dict(b, plm_bom=p["links"]["BOM"].get(b["name"])) for b in self.boms]
        p2 = adoption.plan_adoption(items2, boms2)
        self.assertEqual(adoption.summarize(p2), {"revisions": 0, "boms": 0, "skipped": 4})

    def test_linked_maps_used(self):
        p = adoption.plan_adoption(self.items, self.boms, linked_items={"FG-1": "FG-1-A", "RAW-1": "RAW-1-A"},
                                   linked_boms={"BOM-FG-1-001"})
        self.assertEqual([r["part_number"] for r in p["revisions"]], ["OLD-1"])
        self.assertEqual(p["boms"], [])

    def test_variants_and_incomplete_skipped(self):
        p = adoption.plan_adoption([item("T", has_variants=1), item("V", variant_of="T"),
                                    item("X", stock_uom=None)], [])
        self.assertEqual(p["revisions"], [])
        self.assertEqual(len(p["skipped"]), 3)

    def test_bom_rules(self):
        p = adoption.plan_adoption(
            [item("FG-1")],
            [bom("B1", "FG-1", [("EXT", 1)], docstatus=0), bom("B2", "NOPE", []),
             bom("B3", "FG-1", [("EXT", 1)], is_active=0), bom("B4", "FG-1", [("EXT", 3)])])
        self.assertEqual([b["erpnext_bom"] for b in p["boms"]], ["B3", "B4"])
        self.assertEqual(p["boms"][0]["state"], "Obsolete")
        self.assertEqual(p["boms"][0]["lines"][0]["component"], "EXT")  # non-PLM part stays an Item
        self.assertEqual(len({b["name"] for b in p["boms"]}), 2)
        reasons = {s["name"]: s["reason"] for s in p["skipped"]}
        self.assertEqual(reasons["B1"], "not submitted")

    def test_deterministic_order(self):
        a = adoption.plan_adoption(self.items, self.boms)
        b = adoption.plan_adoption(list(reversed(self.items)), self.boms)
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()


class TestAdoptApiSource(unittest.TestCase):
    def test_api_is_whitelisted_and_permission_checked(self):
        import os
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "chatnext_plm", "integration", "adopt.py")
        with open(path) as fh:
            src = fh.read()
        self.assertIn("@frappe.whitelist()\ndef adopt_existing(dry_run=1", src)
        self.assertIn("PermissionError", src)
        self.assertIn("MANAGER", src)
