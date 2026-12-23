# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import unittest

from chatnext_plm.logic import revision_diff as rd


class TestRevisionDiff(unittest.TestCase):
    def test_diff_records_ignores_blank_vs_none(self):
        old = {"title": "Bracket", "description": None, "state": "Released"}
        new = {"title": "Bracket v2", "description": "", "state": "Draft"}
        got = rd.diff_records(old, new)
        self.assertEqual([c["field"] for c in got], ["title", "state"])

    def test_diff_document_links(self):
        old = [{"document": "D1", "usage": "Primary"}, {"document": "D2", "usage": "Reference"}]
        new = [{"document": "D1", "usage": "Reference"}, {"document": "D3", "usage": "Primary"}]
        got = rd.diff_document_links(old, new)
        self.assertEqual(got["added"], ["D3"])
        self.assertEqual(got["removed"], ["D2"])
        self.assertEqual(got["changed"], [{"document": "D1", "old": "Primary", "new": "Reference"}])

    def test_order_history_newest_first(self):
        rows = [{"revision": r} for r in ("A", "B", "AA", "Z")]
        self.assertEqual([r["revision"] for r in rd.order_history(rows)], ["AA", "Z", "B", "A"])

    def test_can_start_new_revision(self):
        self.assertTrue(rd.can_start_new_revision("Released", ["Obsolete"])[0])
        self.assertFalse(rd.can_start_new_revision("Draft", [])[0])
        self.assertFalse(rd.can_start_new_revision("Released", ["Draft"])[0])
        self.assertFalse(rd.can_start_new_revision("Released", ["In Review"])[0])


if __name__ == "__main__":
    unittest.main()
