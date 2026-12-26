# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Released assemblies that still use a superseded component revision."""
import json
import pathlib
import unittest

from tests.fake_frappe import FrappeTest

APP = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/chatnext_plm"
REPORT = "chatnext_plm.report.plm_superseded_components.plm_superseded_components"


class TestSupersededComponents(FrappeTest):
    def setUp(self):
        super().setUp()

        def revision(part, letter, state):
            return {"name": part + "-" + letter, "part_number": part, "revision": letter,
                    "title": part + " title", "state": state}

        self.frappe.tables["PLM Item Revision"] = [
            revision("ASM", "A", "Released"), revision("OLD", "A", "Obsolete"),
            revision("P", "A", "Obsolete"), revision("P", "B", "Released"),
            revision("P", "C", "Draft"), revision("GONE", "A", "Obsolete"),
            revision("OK", "A", "Released")]

    def rows(self, *boms):
        """boms: (bom, parent revision, state, components)."""
        self.frappe.tables["PLM BOM"] = [
            {"name": n, "item_revision": r, "state": s} for n, r, s, _ in boms]
        self.frappe.tables["PLM BOM Line"] = [
            {"parent": n, "parenttype": "PLM BOM", "component_type": "PLM Item Revision",
             "component": c, "qty": 2} for n, _, _, components in boms for c in components]
        return [(r["bom"], r["component"], r["current_revision"])
                for r in self.load(REPORT).execute()[1]]

    def test_lists_obsolete_components_with_the_current_revision(self):
        self.assertEqual(self.rows(("B1", "ASM-A", "Released", ["P-A", "OK-A", "GONE-A"])),
                         [("B1", "GONE-A", None), ("B1", "P-A", "P-B")])

    def test_only_released_boms_of_live_assemblies(self):
        self.assertEqual(self.rows(("B1", "ASM-A", "Draft", ["P-A"]),
                                   ("B2", "ASM-A", "Obsolete", ["P-A"]),
                                   ("B3", "OLD-A", "Released", ["P-A"])), [])

    def test_an_erpnext_item_named_like_an_obsolete_revision_is_not_listed(self):
        self.rows(("B1", "ASM-A", "Released", ["P-A"]))
        self.frappe.tables["PLM BOM Line"][0]["component_type"] = "Item"
        self.assertEqual(self.load(REPORT).execute()[1], [])

    def test_a_component_the_caller_may_not_open_has_no_title(self):
        self.hide("PLM Item Revision", "P-A", "P-B")
        self.assertEqual(self.rows(("B1", "ASM-A", "Released", ["P-A", "GONE-A"])),
                         [("B1", "GONE-A", None), ("B1", "P-A", "P-B")])
        rows = self.load(REPORT).execute()[1]
        self.assertEqual([(r["assembly_title"], r["component_title"]) for r in rows],
                         [("ASM title", "GONE title"), ("ASM title", None)])

    def test_no_boms(self):
        self.assertEqual(self.rows(), [])

    def test_is_listed_in_the_sidebar(self):
        sidebar = json.loads((APP / "sidebar/chatnext_plm/chatnext_plm.json").read_text())
        self.assertIn("PLM Superseded Components",
                      [i.get("link_to") for i in sidebar["items"]])


if __name__ == "__main__":
    unittest.main()
