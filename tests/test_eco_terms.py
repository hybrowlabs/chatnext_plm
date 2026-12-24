# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The wording of what an approver signs off besides the affected items."""
import datetime
import unittest

from chatnext_plm.logic import eco_logic


class TestSignoffTerms(unittest.TestCase):
    def test_nothing_recorded_says_nothing(self):
        self.assertEqual(eco_logic.signoff_terms({}), "")

    def test_an_open_range_has_only_its_start(self):
        eco = {"effectivity_mode": "Lot", "lot_from": "L5"}
        self.assertEqual(eco_logic.signoff_terms(eco), "Effective for lot L5 onwards")

    def test_a_date_range(self):
        eco = {"effectivity_mode": "Date", "effective_from": datetime.date(2027, 1, 1),
               "effective_to": datetime.date(2027, 2, 1)}
        self.assertEqual(eco_logic.signoff_terms(eco), "Effective for date 2027-01-01 to 2027-02-01")

    def test_reads_a_document_which_has_get_but_no_indexing(self):
        class Document:
            change_class, effectivity_mode, serial_from, source_ecr = "Major", "Serial", "SN9", "ECR-1"

            def get(self, key):
                return getattr(self, key, None)

        self.assertEqual(eco_logic.signoff_terms(Document()),
                         "Major change\nEffective for serial SN9 onwards\nAnswers ECR-1")


if __name__ == "__main__":
    unittest.main()
