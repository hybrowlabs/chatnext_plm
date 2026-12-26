# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The warning on a Work Order or Subcontracting Order with a superseded BOM (docs/03 section 6)."""

import unittest

from tests.fake_frappe import FrappeTest, Row


class TestWorkOrderWarning(FrappeTest):
    def setUp(self):
        super().setUp()
        self.messages = []
        self.frappe.msgprint = lambda message, **k: self.messages.append(message)
        self.frappe.tables.update({
            "BOM": [{"name": "BOM-ERP-A", "plm_bom": "BOM-P-A"},
                    {"name": "BOM-ERP-HAND", "plm_bom": None}],
            "PLM BOM": [{"name": "BOM-P-A", "state": "Obsolete", "item_revision": "P-A"},
                        {"name": "BOM-P-B", "state": "Released", "item_revision": "P-B",
                         "erpnext_bom": "BOM-ERP-B"}],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P", "state": "Obsolete"},
                                  {"name": "P-B", "part_number": "P", "state": "Released"}],
        })
        self.guards = self.load("integration.guards")

    def save(self, bom_no, item=None):
        self.messages.clear()
        self.guards.work_order_warning(Row(bom_no=bom_no, production_item=item))
        return self.messages

    def test_superseded_bom_warns_and_names_the_replacement(self):
        [message] = self.save("BOM-ERP-A")
        for part in ("BOM-ERP-A", "P-B", "BOM-ERP-B"):
            self.assertIn(part, message)

    def test_old_revision_warns_even_if_its_bom_was_not_replaced(self):
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-A", "state": "Released",
                                          "item_revision": "P-A"}]
        [message] = self.save("BOM-ERP-A")
        self.assertIn("P-B", message)

    def test_current_and_unmanaged_boms_are_quiet(self):
        self.assertEqual(self.save("BOM-ERP-HAND"), [])
        self.assertEqual(self.save(None), [])
        self.frappe.tables["PLM BOM"][0]["state"] = "Released"
        self.frappe.tables["PLM Item Revision"][0]["state"] = "Released"
        self.assertEqual(self.save("BOM-ERP-A"), [])

    def test_no_warning_without_a_released_successor(self):
        self.frappe.tables["PLM Item Revision"][1]["state"] = "Draft"
        self.assertEqual(self.save("BOM-ERP-A"), [])

    def test_an_obsolete_part_without_a_successor_warns(self):
        self.frappe.tables["PLM Item Revision"][1]["state"] = "Draft"
        self.frappe.tables["Item"] = [{"name": "OLD <b>", "plm_lifecycle_state": "Obsolete"},
                                      {"name": "LIVE", "plm_lifecycle_state": "Released"},
                                      {"name": "HAND", "plm_lifecycle_state": None}]
        for bom_no in ("BOM-ERP-A", "BOM-ERP-HAND", None):
            [message] = self.save(bom_no, "OLD <b>")
            self.assertTrue(message.startswith("OLD &lt;b&gt; is obsolete in PLM."), message)
            self.assertEqual(self.save(bom_no, "LIVE") + self.save(bom_no, "HAND"), [])

    def test_only_one_message_is_shown(self):
        self.frappe.tables["Item"] = [{"name": "P", "plm_lifecycle_state": "Obsolete"}]
        [message] = self.save("BOM-ERP-A", "P")
        self.assertIn("superseded", message)

    def test_a_retired_bom_of_a_current_revision_is_not_called_superseded(self):
        self.frappe.tables["PLM Item Revision"] = [{"name": "P-A", "part_number": "P", "state": "Released"}]
        self.assertEqual(self.save("BOM-ERP-A"),
                         ["BOM-ERP-A is retired in PLM, but revision P-A is still released."])

    def subcontract(self, *rows):
        self.messages.clear()
        self.guards.subcontracting_warning(Row(doctype="Subcontracting Order", items=[
            Row(bom=bom, item_code=item) for bom, item in rows]))
        return self.messages

    def test_a_subcontracting_order_warns_once_for_each_superseded_bom(self):
        [message] = self.subcontract(("BOM-ERP-A", "P"), ("BOM-ERP-HAND", "HAND"), ("BOM-ERP-A", "P"))
        for part in ("BOM-ERP-A", "P-B", "BOM-ERP-B"):
            self.assertIn(part, message)

    def test_a_subcontracting_order_with_a_current_bom_or_without_rows_is_quiet(self):
        self.frappe.tables["BOM"].append({"name": "BOM-ERP-B", "plm_bom": "BOM-P-B"})
        self.assertEqual(self.subcontract(("BOM-ERP-B", "P"), (None, "P")), [])
        self.assertEqual(self.subcontract(), [])

    def test_a_subcontracting_order_warns_about_an_obsolete_part_as_well(self):
        self.frappe.tables["Item"] = [{"name": "OLD", "plm_lifecycle_state": "Obsolete"}]
        superseded, obsolete = self.subcontract(("BOM-ERP-A", "P"), ("BOM-ERP-HAND", "OLD"))
        self.assertIn("superseded", superseded)
        self.assertIn("obsolete in PLM: OLD.", obsolete)

    def test_the_hook_is_registered(self):
        hooks = self.load("hooks")
        # ERPNext's own validate rejects a deactivated BOM, so the warning must run first
        # for the user to learn which revision replaced it.
        self.assertEqual(hooks.doc_events["Work Order"],
                         {"before_validate": "chatnext_plm.integration.guards.work_order_warning"})
        self.assertEqual(hooks.doc_events["Subcontracting Order"],
                         {"before_validate": "chatnext_plm.integration.guards.subcontracting_warning"})


if __name__ == "__main__":
    unittest.main()
