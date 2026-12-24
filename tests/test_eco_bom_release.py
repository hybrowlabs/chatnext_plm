# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The BOM half of an ECO release, against the fake frappe."""

import unittest

from tests.fake_frappe import Row
from tests.test_eco_release_controller import ECOControllerCase, Line


class TestBOMRelease(ECOControllerCase):
    def setUp(self):
        super().setUp()
        # The assembly sorts before its sub-assembly, so name order alone would be wrong.
        self.frappe.tables["PLM BOM"] = [
            self.bom("BOM-A-1", "A-A", "Released"),
            self.bom("BOM-A-2", "A-B", "Draft"),
            self.bom("BOM-S-1", "S-A", "In Review"),
        ]
        self.frappe.tables["PLM BOM Line"] = [
            {"parent": "BOM-A-2", "parenttype": "PLM BOM", "component": "S-A", "qty": 1, "idx": 1}]
        self.saved, self.changed, self.fail_on = [], [], None
        self.frappe.get_hooks = lambda name: ["app.changed"] if name == "plm_lifecycle_events" else []
        self.frappe.get_attr = lambda path: lambda *args: self.changed.append(args)

    def bom(self, name, revision, state):
        return {"name": name, "item_revision": revision, "state": state, "eco": None,
                "bom_type": "Manufacturing"}

    def release(self, *pairs):
        eco = self.controller.PLMECO(
            name="ECO-1",
            affected_items=[Line(bom_from=old, bom_to=new) for old, new in pairs])
        self.frappe.get_doc = lambda doctype, name: self.bom_doc(name)
        eco._release_affected_boms()

    def bom_doc(self, name):
        doc = Row(next(b for b in self.frappe.tables["PLM BOM"] if b["name"] == name))

        def save(ignore_permissions=False):
            if name == self.fail_on:
                raise self.frappe.ValidationError("refused")
            self.saved.append((name, self.frappe.flags.plm_eco_release, ignore_permissions))
            self.frappe.db.set_value("PLM BOM", name, {"state": doc.state, "eco": doc.eco})

        doc.save = save
        doc.add_comment = lambda kind, text: None  # a state written directly is noted on the timeline
        return doc

    def states(self):
        return {b["name"]: (b["state"], b["eco"]) for b in self.frappe.tables["PLM BOM"]}

    def test_sub_assemblies_release_first_and_the_replaced_bom_becomes_obsolete(self):
        self.release(("BOM-A-1", "BOM-A-2"), (None, "BOM-S-1"))
        self.assertEqual(self.saved, [("BOM-S-1", True, True), ("BOM-A-2", True, True)])
        self.assertEqual(self.states(), {
            "BOM-A-1": ("Obsolete", None),
            "BOM-A-2": ("Released", "ECO-1"),
            "BOM-S-1": ("Released", "ECO-1")})
        self.assertIn(("PLM BOM", "BOM-A-1", "Released", "Obsolete"), self.changed)
        self.assertFalse(self.frappe.flags.plm_eco_release)

    def test_an_already_released_target_is_left_alone(self):
        self.release(("BOM-A-1", "BOM-A-1"))
        self.assertEqual(self.saved, [])
        self.assertEqual(self.states()["BOM-A-1"], ("Released", None))

    def test_an_eco_without_boms_changes_nothing(self):
        self.release((None, None))
        self.assertEqual(self.saved, [])

    def test_a_refused_bom_stops_the_release_and_clears_the_flag(self):
        self.fail_on = "BOM-A-2"
        with self.assertRaises(self.frappe.ValidationError):
            self.release(("BOM-A-1", "BOM-A-2"))
        self.assertFalse(self.frappe.flags.plm_eco_release)
        self.assertEqual(self.states()["BOM-A-1"], ("Released", None))

    def test_a_cycle_is_refused_before_anything_is_saved(self):
        self.frappe.tables["PLM BOM Line"].append(
            {"parent": "BOM-S-1", "parenttype": "PLM BOM", "component": "A-B", "qty": 1, "idx": 1})
        with self.assertRaises(self.frappe.ValidationError):
            self.release((None, "BOM-A-2"), (None, "BOM-S-1"))
        self.assertEqual(self.saved, [])


if __name__ == "__main__":
    unittest.main()
