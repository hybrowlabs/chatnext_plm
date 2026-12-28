# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The warning on a Purchase Order or Material Request with an obsolete part (docs/03 section 6)."""

import unittest

from tests.fake_frappe import FrappeTest, Row


class TestBuyingWarning(FrappeTest):
    def setUp(self):
        super().setUp()
        self.messages = []
        self.frappe.msgprint = lambda message, **k: self.messages.append(message)
        self.frappe.tables["Item"] = [
            {"name": "OLD", "plm_lifecycle_state": "Obsolete"},
            {"name": "OLDER", "plm_lifecycle_state": "Obsolete"},
            {"name": "LIVE", "plm_lifecycle_state": "Released"},
            {"name": "HAND", "plm_lifecycle_state": None},
        ]
        self.guards = self.load("integration.guards")

    def save(self, *codes, doctype="Purchase Order", **values):
        self.guards.buying_warning(Row(doctype=doctype, items=[Row(item_code=code) for code in codes], **values))
        return self.messages

    def test_one_message_names_each_obsolete_part_once(self):
        [message] = self.save("OLDER", "LIVE", "OLD", "OLD")
        self.assertIn("OLD, OLDER.", message)
        self.assertNotIn("LIVE", message)

    def test_live_parts_and_items_outside_plm_are_quiet(self):
        self.assertEqual(self.save("LIVE", "HAND"), [])

    def test_an_order_without_items_is_quiet(self):
        self.assertEqual(self.save(), [])
        self.assertEqual(self.save(None), [])

    def test_the_finished_part_of_a_subcontracting_order_counts(self):
        self.guards.buying_warning(Row(doctype="Purchase Order", items=[Row(item_code="HAND", fg_item="OLD")]))
        self.assertIn("OLD", self.messages[0])

    def test_only_a_request_to_buy_warns(self):
        for kind, count in (("Material Transfer", 0), ("Manufacture", 0), ("Purchase", 1), ("Subcontracting", 1)):
            with self.subTest(kind):
                self.messages.clear()
                self.save("OLD", doctype="Material Request", material_request_type=kind)
                self.assertEqual(len(self.messages), count)

    def test_an_item_code_is_shown_as_text(self):
        self.frappe.tables["Item"].append({"name": "<b>X", "plm_lifecycle_state": "Obsolete"})
        self.assertIn("&lt;b&gt;X", self.save("<b>X")[0])

    def test_the_hooks_are_registered(self):
        events = self.load("hooks").doc_events
        for doctype in ("Purchase Order", "Material Request"):
            self.assertEqual(events[doctype], {"before_validate": "chatnext_plm.integration.guards.buying_warning"})


if __name__ == "__main__":
    unittest.main()
