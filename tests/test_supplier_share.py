# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Only the supplier can acknowledge a share, and only what was shared with them."""

import sys
import types
import unittest

from tests.fake_frappe import FrappeTest, Row

CONTROLLER = "chatnext_plm.doctype.plm_supplier_share.plm_supplier_share"


class TestShareIntegrity(FrappeTest):
    def setUp(self):
        super().setUp()

        class Document(Row):
            def get_doc_before_save(self):
                return self.get("_before")

        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = Document
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        self.frappe.utils.today = lambda: "2026-01-20"
        self.cls = self.load(CONTROLLER).PLMSupplierShare

    def share(self, **changes):
        saved = Row(user="s@example.com", item_revision="P-A", shared_on="2026-01-01",
                    acknowledged=1, acknowledged_on="2026-01-02 00:00:00")
        return self.cls(dict(saved, _before=saved, **changes))

    def ack(self, doc):
        doc.validate()
        return doc.acknowledged, doc.acknowledged_on, doc.shared_on

    def test_a_new_share_starts_unacknowledged(self):
        doc = self.share()
        doc["_before"] = None
        self.assertEqual(self.ack(doc), (0, None, "2026-01-20"))

    def test_a_save_cannot_set_or_clear_the_acknowledgement(self):
        kept = (1, "2026-01-02 00:00:00", "2026-01-01")
        self.assertEqual(self.ack(self.share(acknowledged=0, acknowledged_on=None,
                                             shared_on="2020-01-01")), kept)
        doc = self.share()
        doc["_before"] = Row(doc["_before"], acknowledged=0, acknowledged_on=None)
        self.assertEqual(self.ack(doc), (0, None, "2026-01-01"))

    def test_sharing_something_else_needs_a_new_acknowledgement(self):
        for change in ({"item_revision": "P-B"}, {"user": "other@example.com"}):
            self.assertEqual(self.ack(self.share(**change)), (0, None, "2026-01-20"), change)


if __name__ == "__main__":
    unittest.main()
