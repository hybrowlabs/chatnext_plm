# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""scripts/page_shots.py: it must cover every page and notice a broken one."""
import json
import pathlib
import unittest
from unittest import mock

from chatnext_plm.logic import persona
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
        self.assertEqual([v["width"] for v in self.shots.WIDTHS.values()], [1440, 390])

    def test_a_record_page_takes_the_first_record(self):
        found = list(self.shots.addresses(["/plm/part/:name", "/plm/admin"],
                                          lambda doctype, filters: "A/1"))
        self.assertEqual(found, [("/plm/part/:name", "/plm/part/A%2F1"),
                                 ("/plm/admin", "/plm/admin")])

    def test_a_page_without_a_record_has_no_address(self):
        found = list(self.shots.addresses(["/plm/request/:name"], lambda doctype, filters: None))
        self.assertEqual(found, [("/plm/request/:name", None)])

    def test_the_impact_page_takes_an_open_change(self):
        # The page refuses a Draft or finished change, which is not a broken page.
        asked = []
        list(self.shots.addresses(["/plm/impact/:name", "/plm/change/:name"],
                                  lambda *args: asked.append(args)))
        self.assertEqual(asked, [
            ("PLM ECO", {"state": ["in", list(persona.ECO_OPEN_STATES)]}), ("PLM ECO", {})])

    def test_a_layer_that_ignores_the_pointer_is_not_the_content(self):
        # A closed Dialog leaves one over the whole window.
        self.assertIn('pointerEvents !== "none"', self.shots.MEASURE)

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

    def test_a_console_error_names_its_address(self):
        # Chrome's text for a refused connection has no address; without it the realtime
        # server the check site lacks fails every page.
        message = mock.Mock(type="error", text="Failed to load resource: net::ERR_CONNECTION_REFUSED",
                            location={"url": "http://x:9000/socket.io/?EIO=4"})
        page = mock.Mock()
        page.on.side_effect = lambda event, handler: event == "console" and handler(message)
        page.evaluate.side_effect = lambda script: (
            {"overflow": 0, "hidden": 0, "text": "Parts"} if script == self.shots.MEASURE
            else {"faults": ["raw date: 2026-12-24"], "tabs": ["Today"]})
        context = mock.Mock(**{"new_page.return_value": page})
        # The layout faults and tabs are passed on.
        self.assertEqual(self.shots.open_page(context, "u", self.shots.WIDTHS["phone"], "p.png"),
                         (["raw date: 2026-12-24"], ["Today"]))
        message.location = {"url": "http://x/api/method/gone"}
        self.assertIn("/api/method/gone",
                      self.shots.open_page(context, "u", self.shots.WIDTHS["phone"], "p.png")[0][0])

    def test_the_bom_pages_open_a_part_that_has_one(self):
        # A newest part without a BOM would show both pages empty.
        asked = []
        list(self.shots.addresses(["/plm/bom/:name", "/plm/compare/:name"],
                                  lambda *args: asked.append(args)))
        # The page of a Released BOM has no edit buttons.
        self.assertEqual(asked, [("PLM BOM", {"state": "Draft"})] * 2)
        self.assertEqual(self.shots.FIELDS["PLM BOM"], "item_revision")

    def test_the_raise_change_page_opens_a_draft_on_no_change_order(self):
        # Any other part shows a refusal and not the form. The later revisions are on change
        # orders; bench_flows.setup makes a first revision that is on none.
        asked = []
        list(self.shots.addresses(["/plm/new-change/:name"], lambda *args: asked.append(args)))
        self.assertEqual(asked, [("PLM Item Revision", {
            "state": "Draft", "previous_revision": ["is", "not set"]})])

    def test_a_page_without_a_record_fails_the_check(self):
        context = mock.Mock()
        context.request.get.return_value.json.return_value = {"data": []}
        with mock.patch.object(self.shots, "routes", return_value=["/plm/request/:name"]), \
                mock.patch.object(self.shots.capture, "sign_in", return_value=context), \
                mock.patch.dict("os.environ", {"ADMIN_PASSWORD": "synthetic"}):
            self.assertEqual(self.shots.every_page(None, "", ROOT),
                             ["/plm/request/:name: the site has no record to open"])

    def test_the_pictures_are_taken_between_making_the_records_and_changing_them(self):
        text = SCRIPT.read_text()
        self.assertLess(text.index("bench_flows.setup"), text.index("scripts/page_shots.py"))
        self.assertLess(text.index("scripts/page_shots.py"), text.index("scripts/flow_check.py"))

    def test_the_role_homes_are_opened_once_their_users_exist(self):
        text = SCRIPT.read_text()
        self.assertLess(text.index("bench_flows.setup"), text.index("--roles"))
        self.assertLess(text.index("--roles"), text.index("scripts/flow_check.py"))

    def test_the_supplier_also_opens_the_part_shared_with_them(self):
        # Administrator has no shares, so the run over every page shows only a refusal there.
        shared = mock.Mock(**{"get.return_value.json.return_value": {"message": [{"name": "A/1"}]}})
        self.assertEqual(self.shots.pages_of("supplier", shared, "http://x"),
                         {"supplier": "/plm/supplier",
                          "supplier-shared-part": "/plm/shared-part/A%2F1"})
        self.assertIn("/shared-part/:name", [p["route"] for p in PAGES])

    def test_a_supplier_without_a_shared_part_fails_the_check(self):
        none = mock.Mock(**{"get.return_value.json.return_value": {"message": []}})
        with self.assertRaisesRegex(AssertionError, "No part is shared"):
            self.shots.pages_of("supplier", none, "http://x")

    def test_other_roles_open_their_home_only(self):
        self.assertEqual(self.shots.pages_of("manager", mock.Mock(), "http://x"),
                         {"manager": "/plm/manager"})


if __name__ == "__main__":
    unittest.main()
