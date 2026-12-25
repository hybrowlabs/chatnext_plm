# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The persona flows of the bench check: what can be verified without a bench."""
import importlib.util
import pathlib
import re
import sys
import unittest
from unittest import mock

from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest, Row

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def flow_check():
    sys.path.insert(0, str(SCRIPTS))
    try:
        spec = importlib.util.spec_from_file_location("flow_check", SCRIPTS / "flow_check.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(SCRIPTS))


class TestBrowserFlows(unittest.TestCase):
    def test_every_button_it_presses_is_on_a_shipped_page(self):
        pages = "".join(p.read_text() for p in (ROOT / "studio").glob("*/studio_page/*/*.json"))
        source = (SCRIPTS / "flow_check.py").read_text()
        buttons = re.findall(r'(?:click\(page, |name=)"([^"]+)"', source)
        in_dialog = {"Release"}
        self.assertEqual(set(buttons) - in_dialog,
                         {"Review", "Approve", "Check and release", "Release now"})
        for label in set(buttons) - in_dialog:
            self.assertIn('"label": "%s"' % label, pages)
        for label in in_dialog:
            self.assertIn("confirmLabel: '%s'" % label, pages)

    def test_the_release_is_confirmed_in_the_dialog_the_page_opens(self):
        """The page asks in a dialog of its own, which a handler for the browser's dialogs never sees."""
        page, check = mock.MagicMock(), flow_check()
        with mock.patch.object(check, "click") as click:
            check.release(page, "")
        opened = [call.kwargs["name"] for call in page.get_by_role.call_args_list]
        self.assertEqual(opened, ["Check and release", "Release now"])
        click.assert_called_once_with(page, "Release", "apply_workflow")

    def test_its_titles_are_the_ones_the_site_is_given(self):
        check = flow_check()
        setup = (ROOT / "chatnext_plm" / "bench_flows.py").read_text()
        for title in (check.CHANGE, check.SHARED, check.HIDDEN):
            self.assertIn('"%s"' % title, setup)

    def test_each_flow_opens_its_personas_own_page(self):
        source = (SCRIPTS / "flow_check.py").read_text()
        for who in ("approver", "manager", "supplier"):
            self.assertIn(persona.page_route(persona.BY_KEY[who]), source)

    def test_the_script_runs_the_flows_between_setup_and_the_result_check(self):
        text = (SCRIPTS / "bench_check.sh").read_text()
        at = text.index("serve --port")
        for step in ("bench_flows.setup", "bench worker", "scripts/flow_check.py", "bench worker",
                     "bench_flows.released"):
            at = text.index(step, at) + len(step)


class TestSiteSide(FrappeTest):
    def setUp(self):
        super().setUp()
        self.flows = self.load("bench_flows")

    def test_refuses_to_write_to_a_site_that_does_not_allow_tests(self):
        self.frappe.conf = {}
        for step in (self.flows.setup, self.flows.released):
            with self.assertRaisesRegex(AssertionError, "allow_tests"):
                step()

    def test_the_personas_it_makes_hold_their_roles_only(self):
        self.assertEqual(self.flows.USERS, {k: persona.BY_KEY[k].role for k in self.flows.USERS})

    def test_no_persona_takes_the_screenshot_user(self):
        # Both are made on one site when a release retakes the screenshots.
        gate = self.load("bench_check")
        self.assertFalse({gate.SCREENSHOT_USER, gate.SCREENSHOT_ENGINEER}
                         & {self.flows.email(who) for who in self.flows.USERS})

    def test_a_change_that_was_not_released_fails(self):
        self.frappe.conf = {"allow_tests": 1}
        self.frappe.db.get_value = lambda doctype, filters, field: "ECO-1"
        self.frappe.get_doc = lambda doctype, name: Row(state="Approved")
        with self.assertRaisesRegex(AssertionError, "change order is Approved"):
            self.flows.released()


if __name__ == "__main__":
    unittest.main()
