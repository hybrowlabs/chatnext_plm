# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Every /plm page words its dates as "24 Dec", with the year only outside this one (#569)."""

import datetime
import glob
import json
import os
import re
import unittest

from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest

PAGES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "studio", "plm", "studio_page", "*", "*.json")
#: Stored dates and times. The APIs send a worded field beside each for the screens.
STORED = re.compile(r"\.(released_on|effective_date|submitted_on|decided_on|acknowledged_on|"
                    r"timestamp|creation|modified)\b")


def _shown(node):
    """Every text a component is given, which is what a reader sees."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "componentProps":
                yield from (v for v in value.values() if isinstance(v, str))
            yield from _shown(value)
    elif isinstance(node, list):
        for value in node:
            yield from _shown(value)


class TestPagesShowWordedDates(unittest.TestCase):
    def test_no_screen_binds_a_stored_date(self):
        raw = set()
        for path in glob.glob(PAGES):
            with open(path) as handle:
                page = json.load(handle)
            for text in _shown(page["blocks"]):
                if any(STORED.search(expr) for expr in re.findall(r"\{\{(.*?)\}\}", text, re.S)):
                    raw.add((os.path.basename(path), text))
        self.assertEqual(sorted(raw), [])


class TestShortTime(unittest.TestCase):
    def test_words_a_stored_time(self):
        today = datetime.date(2026, 12, 24)
        self.assertEqual(persona.short_time("2026-12-24 17:30:05.123", today), "24 Dec, 17:30")
        self.assertEqual(persona.short_time("2025-01-02 09:05:00", today), "2 Jan 2025, 09:05")
        self.assertEqual(persona.short_time(None, today), "")


class TestApisSendWordedDates(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager", "PLM Planner", "PLM Admin"]
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "title": "Plate", "state": "Approved", "effective_date": "2001-01-25",
             "modified": "2001-01-01 10:00:00"}]

    def test_upcoming_and_ready_changes(self):
        upcoming, = self.load("api.planner").get_upcoming_releases()
        self.assertEqual(upcoming["effective"], "25 Jan 2001")
        ready, = self.load("api.manager").get_today()["ready"]
        self.assertEqual(ready["effective"], "25 Jan 2001")

    def test_sync_log(self):
        self.frappe.tables["PLM Sync Log"] = [
            {"name": "L1", "result": "Failed", "source_doctype": "PLM BOM", "source": "B1",
             "timestamp": "2001-01-25 09:05:11"}]
        self.frappe.tables["PLM BOM"] = [{"name": "B1", "sync_status": "Failed"}]
        admin = self.load("api.admin")
        self.assertEqual(admin.get_sync_log()[0]["when"], "25 Jan 2001, 09:05")
        self.assertEqual(admin.get_health()["sync_failures"][0]["tried"], "25 Jan 2001, 09:05")


if __name__ == "__main__":
    unittest.main()
