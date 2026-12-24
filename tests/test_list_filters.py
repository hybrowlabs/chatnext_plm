# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""List views filter by state and ECO (docs/01 F10)."""
import json
import pathlib
import unittest

DOCTYPES = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm" / "chatnext_plm" / "doctype"


class TestListFilters(unittest.TestCase):
    def test_parts_and_boms_filter_by_state_and_eco(self):
        for name in ("plm_item_revision", "plm_bom"):
            fields = json.loads((DOCTYPES / name / f"{name}.json").read_text())["fields"]
            offered = {f.get("fieldname") for f in fields if f.get("in_standard_filter")}
            self.assertLessEqual({"state", "eco"}, offered, name)


if __name__ == "__main__":
    unittest.main()
