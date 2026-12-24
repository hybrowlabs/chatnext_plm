# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The parts list shows a release date as the mock-ups do: "24 Dec", not "2026-12-24"."""
import json
import unittest

from tests.fake_frappe import FrappeTest
from tests.test_studio_app import pages


class TestPartsListDates(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "P-A", "part_number": "P", "revision": "A", "title": "Plate",
             "state": "Released", "stock_uom": "Nos", "released_on": "2026-03-01 10:00:00",
             "modified": "2026-03-01 10:00:00"}]
        self.frappe.utils.nowdate = lambda: "2026-04-01"

    def test_the_search_sends_the_short_date(self):
        self.frappe.roles = ["PLM Engineer"]
        (row,) = self.load("api.engineer").search_parts("")
        self.assertEqual(row["released"], "1 Mar")

    def test_the_viewer_search_sends_it_too(self):
        self.frappe.roles = ["PLM Viewer"]
        (row,) = self.load("api.viewer").search_parts("")
        self.assertEqual(row["released"], "1 Mar")
        (page,) = [json.dumps(p) for p in pages().values() if p["route"] == "/viewer"]
        self.assertIn("{{ item.released }}", page)

    def test_the_parts_list_shows_it(self):
        (page,) = [json.dumps(p) for p in pages().values() if p["route"] == "/parts"]
        self.assertIn("released || 'Not yet'", page)


if __name__ == "__main__":
    unittest.main()
