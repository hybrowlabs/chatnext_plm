# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""#614: long names and narrow windows, such as a tablet, never put text over other text."""
import unittest

from tests.test_navigation import blocks, named, pages

PAGES = {route: page["blocks"][0] for route, page in pages().items()}


class TestNarrowWindows(unittest.TestCase):
    def test_every_table_row_grows_with_a_long_name(self):
        for route, page in PAGES.items():
            for row in named(page, "ListRow"):
                self.assertEqual(row["baseStyles"].get("height"), "auto", route)

    def test_the_part_page_stacks_its_columns_when_they_do_not_fit(self):
        columns = [b for b in blocks(PAGES["part"])
                   if [c.get("baseStyles", {}).get("flex") for c in b.get("children", [])]
                   == ["999 1 40rem", "1 1 20rem"]]
        self.assertEqual([c["baseStyles"].get("flexWrap") for c in columns], ["wrap"])

    def test_only_a_name_is_cut_short_and_never_the_label_of_an_action(self):
        for route, page in PAGES.items():
            for cell in named(page, "ListCell"):
                for button in named(cell, "Button"):
                    is_name = "{{" in button["componentProps"]["label"]
                    self.assertEqual("maxWidth" in button.get("baseStyles", {}), is_name,
                                     (route, button["componentProps"]["label"]))
