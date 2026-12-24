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


if __name__ == "__main__":
    unittest.main()
