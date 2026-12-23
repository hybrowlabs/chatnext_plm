# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import unittest

from chatnext_plm.logic import variants as v


def tpl(**kw):
    base = {"name": "PN-9-A", "part_number": "PN-9", "revision": "A", "state": "Released",
            "is_template": 1, "attributes": ["Colour", "Size"], "item_group": "Products",
            "stock_uom": "Nos", "title": "Tee"}
    base.update(kw)
    return base


def var(**kw):
    base = {"name": "PN-9-R-L-A", "part_number": "PN-9-R-L", "revision": "A", "state": "Released",
            "variant_of": "PN-9", "attribute_values": {"Colour": "Red", "Size": "L"},
            "item_group": "Products", "stock_uom": "Nos", "title": "Tee Red L"}
    base.update(kw)
    return base


class TestVariants(unittest.TestCase):
    def test_suffix(self):
        self.assertEqual(v.variant_suffix({"Colour": "Dark Red", "Size": "L"}, ["Colour", "Size"]), "DarkRed-L")

    def test_template_validation(self):
        self.assertEqual(v.validate_template(tpl()), [])
        self.assertTrue(v.validate_template(tpl(attributes=[])))
        self.assertTrue(v.validate_template(tpl(attributes=["a", "a"])))
        self.assertTrue(v.validate_template(tpl(variant_of="X")))

    def test_variant_validation(self):
        self.assertEqual(v.validate_variant(var(), tpl()), [])
        self.assertIn("Template revision not found.", v.validate_variant(var(), None))
        self.assertTrue(v.validate_variant(var(), tpl(state="Draft")))
        self.assertTrue(v.validate_variant(var(), tpl(is_template=0)))
        self.assertIn("Missing", v.validate_variant(var(attribute_values={"Colour": "Red"}), tpl())[0])
        self.assertIn("Unknown", v.validate_variant(var(attribute_values={"Colour": "R", "Size": "L", "X": 1}), tpl())[0])

    def test_duplicate_combination(self):
        sib = [{"name": "other", "attribute_values": {"Colour": "red", "Size": "l"}}]
        errs = v.validate_variant(var(), tpl(), sib)
        self.assertIn("already exists", errs[0])
        self.assertEqual(v.validate_variant(var(), tpl(), [{"name": var()["name"], "attribute_values": var()["attribute_values"]}]), [])

    def test_earlier_revision_of_the_same_part_is_not_a_duplicate(self):
        rev = var()
        sib = [{"name": "older", "part_number": rev["part_number"],
                "attribute_values": rev["attribute_values"]}]
        self.assertEqual(v.validate_variant(rev, tpl(), sib), [])

    def test_item_plans(self):
        p = v.plan_variant_item_sync(tpl())
        self.assertEqual(p["action"], "create")
        self.assertEqual(p["values"]["has_variants"], 1)
        p = v.plan_variant_item_sync(var(), tpl())
        self.assertEqual(p["values"]["variant_of"], "PN-9")
        self.assertEqual(p["values"]["attributes"][0], {"attribute": "Colour", "attribute_value": "Red"})

    def test_blocked_and_plain(self):
        self.assertEqual(v.plan_variant_item_sync(var(), None)["action"], "blocked")
        plain = {"name": "P-A", "part_number": "P", "revision": "A", "state": "Released",
                 "item_group": "g", "stock_uom": "Nos"}
        self.assertNotIn("has_variants", v.plan_variant_item_sync(plain)["values"])


if __name__ == "__main__":
    unittest.main()
