# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from chatnext_plm.logic import revision as r  # noqa: E402


class TestRevision(unittest.TestCase):
    def test_alpha(self):
        self.assertEqual(r.next_revision(None), "A")
        self.assertEqual(r.next_revision("A"), "B")
        self.assertEqual(r.next_revision("Z"), "AA")
        self.assertEqual(r.next_revision("AZ"), "BA")
        self.assertEqual(r.next_revision("ZZ"), "AAA")
        self.assertEqual(r.next_revision("b"), "C")

    def test_numeric(self):
        self.assertEqual(r.next_revision(None, "numeric"), "1")
        self.assertEqual(r.next_revision("9", "numeric"), "10")

    def test_bad(self):
        for label, scheme in (("A1", "alpha"), ("1", "alpha"), ("A", "numeric"), ("1.5", "numeric")):
            with self.subTest(label), self.assertRaisesRegex(ValueError, "does not fit the revision scheme"):
                r.next_revision(label, scheme)
        with self.assertRaises(ValueError):
            r.next_revision("A", "roman")

    def test_latest(self):
        self.assertEqual(r.latest_revision(["A", "Z", "AA", "B"]), "AA")
        self.assertEqual(r.latest_revision(["2", "10"]), "10")
        self.assertIsNone(r.latest_revision([]))

    def test_name(self):
        self.assertEqual(r.make_name("PN-0001", "A"), "PN-0001-A")

    def test_transitions(self):
        self.assertTrue(r.can_transition("Draft", "In Review"))
        self.assertTrue(r.can_transition("Released", "Obsolete"))
        self.assertFalse(r.can_transition("Released", "Draft"))
        self.assertFalse(r.can_transition("Obsolete", "Released"))
        with self.assertRaises(ValueError):
            r.check_transition("Released", "Draft")
        with self.assertRaises(ValueError):
            r.check_transition("Foo", "Draft")

    def test_editable_and_obsolete(self):
        self.assertTrue(r.is_editable("Draft"))
        self.assertFalse(r.is_editable("Released"))
        revs = [("P-A", "Released"), ("P-B", "Draft"), ("P-C", "In Review")]
        self.assertEqual(r.released_to_obsolete(revs, "P-C"), ["P-A"])


if __name__ == "__main__":
    unittest.main()
