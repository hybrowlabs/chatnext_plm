# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Variant rules as the PLM Item Revision controller applies them."""
import sys
import types
import unittest

from tests.fake_frappe import FrappeTest, Row

DT = "PLM Item Revision"


def record(name, state="Draft", **kw):
    row = {"name": name, "part_number": name.rsplit("-", 1)[0], "state": state, "is_template": 0,
           "variant_of": None, "attributes": None, "attribute_values": None}
    row.update(kw)
    return Row(row)


class TestVariantController(FrappeTest):
    def setUp(self):
        super().setUp()
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = type("Document", (), {})
        naming = types.ModuleType("frappe.model.naming")
        naming.make_autoname = lambda series: series
        sys.modules.update({"frappe.model": model, "frappe.model.document": document,
                            "frappe.model.naming": naming})
        self.module = self.load("chatnext_plm.doctype.plm_item_revision.plm_item_revision")

    def template(self, state):
        return record("T-A", state, is_template=1, attributes="Colour")

    def variant(self, name, state="Draft"):
        return record(name, state, variant_of="T", attribute_values='{"Colour": "Red"}')

    def validate(self, row, new=False, before=None):
        doc = self.module.PLMItemRevision()
        doc.__dict__.update(row, doctype=DT)
        doc.is_new = lambda: new
        doc.get = lambda k: doc.__dict__.get(k)
        self.module.PLMItemRevision._validate_variant(doc)

    def tables(self, *rows):
        self.frappe.tables[DT] = list(rows)

    def test_cancelled_variant_frees_its_combination(self):
        self.tables(self.template("Released"), self.variant("V-A", "Cancelled"))
        self.validate(self.variant("W-A"), new=True)

    def test_live_variant_keeps_its_combination(self):
        self.tables(self.template("Released"), self.variant("V-A"))
        with self.assertRaises(Exception):
            self.validate(self.variant("W-A"), new=True)

    def test_variant_of_a_retired_template_can_be_retired(self):
        self.tables(self.template("Obsolete"))
        self.validate(self.variant("V-A", "Obsolete"))
        self.validate(self.variant("V-A", "Cancelled"))

    def test_variant_of_a_retired_template_cannot_advance(self):
        self.tables(self.template("Obsolete"))
        with self.assertRaises(Exception):
            self.validate(self.variant("V-A", "In Review"))

    def test_the_other_variants_are_read_in_one_query(self):
        self.tables(self.template("Released"), *[
            record("V%d-A" % n, variant_of="T", attribute_values='{"Colour": "C%d"}' % n) for n in range(20)])
        loaded, get_doc = [], self.frappe.get_doc
        self.frappe.get_doc = lambda *args: loaded.append(args) or get_doc(*args)
        self.validate(self.variant("W-A"), new=True)
        self.assertEqual(loaded, [(DT, "T-A")])

    def test_adoption_checked_the_variants_already(self):
        self.tables()
        self.frappe.flags["plm_adopting"] = True
        self.validate(self.variant("V-A"), new=True)


if __name__ == "__main__":
    unittest.main()
