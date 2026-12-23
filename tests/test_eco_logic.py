# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import unittest

from chatnext_plm.logic import eco_logic as e


class TestEcoLogic(unittest.TestCase):
	def test_transitions(self):
		self.assertTrue(e.can_transition(e.DRAFT, e.SUBMITTED))
		self.assertFalse(e.can_transition(e.DRAFT, e.RELEASED))
		self.assertFalse(e.can_transition(e.RELEASED, e.DRAFT))
		self.assertTrue(e.can_transition(e.REJECTED, e.DRAFT))
		with self.assertRaises(ValueError):
			e.assert_transition(e.IN_APPROVAL, e.RELEASED)
		with self.assertRaises(ValueError):
			e.assert_transition("Bogus", e.DRAFT)

	def test_every_state_has_transitions_entry(self):
		self.assertEqual(set(e.TRANSITIONS), set(e.STATES))

	def test_build_rows_dedupes_and_keeps(self):
		rows = e.build_approval_rows(
			["A", "B", "A"], existing=[{"approver_role": "B", "decision": "Approved"}]
		)
		self.assertEqual([r["approver_role"] for r in rows], ["A", "B"])
		self.assertEqual(rows[1]["decision"], "Approved")
		self.assertEqual(rows[0]["decision"], "Pending")

	def test_decisions_flow(self):
		rows = e.build_approval_rows(["Eng", "Qual"])
		self.assertEqual(e.apply_decision(rows, ["Eng"], "Approved", "u1"), e.IN_APPROVAL)
		self.assertEqual(e.apply_decision(rows, ["Qual"], "Approved", "u2"), e.APPROVED)

	def test_reject_needs_comment_and_role(self):
		rows = e.build_approval_rows(["Eng"])
		with self.assertRaises(ValueError):
			e.apply_decision(rows, ["Eng"], "Rejected")
		with self.assertRaises(PermissionError):
			e.apply_decision(rows, ["Other"], "Approved")
		self.assertEqual(e.apply_decision(rows, ["Eng"], "Rejected", comment="no"), e.REJECTED)

	def test_cannot_decide_twice(self):
		rows = e.build_approval_rows(["Eng"])
		e.apply_decision(rows, ["Eng"], "Approved")
		with self.assertRaises(PermissionError):
			e.apply_decision(rows, ["Eng"], "Rejected", comment="x")

	def test_empty_approvals_not_approved(self):
		self.assertEqual(e.approval_status([]), "pending")

	def test_release_blockers(self):
		rows = [{"approver_role": "Eng", "decision": "Approved"}]
		items = [{"item_revision_to": "X"}]
		self.assertEqual(e.release_blockers(e.APPROVED, rows, items), [])
		self.assertTrue(e.release_blockers(e.IN_APPROVAL, rows, items))
		self.assertTrue(e.release_blockers(e.APPROVED, [{"decision": "Pending"}], items))
		self.assertTrue(e.release_blockers(e.APPROVED, rows, []))
		self.assertTrue(e.release_blockers(e.APPROVED, rows, items, requires_impact=True))
		self.assertEqual(
			e.release_blockers(e.APPROVED, rows, items, True, "ok"), []
		)

	def test_validate_items(self):
		self.assertEqual(e.validate_affected_items([{"item_revision_from": "A", "item_revision_to": "B"}]), [])
		self.assertEqual(len(e.validate_affected_items([{"item_revision_from": "A"}])), 1)
		self.assertEqual(len(e.validate_affected_items([{"item_revision_from": "A", "item_revision_to": "A"}])), 1)
		dup = [{"item_revision_to": "B"}, {"item_revision_to": "B"}]
		self.assertEqual(len(e.validate_affected_items(dup)), 1)
class TestNamedApprover(unittest.TestCase):
	def test_named_row_is_only_for_that_user(self):
		row = {"approver_role": "PLM Approver", "user": "a@example.com", "decision": "Pending"}
		self.assertTrue(e.can_decide([], row, "a@example.com"))
		self.assertFalse(e.can_decide(["PLM Approver"], row, "b@example.com"))


