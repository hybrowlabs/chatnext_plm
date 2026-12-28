# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Facts about Frappe/ERPNext v16 that the app relies on but cannot import here."""
import json
import pathlib
import unittest

from chatnext_plm.logic import custom_fields, impact, open_work, sync

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE = ROOT / "chatnext_plm" / "chatnext_plm"
#: Work Order statuses of a submitted order that still has production to do.
OPEN = {"Not Started", "In Process", "Stock Reserved", "Stock Partially Reserved"}


class TestOpenWorkOrders(unittest.TestCase):
    def test_reserved_orders_count_as_open(self):
        self.assertEqual(set(impact.OPEN_WORK_ORDER_STATES), OPEN)
        self.assertEqual(set(open_work.OPEN_WORK_ORDER_STATUSES), OPEN | {"Draft"})

    def test_no_second_copy_of_the_list(self):
        for path in (ROOT / "chatnext_plm").rglob("*.py"):
            if path.name != "open_work.py":
                self.assertNotIn('"In Process"', path.read_text(), str(path.relative_to(ROOT)))


class TestBomScrap(unittest.TestCase):
    def test_scrap_is_written_to_a_field_that_exists(self):
        # BOM Item has no scrap field of its own, so unknown keys are dropped on insert.
        plan = sync.plan_bom_sync(
            {"state": "Released", "name": "B", "lines": [{"component": "C", "qty": 1, "scrap_percent": 5}]},
            lambda name, kind: name, "P")
        row = plan["payload"]["items"][0]
        self.assertNotIn("scrap", row)
        self.assertEqual(row["plm_scrap_percent"], 5.0)
        self.assertIn(("BOM Item", "plm_scrap_percent"),
                      {(f["dt"], f["fieldname"]) for f in custom_fields.custom_fields()})


class TestDashboardPath(unittest.TestCase):
    def test_dashboards_sit_where_sync_dashboards_reads(self):
        # sync_dashboards only reads <module>/<scrubbed module>_dashboard/<name>/<name>.json
        path = MODULE / "chatnext_plm_dashboard" / "plm_overview" / "plm_overview.json"
        self.assertTrue(path.exists())
        self.assertEqual(json.loads(path.read_text())["doctype"], "Dashboard")
        self.assertFalse((MODULE / "dashboard").exists())


if __name__ == "__main__":
    unittest.main()
