# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Structural checks that need no bench or site."""
import ast
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = ROOT / "chatnext_plm"


def _hooks_assignments():
    tree = ast.parse((APP / "hooks.py").read_text())
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            out[node.targets[0].id] = ast.literal_eval(node.value)
    return out


class TestSkeleton(unittest.TestCase):
    def test_hooks_metadata(self):
        h = _hooks_assignments()
        self.assertEqual(h["app_name"], "chatnext_plm")
        self.assertEqual(h["app_title"], "Chatnext PLM")
        self.assertEqual(h["app_publisher"], "Hybrowlabs")
        self.assertEqual(h["app_license"], "AGPLv3")
        self.assertIn("erpnext", h["required_apps"])

    def test_module_registered(self):
        mods = (APP / "modules.txt").read_text().split("\n")
        self.assertIn("Chatnext PLM", mods)
        self.assertTrue((APP / "chatnext_plm").is_dir())

    def test_license_file_is_agpl3(self):
        text = (ROOT / "LICENSE").read_text()
        self.assertIn("GNU AFFERO GENERAL PUBLIC LICENSE", text)
        self.assertIn("Version 3, 19 November 2007", text)
        self.assertIn("AGPL-3.0", (ROOT / "pyproject.toml").read_text())

    def test_every_python_file_has_licence_header(self):
        for path in list(APP.rglob("*.py")) + list((ROOT / "tests").rglob("*.py")):
            head = path.read_text()[:400]
            self.assertIn("Copyright (c)", head, str(path))
            self.assertTrue("GNU Affero" in head or "AGPL" in head, str(path))

    def test_all_json_parses(self):
        for path in APP.rglob("*.json"):
            json.loads(path.read_text())

    def test_no_third_party_product_names(self):
        banned = re.compile("|".join(["od" + "oo", "om" + "nia", "casc" + "adia"]), re.I)
        for path in ROOT.rglob("*"):
            rel = path.relative_to(ROOT).parts
            if any(x.startswith(".") for x in rel) or not path.is_file() or path.name == "LICENSE":
                continue
            # TODO(scrub PR): drop this exclusion once docs/ is scrubbed.
            if rel[0] == "docs":
                continue
            try:
                text = path.read_text()
            except UnicodeDecodeError:
                continue
            self.assertIsNone(banned.search(text), str(path))


if __name__ == "__main__":
    unittest.main()
