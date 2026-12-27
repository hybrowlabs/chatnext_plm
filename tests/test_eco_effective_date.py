# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The Effective Date decides when the daily job releases, so approval must not leave it open."""

import unittest

from tests.test_eco_release_controller import ECOControllerCase


class TestEffectiveDate(ECOControllerCase):
    def change(self, state, old, new, *roles):
        self.frappe.get_roles = lambda user=None: list(roles)
        doc = self.eco(state=state)
        doc._before.effective_date, doc.effective_date = old, new
        doc._guard_content(doc._before)

    def test_only_a_manager_moves_or_clears_it_after_draft(self):
        for state in ("In Approval", "Approved"):
            for new in (None, "2026-01-01"):
                with self.assertRaises(self.frappe.ValidationError):
                    self.change(state, "2027-03-01", new, "PLM Engineer", "PLM Approver")

    def test_a_manager_can_move_it(self):
        for role in ("PLM Manager", "PLM Administrator", "System Manager"):
            self.change("Approved", "2027-03-01", "2027-01-05", role)

    def test_nobody_moves_it_after_release_or_cancellation(self):
        for state in ("Released", "Cancelled"):
            for role in ("PLM Manager", "PLM Administrator", "System Manager"):
                with self.subTest(state, role=role), self.assertRaisesRegex(
                        self.frappe.ValidationError, "Released or Cancelled"):
                    self.change(state, "2027-03-01", "2027-01-05", role)
            self.change(state, "2027-03-01", "2027-03-01", "PLM Manager")

    def test_a_rejected_change_can_come_back_so_a_manager_can_move_it(self):
        self.change("Rejected", "2027-03-01", "2027-01-05", "PLM Manager")

    def test_it_is_open_while_the_eco_is_a_draft(self):
        self.change("Draft", "2027-03-01", None, "PLM Engineer")

    def test_saving_the_same_date_is_not_a_change(self):
        # The stored value is a date; a form sends text.
        self.change("Approved", "2027-03-01", "2027-03-01", "PLM Approver")
        self.change("Approved", None, "", "PLM Approver")


if __name__ == "__main__":
    unittest.main()
