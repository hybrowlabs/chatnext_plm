# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The synthetic catalogue that adoption is timed with."""

import sys
import types
import unittest
from unittest import mock


class TestCatalogue(unittest.TestCase):
    def setUp(self):
        with mock.patch.dict(sys.modules, {"frappe": types.ModuleType("frappe")}):
            sys.modules.pop("chatnext_plm.demo.catalogue", None)
            from chatnext_plm.demo import catalogue
        self.catalogue = catalogue

    def test_its_boms_have_different_components_and_no_loop(self):
        rows = self.catalogue.bom_rows(500, 50)
        self.assertEqual(len(rows), 50)
        made = {parent for parent, _components in rows}
        for _parent, components in rows:
            self.assertEqual(len(set(components)), self.catalogue.LINES)
            self.assertFalse(made & set(components))

    def test_it_needs_enough_items(self):
        with self.assertRaises(ValueError):
            self.catalogue.bom_rows(50, 50)
