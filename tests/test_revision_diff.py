# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import json
import pathlib
import unittest

from chatnext_plm.logic import revision_diff as rd


class TestRevisionDiff(unittest.TestCase):
    def test_diff_records_ignores_blank_vs_none(self):
        old = {"title": "Bracket", "description": None, "state": "Released"}
        new = {"title": "Bracket v2", "description": "", "state": "Draft"}
        got = rd.diff_records(old, new)
        self.assertEqual([c["field"] for c in got], ["title", "state"])

    def test_every_field_entered_on_a_part_is_compared_under_its_own_label(self):
        path = (pathlib.Path(__file__).resolve().parents[1]
                / "chatnext_plm/chatnext_plm/doctype/plm_item_revision/plm_item_revision.json")
        entered = {f["fieldname"]: f["label"] for f in json.loads(path.read_text())["fields"]
                   if f["fieldtype"] not in ("Table", "Section Break", "Column Break", "Tab Break")
                   and (not f.get("read_only") or f["fieldname"] in rd.LIFECYCLE_FIELDS)}
        for field in ("part_number", "revision_scheme", "iteration"):
            del entered[field]
        self.assertEqual({**rd.COMPARE_FIELDS, **rd.OBJECT_FIELDS}, entered)

    def test_each_value_of_an_object_field_is_compared(self):
        old = {"class_attributes": '{"Thread": "M4", "Length": 20, "Note": ""}',
               "metadata_json": {"tags": ["a"]}, "attribute_values": "not JSON"}
        new = {"class_attributes": {"Length": 0, "Thread": "M4", "Coated": 1},
               "metadata_json": '{"tags": ["a", "b"]}', "attribute_values": "not JSON"}
        self.assertEqual([(c["field"], c["label"], c["old"], c["new"]) for c in rd.diff_records(old, new)], [
            ("class_attributes", "Length", 20, 0), ("class_attributes", "Coated", None, 1),
            ("metadata_json", "tags", '["a"]', '["a", "b"]')])

    def test_an_approver_reads_what_changes_on_the_part(self):
        old = {"material_spec": "Steel", "mass_kg": 1.5, "description": "<p>a</p>", "state": "Released"}
        new = {"material_spec": "Aluminium", "mass_kg": 0.5, "finish": "Anodised", "description": "<p>b</p>",
               "state": "Draft", "eco": "ECO-1"}
        self.assertEqual(rd.describe_changes(old, new), [
            "Changed Description", "Changed Mass (kg): 1.5 → 0.5",
            "Changed Material Specification: Steel → Aluminium", "Changed Finish: none → Anodised"])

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
