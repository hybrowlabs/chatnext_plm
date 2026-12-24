# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A Draft ECO names the BOMs of its revisions, so release does not leave one behind."""
import copy
import unittest

from tests.test_eco_release_controller import ECOControllerCase


def bom(revision, state):
    return {"name": "BOM-" + revision, "item_revision": revision, "state": state}


class TestBomFill(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.revisions(("P-A", "Released"), ("P-B", "Draft"), ("P-C", "Draft"))

    def draft(self, to="P-B", **values):
        doc = self.eco(state="Draft", items=(("P-A", to),), decision="Pending")
        doc.affected_items[0].update(values)
        doc._before = copy.deepcopy(doc)
        return doc

    def filled(self, doc):
        doc.validate()
        row = doc.affected_items[0]
        return row.get("bom_from"), row.get("bom_to")

    def boms(self, *rows):
        self.frappe.tables["PLM BOM"] = [bom(*row) for row in rows]

    def test_new_and_replaced_boms_are_filled_in(self):
        self.boms(("P-A", "Released"), ("P-B", "Draft"))
        self.assertEqual(self.filled(self.draft()), ("BOM-P-A", "BOM-P-B"))

    def test_the_old_bom_stays_when_there_is_no_new_one(self):
        for state in (None, "Cancelled", "Obsolete"):
            self.boms(("P-A", "Released"), *([("P-B", state)] if state else []))
            self.assertEqual(self.filled(self.draft()), (None, None), state)

    def test_an_old_bom_picked_by_hand_is_kept(self):
        self.boms(("P-A", "Released"))
        self.assertEqual(self.filled(self.draft(bom_from="BOM-P-A")), ("BOM-P-A", None))

    def test_changing_the_target_revision_replaces_its_bom(self):
        self.boms(("P-A", "Released"), ("P-B", "Draft"), ("P-C", "Draft"))
        doc = self.draft("P-C", bom_from="BOM-P-A", bom_to="BOM-P-B")
        self.assertEqual(self.filled(doc), ("BOM-P-A", "BOM-P-C"))

    def test_a_frozen_eco_is_not_rewritten(self):
        self.boms(("P-A", "Released"), ("P-B", "Draft"))
        doc = self.eco(state="Approved")
        self.assertEqual(self.filled(doc), (None, None))


if __name__ == "__main__":
    unittest.main()
