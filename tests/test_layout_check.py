# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The rendered layout checks of #572. page_shots.py runs them on a site, and first on SAMPLES."""
import os
import re
import unittest
from unittest import mock

from chatnext_plm.logic import persona
from tests.test_release_steps import ROOT, script_with_siblings

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


class TestLayoutCheck(unittest.TestCase):
    def setUp(self):
        self.check = script_with_siblings("layout_check")

    def test_every_fault_it_reports_has_a_bad_page(self):
        reported = {words.split(":")[0].strip() for words in
                    re.findall(r'found\.push\("([^"]+)"', self.check.LAYOUT)}
        self.assertEqual(len(reported), 4)
        for words in reported:
            self.assertTrue(any(fault and words.startswith(fault.split(":")[0])
                                for fault in self.check.SAMPLES), words)

    def test_a_rule_that_finds_nothing_fails_the_run(self):
        page = mock.Mock(**{"evaluate.return_value": {"faults": [], "tabs": []}})
        with self.assertRaisesRegex(AssertionError, "raw date"):
            self.check.check_samples(page)

    def test_a_good_page_with_a_fault_fails_the_run(self):
        page = mock.Mock()
        page.evaluate.side_effect = [{"faults": [f or "raw date"]} for f in self.check.SAMPLES]
        with self.assertRaisesRegex(AssertionError, "None"):
            self.check.check_samples(page)

    @unittest.skipUnless(sync_playwright and os.environ.get("CHROMIUM"), "needs Playwright and CHROMIUM")
    def test_the_rules_in_a_browser(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ["CHROMIUM"])
            self.check.check_samples(browser.new_page())
            browser.close()

    def test_the_tabs_are_compared_with_the_mock_up(self):
        faults = self.check.tab_faults
        self.assertEqual(faults("viewer", ["Search", "Library"]), [])
        self.assertEqual(faults("viewer", ["Search", "Stuck"]), [
            "the viewer's tabs lack Library", "the viewer's tabs have Stuck, which the mock-up has not"])
        self.assertIn("the manager has 6 tabs, at most 5",
                      faults("manager", [*self.check.TABS["manager"], "More"]))

    def test_known_faults_pass_and_fixed_ones_must_be_removed(self):
        known = {"phone-tabs": ["old"], "back-button": ["another script's"]}
        self.assertEqual(self.check.news(["old"], known), [])
        self.assertEqual(self.check.news(["new", "old"], known), ["new"])
        self.assertEqual(self.check.news([], known),
                         ["fixed, so delete it from ui_known_failures.json: old"])

    def test_no_role_is_left_out(self):
        self.assertEqual(set(self.check.TABS), set(persona.BY_KEY))

    def test_each_role_with_a_mock_up_signs_in_and_has_a_home(self):
        users = (ROOT / "chatnext_plm" / "bench_flows.py").read_text()
        for who in self.check.TABS:
            self.assertIn('"%s": "%s"' % (who, persona.BY_KEY[who].role), users)
            self.assertEqual(persona.page_route(persona.BY_KEY[who]), "/plm/" + who)


if __name__ == "__main__":
    unittest.main()
