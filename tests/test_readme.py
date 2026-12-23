# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The README covers what a new user needs and does not drift from the code."""
import importlib
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text()
APP = ROOT / "chatnext_plm"


class TestReadme(unittest.TestCase):
    def test_has_the_core_sections(self):
        headings = re.findall(r"^## (.+)$", README, re.M)
        for name in ("Features", "Architecture", "Requirements", "Install", "Quickstart",
                     "Configuration", "Usage examples", "Known limits", "Development and contributing",
                     "Licence and support"):
            self.assertIn(name, headings)

    def test_relative_links_exist(self):
        targets = re.findall(r"\]\((?!https?:|#)([^)]+)\)", README)
        self.assertTrue(targets)
        for target in targets:
            self.assertTrue((ROOT / target).exists(), target)

    def test_names_every_role_and_report(self):
        for role in json.loads((APP / "fixtures" / "role.json").read_text()):
            self.assertIn(role["name"], README)
        for path in (APP / "chatnext_plm" / "report").glob("*/*.json"):
            self.assertIn(json.loads(path.read_text())["name"], README)

    def test_install_uses_the_published_repository(self):
        published = "https://github.com/hybrowlabs/chatnext_plm"
        for path in (ROOT / "README.md", ROOT / "docs" / "08-user-guide.md"):
            text = path.read_text()
            self.assertIn("get-app " + published, text, path.name)
            self.assertNotIn("git.hybrowlabs.com", text, path.name)

    def test_recovery_warns_against_migrating_a_half_installed_site(self):
        for doc in (README, (ROOT / "docs" / "08-user-guide.md").read_text()):
            text = " ".join(doc.replace("*", "").split())
            self.assertIn("Do not run `bench migrate` first", text)
            self.assertNotIn("--force", text)

    def test_screenshots_are_shown_with_alt_text(self):
        shown = dict((path, alt) for alt, path in re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", README))
        for path in (ROOT / "docs" / "images").glob("*.png"):
            self.assertTrue(shown.get("docs/images/" + path.name), path.name)

    def test_dotted_paths_resolve(self):
        paths = re.findall(r"`(chatnext_plm(?:\.\w+)+)`", README)
        self.assertTrue(paths)
        for dotted in paths:
            module, name = dotted.rsplit(".", 1)
            source = ROOT.joinpath(*module.split(".")).with_suffix(".py").read_text()
            self.assertRegex(source, r"(?m)^def %s\(" % name)


if __name__ == "__main__":
    unittest.main()
