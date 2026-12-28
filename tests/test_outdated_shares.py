# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Who was given an earlier revision of a part and not the current one."""
import unittest

from tests.fake_frappe import FrappeTest

REPORT = "chatnext_plm.report.plm_outdated_supplier_shares.plm_outdated_supplier_shares"


class TestOutdatedShares(FrappeTest):
    def setUp(self):
        super().setUp()

        def revision(part, letter, state, released_on):
            return {"name": part + "-" + letter, "part_number": part, "revision": letter,
                    "state": state, "released_on": released_on}

        self.frappe.tables["PLM Item Revision"] = [
            revision("P", "A", "Obsolete", "2026-01-01"), revision("P", "B", "Obsolete", "2026-01-02"),
            revision("P", "C", "Released", "2026-01-03"), revision("P", "D", "Draft", None),
            revision("Q", "A", "Obsolete", "2026-01-01")]
        self.frappe.tables["Has Role"] = [
            {"role": "PLM Supplier", "parenttype": "User", "parent": u} for u in ("a", "b")]
        self.frappe.tables["User"] = [{"name": u, "enabled": 1} for u in ("a", "b", "c")]

    def rows(self, *shares):
        self.frappe.tables["PLM Supplier Share"] = [
            {"user": u, "item_revision": r, "acknowledged": a} for u, r, a in shares]
        return [(r["user"], r["shared_revision"], r["current_revision"], r["confirmed"])
                for r in self.load(REPORT).execute()[1]]

    def test_lists_the_latest_old_revision_once(self):
        self.assertEqual(self.rows(("a", "P-A", 0), ("a", "P-B", 1), ("b", "P-A", 0)),
                         [("a", "P-B", "P-C", 1), ("b", "P-A", "P-C", 0)])

    def test_leaves_out_suppliers_who_have_the_current_revision(self):
        self.assertEqual(self.rows(("a", "P-A", 1), ("a", "P-C", 0)), [])

    def test_leaves_out_parts_with_nothing_released(self):
        self.assertEqual(self.rows(("a", "Q-A", 1)), [])

    def test_leaves_out_users_who_are_disabled_or_lost_the_role(self):
        self.frappe.tables["User"][0]["enabled"] = 0
        self.assertEqual(self.rows(("a", "P-A", 1), ("b", "P-A", 0), ("c", "P-A", 0)),
                         [("b", "P-A", "P-C", 0)])

    def test_leaves_out_parts_the_caller_may_not_open(self):
        self.hide("PLM Item Revision", "P-A", "P-B", "P-C", "P-D")
        self.assertEqual(self.rows(("a", "P-A", 1)), [])

    def test_no_shares(self):
        self.assertEqual(self.rows(), [])


if __name__ == "__main__":
    unittest.main()
