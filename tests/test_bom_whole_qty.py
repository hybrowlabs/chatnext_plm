# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""ERPNext refuses a fraction of a whole-number unit, so PLM must refuse it first."""

import sys
import types

from tests.fake_frappe import FrappeTest, Row


class TestWholeQuantity(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables = {
            "UOM": [{"name": "Nos", "must_be_whole_number": 1}, {"name": "Kg", "must_be_whole_number": 0}],
            "PLM Item Revision": [{"name": "P-A", "stock_uom": "Nos"}],
            "Item": [{"name": "GLUE", "stock_uom": "Kg"}],
        }
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = object
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        self.module = self.load("chatnext_plm.doctype.plm_bom.plm_bom")

    def check(self, component, qty, uom=None, component_type="PLM Item Revision"):
        line = Row(idx=1, component_type=component_type, component=component, qty=qty, uom=uom)
        self.module.PLMBOM._check_whole_quantities(Row(lines=[line]))

    def test_fraction_of_the_part_unit_is_refused(self):
        with self.assertRaisesRegex(self.frappe.ValidationError, "Row 1.*1.5.*Nos"):
            self.check("P-A", 1.5)

    def test_fraction_of_the_row_unit_is_refused(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.check("GLUE", 0.5, uom="Nos", component_type="Item")

    def test_whole_numbers_and_divisible_units_pass(self):
        self.check("P-A", 2.0)
        self.check("GLUE", 0.25, component_type="Item")
        self.check("P-A", 1.5, uom="Kg")
