# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""An ECO row with a BOM from and no BOM to retires that BOM, in ERPNext too."""

import unittest

from chatnext_plm.logic.sync import release_jobs
from tests.test_eco_release_controller import ECOControllerCase, Line


class TestRetireBOM(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-A", "item_revision": "A-A", "state": "Released", "bom_type": "Manufacturing"}]
        self.frappe.tables["PLM BOM Line"] = []

    def test_a_bom_is_retired_when_no_row_has_a_new_one(self):
        eco = self.controller.PLMECO(name="ECO-1", affected_items=[Line(bom_from="BOM-A", bom_to=None)])
        eco._release_affected_boms()
        self.assertEqual(self.frappe.db.get_value("PLM BOM", "BOM-A", "state"), "Obsolete")

    def test_the_retired_bom_is_queued_for_sync(self):
        jobs = release_jobs([{"item_revision_from": "A-A", "item_revision_to": "A-B",
                              "bom_from": "BOM-A", "bom_to": None}])
        self.assertEqual(jobs["boms"], ["BOM-A"])

    def test_a_replaced_bom_is_left_to_the_new_one(self):
        jobs = release_jobs([{"bom_from": "BOM-A", "bom_to": "BOM-B"}])
        self.assertEqual(jobs["boms"], ["BOM-B"])


if __name__ == "__main__":
    unittest.main()
