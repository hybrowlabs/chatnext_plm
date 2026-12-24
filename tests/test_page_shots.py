# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""scripts/page_shots.py: it must cover every page and notice a broken one."""
import json
import pathlib
import unittest

from tests.test_bench_check import SCRIPT
from tests.test_release_steps import script_with_siblings

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGES = [json.loads(p.read_text()) for p in ROOT.glob("studio/*/studio_page/*/*.json")]


class TestPageShots(unittest.TestCase):
    def setUp(self):
        self.shots = script_with_siblings("page_shots")

    def test_every_page_of_one_record_says_which_records_it_shows(self):
        missing = [p["route"] for p in PAGES
                   if ":name" in p["route"] and p["route"].split("/")[1] not in self.shots.RECORDS]
        self.assertEqual(missing, [])

    def test_a_page_is_opened_at_desktop_and_phone_width(self):
        self.assertEqual([v["width"] for v in self.shots.WIDTHS.values()], [1280, 390])

    def test_a_record_page_takes_the_first_record(self):
        found = list(self.shots.addresses(["/plm/part/:name", "/plm/admin"],
                                          lambda doctype: "A/1"))
        self.assertEqual(found, [("/plm/part/:name", "/plm/part/A%2F1"),
                                 ("/plm/admin", "/plm/admin")])

    def test_a_page_without_a_record_has_no_address(self):
        found = list(self.shots.addresses(["/plm/request/:name"], lambda doctype: None))
        self.assertEqual(found, [("/plm/request/:name", None)])

    def test_it_names_what_is_broken(self):
        problems = self.shots.problems_of(
            errors=["boom"], answers=[("/api/method/x", 500), ("/assets/a.png", 404)],
            overflow=40, text="")
        self.assertEqual(problems, ["boom", "/api/method/x answered 500",
                                    "40px wider than the window", "nothing on the page"])

    def test_a_missing_realtime_server_is_not_a_broken_page(self):
        self.assertEqual(self.shots.problems_of(
            errors=["WebSocket connection to 'ws://x/socket.io/' failed"], answers=[],
            overflow=0, text="Parts"), [])

    def test_bench_check_takes_the_pictures_before_the_flows_change_the_records(self):
        text = SCRIPT.read_text()
        self.assertLess(text.index('scripts/page_shots.py'), text.index("bench_flows.setup"))
        self.assertIn('[ -n "${PAGE_SHOTS_DIR:-}$UI_CHANGED" ]', text)


if __name__ == "__main__":
    unittest.main()
