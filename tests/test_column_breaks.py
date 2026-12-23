# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Layout fields must not print placeholder headings on forms."""
import json
import pathlib
import unittest

DOCTYPES = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/chatnext_plm/doctype"


class TestColumnBreaks(unittest.TestCase):
    def test_column_breaks_have_no_heading(self):
        labelled = [(path.stem, field["fieldname"])
                    for path in DOCTYPES.glob("*/*.json")
                    for field in json.loads(path.read_text()).get("fields", [])
                    if field["fieldtype"] == "Column Break" and field.get("label")]
        self.assertEqual(labelled, [])


if __name__ == "__main__":
    unittest.main()
