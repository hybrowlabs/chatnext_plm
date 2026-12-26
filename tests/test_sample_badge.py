# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The pages say which part, BOM, document and change is sample data (#792)."""
import os
import unittest

from tests.test_studio_app import APP_DIR, blocks, load

#: page folder: what its badge reads
PAGES = {"part": "part.data?.part?.is_sample", "bom_editor": "bom.data?.is_sample",
         "document_check_in": "document.data?.is_sample", "change": "change.data?.eco?.is_sample",
         "review": "review.data?.eco?.is_sample"}


class TestSampleBadge(unittest.TestCase):
    def test_each_page_shows_it_for_sample_data_only(self):
        for page, value in PAGES.items():
            with self.subTest(page=page):
                tree = load(os.path.join(APP_DIR, "studio_page", page, page + ".json"))
                shown = [b.get("visibilityCondition") for b in blocks(tree)
                         if b["componentName"] == "Badge" and b["componentProps"].get("label") == "Sample"]
                self.assertEqual(shown, [value])


if __name__ == "__main__":
    unittest.main()
