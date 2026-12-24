# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A part that has an ERPNext Item keeps its unit of measure across revisions."""
import sys
import types

from tests.fake_frappe import FrappeTest

CONTROLLER = "chatnext_plm.doctype.plm_item_revision.plm_item_revision"


class TestUnitOfMeasure(FrappeTest):
    def setUp(self):
        super().setUp()

        class Document:
            def __init__(self, **kw):
                self.__dict__.update(kw)

            def get(self, key):
                return self.__dict__.get(key)

        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = Document
        naming = types.ModuleType("frappe.model.naming")
        naming.make_autoname = None
        sys.modules.update({"frappe.model": model, "frappe.model.document": document,
                            "frappe.model.naming": naming})
        self.controller = self.load(CONTROLLER)
        self.frappe.tables["Item"] = [{"name": "PN-1", "stock_uom": "Nos"}]
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "PN-1-A", "part_number": "PN-1", "erpnext_item": "PN-1"},
            {"name": "PN-1-B", "part_number": "PN-1", "erpnext_item": None}]

    def save(self, stock_uom, before="Draft", state="Draft", part="PN-1"):
        values = {"doctype": "PLM Item Revision", "part_number": part, "stock_uom": stock_uom}
        doc = self.controller.PLMItemRevision(**values, state=state)
        doc.check_unit(self.controller.frappe._dict(dict(values, state=before)))

    def test_a_new_revision_cannot_change_the_unit_of_a_synced_part(self):
        for before, state in (("Draft", "Draft"), ("Draft", "In Review"), ("In Review", "Released")):
            with self.assertRaises(self.frappe.ValidationError):
                self.save("Kg", before, state)

    def test_the_same_unit_and_a_part_without_an_item_are_accepted(self):
        self.save("Nos")
        self.save("Kg", part="PN-2")

    def test_cancelling_and_retiring_stay_possible(self):
        self.save("Kg", "Draft", "Cancelled")
        self.save("Kg", "Released", "Obsolete")
