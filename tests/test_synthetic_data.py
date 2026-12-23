# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import unittest

from chatnext_plm.demo import synthetic
from chatnext_plm.logic import bom as bomlogic


class TestSynthetic(unittest.TestCase):
    def test_deterministic(self):
        self.assertEqual(synthetic.build_dataset(7), synthetic.build_dataset(7))
        self.assertNotEqual(synthetic.build_dataset(7), synthetic.build_dataset(8))

    def test_unique_names_and_links(self):
        d = synthetic.build_dataset()
        names = [r["name"] for r in d["PLM Item Revision"]]
        self.assertEqual(len(names), len(set(names)))
        known = set(names)
        for b in d["PLM BOM"]:
            self.assertIn(b["item_revision"], known)
            for l in b["lines"]:
                self.assertIn(l["component"], known)
        for e in d["PLM ECO"]:
            for i in e["affected_items"]:
                self.assertIn(i["item_revision_from"], known)
                self.assertIn(i["item_revision_to"], known)

    def test_single_released_per_part(self):
        d = synthetic.build_dataset()
        seen = {}
        for r in d["PLM Item Revision"]:
            if r["state"] == "Released":
                self.assertNotIn(r["part_number"], seen)
                seen[r["part_number"]] = r["name"]

    def test_boms_are_acyclic(self):
        d = synthetic.build_dataset()
        structure = {b["item_revision"]: [{"component": l["component"], "qty": l["qty"]}
                                          for l in b["lines"]] for b in d["PLM BOM"]}
        self.assertIsNone(bomlogic.find_cycle(structure))

    def test_no_real_addresses(self):
        for v in synthetic.USERS.values():
            self.assertTrue(v.endswith("@example.com"))

    def test_load_is_idempotent(self):
        class DB:
            def __init__(self): self.rows = set()
            def exists(self, dt, name): return (dt, name) in self.rows
        class Doc:
            def __init__(self, fr, rec): self.fr, self.rec = fr, rec
            def insert(self, **kw): self.fr.db.rows.add((self.rec["doctype"], self.rec.get("name")))
        class Fr:
            def __init__(self): self.db = DB()
            def get_doc(self, rec): return Doc(self, rec)
        fr = Fr()
        first = synthetic.load(fr)
        self.assertGreater(sum(first.values()), 0)
        # records without explicit names (ECO) are re-created by naming series on a real site
        second = synthetic.load(fr)
        self.assertEqual(second.get("PLM Item Revision", 0), 0)
        self.assertEqual(second.get("PLM BOM", 0), 0)
