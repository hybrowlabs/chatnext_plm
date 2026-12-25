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
        # The pages in studio/ are loaded by frappe.studio, which frappe ships from 16.60.0.
        self.assertIn('frappe = ">=16.60.0,<17.0.0"', block.group(1))
        self.assertIn('erpnext = ">=16.0.0,<17.0.0"', block.group(1))

    def test_studio_dependency_is_documented(self):
        for doc in ("README.md", "docs/08-user-guide.md"):
            text = (ROOT / doc).read_text()
            for words in ("Frappe Studio", "16.60.0"):
                self.assertIn(words, text, doc)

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
        self.assertIn('"has_permission": "chatnext_plm.api.common.has_desk_app_permission"',
                      block.group(1))

    def test_apps_screen_tile_has_a_logo_that_ships_with_the_app(self):
        text = (ROOT / "chatnext_plm" / "hooks.py").read_text()
        logo = re.search(r'"logo": "/assets/chatnext_plm/([^"]+)"', text)
        self.assertIsNotNone(logo)
        self.assertIn("<svg", (ROOT / "chatnext_plm" / "public" / logo.group(1)).read_text())
        # The tile of the /plm pages, and their browser tab, take it from the Studio App.
        studio = json.loads((ROOT / "studio" / "plm" / "plm.json").read_text())
        self.assertEqual(studio.get("favicon"), "/assets/chatnext_plm/" + logo.group(1))


class TestDeskNavigation(unittest.TestCase):
    """v16 builds an app's desk rail from its Dock record and standard workspaces."""

    def setUp(self):
        package = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm"
        self.dock = package / "dock" / "chatnext_plm" / "chatnext_plm.json"
        self.workspaces = [
            json.loads(p.read_text())
            for p in (package / "chatnext_plm" / "workspace").glob("*/*.json")
        ]

    def test_dock_pins_every_workspace(self):
        dock = json.loads(self.dock.read_text())
        self.assertEqual((dock["doctype"], dock["app"], dock["standard"]), ("Dock", "chatnext_plm", 1))
        self.assertEqual({i["link_type"] for i in dock["items"]}, {"Workspace"})
        self.assertEqual(
            sorted(i["link_to"] for i in dock["items"]), sorted(w["name"] for w in self.workspaces)
        )

    def test_workspaces_are_standard_app_content(self):
        for workspace in self.workspaces:
            self.assertEqual((workspace.get("type"), workspace.get("standard")), ("Workspace", 1),
                             workspace["name"])


if __name__ == "__main__":
    unittest.main()
