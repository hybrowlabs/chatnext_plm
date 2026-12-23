# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""bench refuses to fetch an app that does not declare its Frappe versions."""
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


if __name__ == "__main__":
    unittest.main()
