# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""A component on several BOM lines is compared as a whole."""

import unittest

from chatnext_plm.logic.bom import describe_diff, diff_lines


def line(qty=1, **values):
    return dict({"component": "R", "qty": qty}, **values)


class TestRepeatedLines(unittest.TestCase):
    def changes(self, old, new):
        return describe_diff(diff_lines(old, new))

    def test_a_change_on_the_second_line_is_shown(self):
        old = [line(reference_designator="R1"), line(reference_designator="R2")]
        new = [line(reference_designator="R1"), line(reference_designator="R7")]
        self.assertEqual(self.changes(old, new), ["Changed R: reference designator R1, R2 → R1, R7"])

    def test_scrap_and_phantom_of_every_line_count(self):
        old = [line(), line()]
        new = [line(), line(scrap_percent=5, is_phantom=1)]
        self.assertEqual(self.changes(old, new),
                         ["Changed R: scrap percent 0 → 0, 5, is phantom no → no, yes"])

    def test_order_and_splitting_of_lines_are_no_change(self):
        a, b = line(reference_designator="R1"), line(reference_designator="R2")
        self.assertEqual(self.changes([a, b], [b, a]), [])
        self.assertEqual(self.changes([line(2, uom="Nos", scrap_percent=5)],
                                      [line(uom="Nos", scrap_percent=5)] * 2), [])


if __name__ == "__main__":
    unittest.main()
