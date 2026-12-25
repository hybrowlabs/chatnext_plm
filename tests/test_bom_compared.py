# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""#640: what happened to each component since the previous BOM, in one word."""
import unittest

from chatnext_plm.logic.bom import compared


def line(component, qty=1, **more):
    return dict(component=component, qty=qty, **more)


class TestCompared(unittest.TestCase):
    def test_each_kind_of_change(self):
        old = [line("same"), line("qty", 4), line("scrap"), line("gone")]
        new = [line("same"), line("qty", 6), line("scrap", scrap_percent=2), line("new")]
        self.assertEqual(compared(old, new), {
            "same": "Same", "qty": "Quantity", "scrap": "Changed", "gone": "Removed", "new": "Added"})

    def test_quantity_wins_when_more_than_that_changed(self):
        self.assertEqual(compared([line("a", 1)], [line("a", 2, scrap_percent=2)]), {"a": "Quantity"})

    def test_the_lines_of_a_repeated_component_count_together(self):
        self.assertEqual(compared([line("a", 3)], [line("a", 1), line("a", 2)]), {"a": "Same"})


if __name__ == "__main__":
    unittest.main()
