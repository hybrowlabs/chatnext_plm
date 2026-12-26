# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""scripts/first_hour_check.py: what can be verified without a bench (#796)."""
import importlib.util
import pathlib
import re
import sys
import unittest

from chatnext_plm.logic import first_change, setup_profiles, team

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
SOURCE = (SCRIPTS / "first_hour_check.py").read_text()


def load():
    sys.path.insert(0, str(SCRIPTS))
    try:
        spec = importlib.util.spec_from_file_location("first_hour_check", SCRIPTS / "first_hour_check.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(SCRIPTS))


class TestFirstHourCheck(unittest.TestCase):
    def test_every_button_and_field_is_on_a_shipped_page(self):
        pages = "".join(p.read_text() for p in (ROOT / "studio").glob("*/studio_page/*/*.json"))
        guided = set(re.findall(r'guided\(\w+, "([^"]+)"', SOURCE))
        self.assertLessEqual(guided, set(first_change.OPEN))
        pressed = set(re.findall(r'\.click\("([^"]+)"', SOURCE)) - {"Open the Item"}
        self.assertGreater(len(pressed), 10)
        for label in pressed | set(re.findall(r'\.(?:fill|choose)\("([^"]+)"', SOURCE)):
            # A button can have two names, such as with and without email.
            self.assertTrue('"label": "%s"' % label in pages or "? '%s' : '" % label in pages, label)
        for label in re.findall(r'\.confirm\("([^"]+)"', SOURCE):
            self.assertIn("confirmLabel: '%s'" % label, pages)

    def test_it_expects_what_the_starting_site_has(self):
        check = load()
        self.assertEqual((check.ITEMS, check.BOMS), (500, 50))
        self.assertIn("make(**FIRST_HOUR)", (ROOT / "chatnext_plm/demo/catalogue.py").read_text())
        self.assertIn('PART = "%s"' % check.PART, (ROOT / "chatnext_plm/api/first_change.py").read_text())

    def test_the_two_people_can_finish_a_change_of_the_chosen_setup(self):
        check = load()
        self.assertIn('"%s"' % setup_profiles.PROFILES["small_team"]["title"], SOURCE)
        holders = team.with_invited({}, [(email, role) for email, _, role in check.PEOPLE])
        self.assertEqual(team.gaps(setup_profiles.PROFILES["small_team"]["approver_roles"], holders), [])

    def test_the_guide_uses_the_names_on_the_screens(self):
        guide = " ".join((ROOT / "docs" / "15-your-first-hour.md").read_text().split())
        pages = "".join(p.read_text() for p in (ROOT / "studio").glob("*/studio_page/*/*.json"))
        shown = pages + "".join((ROOT / "chatnext_plm/logic" / name).read_text() for name in (
            "first_change.py", "setup_steps.py", "setup_profiles.py", "team.py", "custom_fields.py",
            "../permissions_matrix.py"))
        names = set(re.findall(r"\*\*([^*]+)\*\*", guide)) - {"bold"}
        self.assertGreater(len(names), 20)
        self.assertEqual({name for name in names if name not in shown}, set())
        for label in re.findall(r'\.(?:click|confirm)\("([^"]+)"', SOURCE):
            self.assertIn("**%s**" % label, guide)

    def test_the_site_is_always_dropped(self):
        text = (SCRIPTS / "first_hour_check.sh").read_text()
        self.assertLess(text.index("trap cleanup EXIT"), text.index("first_hour_site.sh \"$SITE\""))
        self.assertIn('drop-site "$SITE"', text)


if __name__ == "__main__":
    unittest.main()
