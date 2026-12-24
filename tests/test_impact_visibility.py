# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The impact summary carries ERPNext figures, which a Viewer must not see."""

import json
import pathlib
import unittest

from chatnext_plm import permissions_matrix as pm

ECO_JSON = (pathlib.Path(__file__).resolve().parents[1]
            / "chatnext_plm/chatnext_plm/doctype/plm_eco/plm_eco.json")


class TestImpactVisibility(unittest.TestCase):
    def test_the_field_is_restricted(self):
        eco = json.loads(ECO_JSON.read_text())
        field = next(f for f in eco["fields"] if f["fieldname"] == "impact_summary")
        self.assertEqual(field.get("permlevel"), 1)
        readers = {p["role"] for p in eco["permissions"] if p["permlevel"] == 1 and p.get("read")}
        everyone = {p["role"] for p in eco["permissions"] if p["permlevel"] == 0 and p.get("read")}
        self.assertEqual(readers, everyone - {pm.VIEWER})

    def test_nobody_writes_it_by_hand(self):
        eco = json.loads(ECO_JSON.read_text())
        self.assertEqual([p["role"] for p in eco["permissions"]
                          if p["permlevel"] == 1 and p.get("write")], [])



class TestImpactStaysOutOfHistory(unittest.TestCase):
    """Frappe returns a record's Version rows without field-level filtering."""

    def version(self, doctype):
        from chatnext_plm.logic import history

        data = {"changed": [["impact_summary", None, "Open work orders: 1"],
                            ["state", "Draft", "In Approval"]], "added": []}
        return json.loads(history.without_private_changes(doctype, json.dumps(data)))

    def test_the_figures_are_dropped_and_other_changes_kept(self):
        self.assertEqual(self.version("PLM ECO")["changed"], [["state", "Draft", "In Approval"]])

    def test_other_doctypes_are_left_alone(self):
        self.assertEqual(len(self.version("PLM BOM")["changed"]), 2)

    def test_the_hook_is_registered(self):
        from chatnext_plm import hooks

        self.assertEqual(hooks.doc_events["Version"]["before_insert"],
                         "chatnext_plm.integration.guards.version_before_insert")

if __name__ == "__main__":
    unittest.main()
