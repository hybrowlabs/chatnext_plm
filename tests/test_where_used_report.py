# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Where Used picks a part revision and says what each parent is."""
import json
import pathlib

from tests.fake_frappe import FrappeTest

REPORT = (pathlib.Path(__file__).resolve().parents[1]
          / "chatnext_plm/chatnext_plm/report/plm_where_used/plm_where_used.json")


class TestWhereUsedReport(FrappeTest):
    def test_component_is_picked_from_the_part_revisions(self):
        component = json.loads(REPORT.read_text())["filters"][0]
        self.assertEqual((component["fieldtype"], component.get("options")),
                         ("Link", "PLM Item Revision"))

    def test_parents_have_a_title_and_state(self):
        self.frappe.roles = ["PLM Manager"]
        self.frappe.tables.update({
            "PLM BOM": [{"name": "B1", "item_revision": "TOP", "state": "Released"}],
            "PLM BOM Line": [{"parent": "B1", "parenttype": "PLM BOM", "component": "PART",
                              "component_type": "PLM Item Revision", "qty": 1}],
            "PLM Item Revision": [{"name": "TOP", "title": "Pump", "state": "Released"}]})
        report = self.load("chatnext_plm.report.plm_where_used.plm_where_used")
        columns, data, _ = report.execute({"component": "PART"})
        self.assertEqual((data[0]["title"], data[0]["state"]), ("Pump", "Released"))
        self.assertLessEqual({"title", "state"}, {c["fieldname"] for c in columns})
