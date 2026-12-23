# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""bench refuses to fetch an app that does not declare its Frappe versions."""
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestV16Packaging(unittest.TestCase):
    def test_pyproject_declares_v16_dependencies(self):
        text = (ROOT / "pyproject.toml").read_text()
        block = re.search(r"^\[tool\.bench\.frappe-dependencies\]\n((?:\w+ *=.*\n)+)", text, re.M)
        self.assertIsNotNone(block)
        for app in ("frappe", "erpnext"):
            self.assertIn('%s = ">=16.0.0,<17.0.0"' % app, block.group(1))

    def test_no_sql_functions_written_as_strings(self):
        # v16 rejects "count(name) as n" in fields; the dict form is required.
        pattern = re.compile(r"""["'](count|sum|avg|min|max)\(""", re.I)
        hits = [str(p.relative_to(ROOT)) for p in (ROOT / "chatnext_plm").rglob("*.py")
                if pattern.search(p.read_text())]
        self.assertEqual(hits, [])

    def test_report_filters_use_mandatory(self):
        # The Report Filter field is "mandatory"; "reqd" is silently dropped on import.
        for path in (ROOT / "chatnext_plm").glob("*/report/*/*.json"):
            for row in json.loads(path.read_text()).get("filters", []):
                self.assertNotIn("reqd", row, path.name)

    def test_app_appears_on_the_v16_apps_screen(self):
        # Without add_to_apps_screen an installed app has no tile to open it from.
        text = (ROOT / "chatnext_plm" / "hooks.py").read_text()
        block = re.search(r"^add_to_apps_screen = (\[.*?\n\])", text, re.M | re.S)
        self.assertIsNotNone(block)
        self.assertIn('"name": "chatnext_plm"', block.group(1))
        self.assertIn('"title": "Chatnext PLM"', block.group(1))


if __name__ == "__main__":
    unittest.main()
