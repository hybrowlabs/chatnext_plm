# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Studio's Badge shows an unknown theme as gray, so a page must not ask for one."""
import inspect
import re
import unittest

from chatnext_plm.logic import studio_pages


class TestBadgeThemes(unittest.TestCase):
    def test_no_page_asks_for_a_colour_the_badge_lacks(self):
        self.assertEqual(re.findall(r"'(?:orange|yellow)'", inspect.getsource(studio_pages)), [])


if __name__ == "__main__":
    unittest.main()
