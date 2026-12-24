# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A List row's slot props hide page variables of the same name, in scripts and conditions."""
import json
import unittest

from chatnext_plm.logic import studio_pages

ROW_SCOPE = {"item", "index", "active", "selected", "value"}


class TestRowScope(unittest.TestCase):
    def test_no_page_variable_is_named_like_a_row_prop(self):
        for path, content in studio_pages.files().items():
            if not path.endswith(".json"):
                continue
            record = json.loads(content)
            names = {v["variable_name"] for v in record.get("variables") or []}
            self.assertFalse(names & ROW_SCOPE, path)


if __name__ == "__main__":
    unittest.main()
