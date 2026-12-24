# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

import json
import os
import sys
import types

from tests.fake_frappe import FrappeTest, Row

PATH = os.path.join(os.path.dirname(__file__), "..", "chatnext_plm", "chatnext_plm", "doctype",
                    "plm_settings", "plm_settings.json")


class TestPartNumberSeriesSetting(FrappeTest):
    def setUp(self):
        super().setUp()
        self.checked = []
        checked = self.checked

        class NamingSeries:
            def __init__(self, series):
                self.series = series

            def validate(self):
                checked.append(self.series)
                if "!" in self.series:
                    raise ValueError("bad series")

        document = types.ModuleType("frappe.model.document")
        document.Document = Row
        naming = types.ModuleType("frappe.model.naming")
        naming.NamingSeries = NamingSeries
        sys.modules.update({"frappe.model": types.ModuleType("frappe.model"),
                            "frappe.model.document": document, "frappe.model.naming": naming})
        self.settings = self.load("chatnext_plm.doctype.plm_settings.plm_settings").PLMSettings

    def test_the_series_is_checked_with_the_framework_rules(self):
        self.settings(part_number_series=" ACME-.#### ").validate()
        self.assertEqual(self.checked, ["ACME-.####"])
        with self.assertRaises(ValueError):
            self.settings(part_number_series="A!.##").validate()

    def test_field_placeholders_are_refused(self):
        # An empty or unknown field renders as nothing, giving numbers like "-001".
        for series in (".{nofield}.-.###", "{title}.###", "PN-}.##"):
            with self.assertRaises(self.frappe.ValidationError, msg=series):
                self.settings(part_number_series=series).validate()

    def test_an_empty_series_is_allowed(self):
        self.settings(part_number_series="").validate()
        self.assertEqual(self.checked, [])

    def test_the_field_defaults_to_the_current_series(self):
        with open(PATH) as handle:
            doctype = json.load(handle)
        field = next(f for f in doctype["fields"] if f["fieldname"] == "part_number_series")
        self.assertEqual((field["fieldtype"], field["default"]), ("Data", "PN-.#####"))
        self.assertIn("part_number_series", doctype["field_order"])
