# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""A rejected ECO keeps the reason when it goes back to Draft."""

import unittest

from tests import test_eco_release_controller as release


class TestRejectionHistory(release.ECOControllerCase):
    def rework(self):
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))
        doc = self.eco(state="Rejected", decision="Rejected")
        row = doc.approvals[0]
        row.user, row.comment = "qa@example.com", "Tolerance <0.1 is missing"
        doc.approvals.append(release.Line(approver_role="PLM Quality Manager", decision="Pending"))
        doc._before.approvals = [release.Line(a) for a in doc.approvals]
        self.comments = []
        doc.add_comment = lambda kind, text: self.comments.append((kind, text))
        doc.state = "Draft"
        doc.save()
        return doc

    def test_the_decisions_move_to_the_timeline(self):
        self.assertEqual(self.rework().approvals, [])
        [(kind, text)] = self.comments
        self.assertEqual(kind, "Comment")
        self.assertIn("PLM Approver", text)
        self.assertIn("qa@example.com", text)
        self.assertIn("Tolerance &lt;0.1 is missing", text)

    def test_rows_nobody_decided_are_left_out(self):
        self.rework()
        self.assertNotIn("PLM Quality Manager", self.comments[0][1])


if __name__ == "__main__":
    unittest.main()
