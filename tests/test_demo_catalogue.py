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

    def test_variants_get_one_colour_each_and_a_second_call_adds_nothing(self):
        made = {}
        frappe = self.catalogue.frappe
        frappe.db = types.SimpleNamespace(
            commit=lambda: None,
            exists=lambda doctype, key: (doctype, key["item"] if isinstance(key, dict) else key) in made)
        frappe.get_all = lambda doctype, **kw: ["Any"]

        def get_doc(values):
            def insert(**kw):
                name = values.get("item_code") or values.get("item") or values.get(
                    "item_group_name") or values.get("attribute_name")
                self.assertNotIn((values["doctype"], name), made)
                made[(values["doctype"], name)] = values
                return types.SimpleNamespace(submit=lambda: None)

            return types.SimpleNamespace(insert=insert)

        frappe.get_doc = get_doc
        self.catalogue.make_variants()
        self.catalogue.make_variants()
        variants = [v for v in made.values() if v.get("variant_of")]
        self.assertEqual([v["attributes"][0]["attribute_value"] for v in variants], ["Red", "Blue", "Green"])
        self.assertTrue(all(("BOM", v["item_code"]) in made for v in variants))
        self.assertNotEqual(made[("Item", "CAT-T")]["item_group"], variants[0]["item_group"])

    def test_the_first_hour_starts_with_500_items_and_50_boms(self):
        made = []
        self.catalogue._make_group = lambda name: None
        self.catalogue._make_item = lambda code, name, **values: made.append(("Item", code))
        self.catalogue._make_bom = lambda parent, components: made.append(("BOM", parent))
        self.catalogue.frappe.db = types.SimpleNamespace(
            commit=lambda: None, exists=lambda *a: True,
            count=lambda doctype, filters=None: sum(kind == doctype for kind, _name in set(made)))
        with mock.patch("builtins.print") as said:
            self.catalogue.make_first_hour()
        said.assert_called_once_with("500 Items, 50 BOMs")

    def test_it_needs_enough_items(self):
        with self.assertRaises(ValueError):
            self.catalogue.bom_rows(50, 50)
