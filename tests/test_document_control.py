# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import unittest

from chatnext_plm.logic import document_control as dc


class TestDocumentControl(unittest.TestCase):
    def test_next_version(self):
        self.assertEqual(dc.next_version([]), 1)
        self.assertEqual(dc.next_version(None), 1)
        self.assertEqual(dc.next_version([{"version": 1}, {"version": 3}]), 4)

    def test_check_out_rules(self):
        self.assertEqual(dc.check_out("Draft", "", "a@x.com"), "a@x.com")
        with self.assertRaises(dc.DocumentControlError):
            dc.check_out("Draft", "b@x.com", "a@x.com")
        with self.assertRaises(dc.DocumentControlError):
            dc.check_out("Draft", "a@x.com", "a@x.com")
        with self.assertRaises(dc.DocumentControlError):
            dc.check_out("Released", "", "a@x.com")
        with self.assertRaises(dc.DocumentControlError):
            dc.check_out("Draft", "", "")

    def test_check_in_by_holder(self):
        row, holder = dc.check_in("Draft", "a@x.com", "a@x.com", [{"version": 1}],
                                  "/files/d.pdf", "rev", "2026-01-01")
        self.assertEqual(row["version"], 2)
        self.assertEqual(row["checked_in_by"], "a@x.com")
        self.assertEqual(holder, "")

    def test_check_in_other_user_denied_manager_forced(self):
        args = ("Draft", "a@x.com", "m@x.com", [], "/files/d.pdf")
        with self.assertRaises(dc.DocumentControlError):
            dc.check_in(*args)
        row, holder = dc.check_in(*args, is_manager=True)
        self.assertEqual(row["version"], 1)
        self.assertEqual(row["checked_in_by"], "m@x.com")

    def test_check_in_requires_file_lock_and_draft(self):
        with self.assertRaises(dc.DocumentControlError):
            dc.check_in("Draft", "a", "a", [], "")
        with self.assertRaises(dc.DocumentControlError):
            dc.check_in("Draft", "", "a", [], "/f")
        with self.assertRaises(dc.DocumentControlError):
            dc.check_in("Released", "a", "a", [], "/f")

    def test_undo_check_out(self):
        self.assertEqual(dc.undo_check_out("a", "a"), "")
        self.assertEqual(dc.undo_check_out("a", "m", is_manager=True), "")
        with self.assertRaises(dc.DocumentControlError):
            dc.undo_check_out("a", "b")
        with self.assertRaises(dc.DocumentControlError):
            dc.undo_check_out("", "a")

    def test_release_validation(self):
        dc.validate_release("Draft", "", [{"version": 1}])
        with self.assertRaises(dc.DocumentControlError):
            dc.validate_release("Draft", "a", [{"version": 1}])
        with self.assertRaises(dc.DocumentControlError):
            dc.validate_release("Draft", "", [])
        with self.assertRaises(dc.DocumentControlError):
            dc.validate_release("Obsolete", "", [{"version": 1}])

    def test_a_released_document_or_a_free_draft_can_be_retired(self):
        dc.validate_obsolete("Released", None)
        dc.validate_obsolete("Draft", "")
        with self.assertRaisesRegex(dc.DocumentControlError, "cancel its check-out"):
            dc.validate_obsolete("Draft", "a")
        with self.assertRaisesRegex(dc.DocumentControlError, "already Obsolete"):
            dc.validate_obsolete("Obsolete", "")

    def test_is_editable(self):
        self.assertTrue(dc.is_editable("Draft", "a", "a"))
        self.assertFalse(dc.is_editable("Draft", "a", "b"))
        self.assertFalse(dc.is_editable("Released", "a", "a"))


if __name__ == "__main__":
    unittest.main()
